"""Évaluation de la recherche RAG — SA-58 (jeu de test SA-57 : rag/questions.jsonl).

Le script mesure le code réel de l'application (SemanticSearchService : seuil, déduplication, nombre de sources ;
RagAnswerService : prompt borné, citations vérifiées). Seul l'accès à pgvector est remplacé par un calcul en mémoire
sur le même corpus (data/processed/*_documents_chunked.jsonl), encodé comme à l'ingestion (« passage: », E5).

  1. Recherche (sans LLM) : le bon passage remonte-t-il ? hit@k, MRR@10, par langue ; scores des questions sans
     réponse dans le corpus ; balayage du seuil RAG_MIN_SCORE et du nombre de sources.
  2. Réponses (option --llm) : même question sans RAG puis avec RAG →
       - facts_ok          : la réponse contient les faits attendus (copiés du corpus, jamais inventés)
       - fee_hallucination : montant (DT, €) absent des passages fournis (sans RAG : tout montant est inventé)
       - abstention        : pour une question hors corpus, le système dit ne pas savoir (aucun passage / aucune citation)
       - lang_consistency  : réponse en français pour une question en français, en dialecte/arabe sinon

Usage :
  python rag_eval.py                                   # recherche seule
  python rag_eval.py --llm --llm-model qwen2.5:3b      # + réponses (Ollama : LLM_BASE_URL)
  python rag_eval.py --min-score 0.80 --max-sources 5  # réglages évalués pour la partie réponses
Résultats : results/rag/ (retrieval.json, summary.md, answers_<modele>.jsonl).
Dépendances : pip install -r backend/requirements-rag.txt
"""
import argparse
import hashlib
import json
import os
import re
import statistics
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
sys.path.insert(0, str(REPO / "backend"))

from app.core.config import settings  # noqa: E402
from app.domain.schools import sites_to_ignore  # noqa: E402
from app.llm.language import detect_language  # noqa: E402
from app.services.semantic_search import SemanticSearchService  # noqa: E402
from scripts.ingest_rag import DEFAULT_INPUTS  # noqa: E402

LANGS = ["fr", "tn", "arabizi"]
FEE_PATTERN = re.compile(r"(\d[\d\s.,]*)\s*(dt|tnd|dinars?|د\.?ت|دينار|€|eur|euros?)", re.IGNORECASE)
THRESHOLDS = [round(0.70 + 0.01 * i, 2) for i in range(21)]  # 0.70 → 0.90
SOURCE_COUNTS = [3, 5, 8]


def safe_name(model: str) -> str:
    return re.sub(r"[^\w.-]", "_", model)


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def embed(model, texts: list[str]):
    import numpy as np

    vectors = model.encode(texts, batch_size=16, convert_to_numpy=True, normalize_embeddings=True,
                           show_progress_bar=False)
    return np.asarray(vectors, dtype="float32")


class LazyEncoder:
    """Charge l'encodeur seulement s'il faut encoder un texte absent du cache (mémoire limitée)."""

    def __init__(self, name: str):
        self.name, self._model = name, None

    def encode(self, texts, **kwargs):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.name)
        return self._model.encode(texts, **kwargs)


def embed_cached(model, model_name: str, texts: list[str], cache_dir: Path, kind: str):
    """Vecteurs normalisés, mis en cache selon le modèle et les textes exacts."""
    import numpy as np

    digest = hashlib.sha256(chr(10).join([model_name, *texts]).encode()).hexdigest()[:16]
    cache = cache_dir / f"{kind}_{digest}.npy"
    if cache.exists():
        return np.load(cache)
    vectors = embed(model, texts)
    cache_dir.mkdir(parents=True, exist_ok=True)
    np.save(cache, vectors)
    return vectors


def corpus_embeddings(model, model_name: str, chunks: list[dict], cache_dir: Path):
    """Encode les passages comme scripts/ingest_rag.py (préfixe « passage: »)."""
    return embed_cached(model, model_name, [f"passage: {c['text']}" for c in chunks], cache_dir, "corpus")


def rewrite_queries(questions: list[dict], cache_dir: Path) -> dict[str, str]:
    """Texte de recherche de chaque question, calculé par l'application (app.services.rag_answer.search_query :
    reformulation en français si la question n'est pas en français) ; mis en cache pour ne pas rappeler le LLM."""
    from app.llm.client import LLMClient
    from app.services.rag_answer import search_query

    cache = cache_dir / f"search_queries_{safe_name(settings.llm_model)}.json"
    done = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    llm = LLMClient("openai")
    for q in questions:
        if q["question"] not in done:
            done[q["question"]] = search_query(q["question"], llm)
            print(f"  {q['id']:14} {done[q['question']]}")
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    return done


def other_school(chunk: dict, ignored_sites: list[str]) -> bool:
    """Même règle que l'application : le passage vient-il du site d'une école dont la question ne parle pas ?"""
    return any(f"://{site}/" in chunk["url"] for site in ignored_sites)


def is_gold(chunk: dict, question: dict) -> bool:
    return chunk["url"] in question["source_urls"] and any(
        k.lower() in chunk["text"].lower() for k in question["passage_keywords"])


class MemorySearch(SemanticSearchService):
    """SemanticSearchService dont la requête pgvector est remplacée par un calcul en mémoire (mêmes règles)."""

    def __init__(self, chunks, vectors, query_vectors):
        super().__init__(db=None, embedder=None)
        self.chunks, self.vectors, self.query_vectors = chunks, vectors, query_vectors

    def _embed_query(self, question: str):
        return self.query_vectors[question]

    def _fetch_candidates(self, vector, ignored_sites):
        scores = self.vectors @ vector
        order = [i for i in (-scores).argsort(kind="stable") if not other_school(self.chunks[i], ignored_sites)]
        rows = []
        for i in order[: settings.rag_top_k]:
            if scores[i] < settings.rag_min_score:  # même règle que « distance <= 1 - rag_min_score »
                break
            c = self.chunks[i]
            chunk = SimpleNamespace(
                chunk_id=c["chunk_id"], document_id=c["document_id"], chunk_index=c["chunk_index"],
                content_text=c["text"],
                embedding=self.vectors[i].tolist(),
                chunk_metadata={"title": c["title"], "url": c["url"], "section_title": c.get("section_title")},
            )
            rows.append((chunk, c["title"], float(scores[i])))
        return rows


def evaluate_retrieval(questions, chunks, vectors, query_vectors) -> dict:
    by_id = {c["chunk_id"]: c for c in chunks}
    per_question = []
    for q in questions:
        scores = vectors @ query_vectors[q["question"]]
        ignored = sites_to_ignore(q["question"])
        order = [i for i in (-scores).argsort(kind="stable") if not other_school(chunks[i], ignored)]
        ranks = [r for r, i in enumerate(order[:10], start=1) if is_gold(chunks[i], q)] if q["answerable"] else []
        per_question.append({
            "id": q["id"], "language": q["language"], "answerable": q["answerable"],
            "top1_score": round(float(scores[order[0]]), 4),
            "top1_url": chunks[order[0]]["url"],
            "first_gold_rank": ranks[0] if ranks else None,
        })

    answerable = [p for p in per_question if p["answerable"]]

    def hit(k, lang=None):
        sel = [p for p in answerable if lang is None or p["language"] == lang]
        if not sel:
            return None  # aucune question dans cette langue : pas de résultat, et non 0 %
        return round(100 * sum(p["first_gold_rank"] is not None and p["first_gold_rank"] <= k for p in sel) / len(sel), 1)

    def mrr(lang=None):
        sel = [p for p in answerable if lang is None or p["language"] == lang]
        if not sel:
            return None
        return round(sum(1 / p["first_gold_rank"] for p in sel if p["first_gold_rank"]) / len(sel), 3)

    # Balayage seuil × nombre de sources avec le vrai SemanticSearchService (déduplication comprise).
    # La déduplication garde les passages par score décroissant : le résultat pour un seuil plus haut est
    # exactement celui du seuil le plus bas, filtré par score. Une seule recherche par question suffit donc.
    settings.rag_min_score = min(THRESHOLDS)
    search = MemorySearch(chunks, vectors, query_vectors)
    unique = {q["question"]: search.search(q["question"], limit=settings.rag_top_k) for q in questions}
    sweep = []
    for max_sources in SOURCE_COUNTS:
        for threshold in THRESHOLDS:
            covered = rejected = 0
            for q in questions:
                passages = [p for p in unique[q["question"]] if p.score >= threshold][:max_sources]
                if q["answerable"]:
                    covered += any(is_gold(by_id[p.chunk_id], q) for p in passages)
                else:
                    rejected += not passages
            n_ans = sum(q["answerable"] for q in questions)
            n_out = len(questions) - n_ans
            coverage, rejection = 100 * covered / n_ans, 100 * rejected / max(n_out, 1)
            sweep.append({"max_sources": max_sources, "min_score": threshold, "coverage": round(coverage, 1),
                          "rejection": round(rejection, 1), "balanced": round((coverage + rejection) / 2, 1)})

    out_scores = [p["top1_score"] for p in per_question if not p["answerable"]]
    ans_scores = [p["top1_score"] for p in answerable]
    return {
        "questions": len(questions),
        "answerable": len(answerable),
        "hit@1": hit(1), "hit@3": hit(3), "hit@5": hit(5), "mrr@10": mrr(),
        **{f"hit@5_{lang}": hit(5, lang) for lang in LANGS},
        **{f"mrr@10_{lang}": mrr(lang) for lang in LANGS},
        "top1_score_answerable": {"min": min(ans_scores), "median": round(statistics.median(ans_scores), 4)},
        "top1_score_out_of_corpus": {"max": max(out_scores), "median": round(statistics.median(out_scores), 4)}
                                    if out_scores else {"max": None, "median": None},
        "sweep": sweep,
        "per_question": per_question,
    }


def facts_ok(reply: str, groups: list[list[str]]) -> bool:
    low = reply.lower()
    return all(any(alt.lower() in low for alt in group) for group in groups)


def invented_amounts(reply: str, passages_text: str) -> list[str]:
    """Montants de la réponse absents des passages (on compare les chiffres, espaces retirés)."""
    known = re.sub(r"\s", "", passages_text)
    return [m.group(0) for m in FEE_PATTERN.finditer(reply)
            if re.sub(r"[\s.,]", "", m.group(1)) not in re.sub(r"[.,]", "", known)]


def lang_consistent(reply: str, lang: str) -> bool:
    family = lambda value: "fr" if value == "fr" else "dialect"  # noqa: E731
    return bool(reply) and family(detect_language(reply)) == family(lang)


def evaluate_answers(questions, chunks, vectors, query_vectors, out_dir: Path, model: str) -> dict:
    from app.llm.client import SYSTEM_PROMPT, LLMClient
    from app.services.rag_answer import RagAnswerService

    llm = LLMClient("openai")
    search = MemorySearch(chunks, vectors, query_vectors)
    # la reformulation est déjà dans query_vectors (même fonction que l'application, calculée d'avance)
    settings.rag_query_rewrite = False
    rows = []
    for q in questions:
        plain = llm.chat([{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": q["question"]}])
        rag = RagAnswerService(search, llm).answer(q["question"])
        context = "\n".join(p.text for p in rag.sources)
        row = {
            "id": q["id"], "language": q["language"], "answerable": q["answerable"], "question": q["question"],
            "plain_reply": plain.content, "rag_reply": rag.answer,
            "rag_sources": [p.chunk_id for p in rag.sources], "rag_reliable": rag.has_reliable_answer,
            "plain_facts_ok": q["answerable"] and facts_ok(plain.content, q["expected_facts"]),
            "rag_facts_ok": q["answerable"] and facts_ok(rag.answer, q["expected_facts"]),
            "plain_invented_amounts": invented_amounts(plain.content, ""),
            "rag_invented_amounts": invented_amounts(rag.answer, context),
            "rag_abstained": not rag.has_reliable_answer,
            "plain_lang_ok": lang_consistent(plain.content, q["language"]),
            "rag_lang_ok": lang_consistent(rag.answer, q["language"]),
            "latency_ms": [plain.latency_ms, getattr(rag, "latency_ms", None)],
        }
        rows.append(row)
        print(f"  {q['id']:14} faits {'✓' if row['plain_facts_ok'] else '✗'}→{'✓' if row['rag_facts_ok'] else '✗'}"
              f"  montants inventés {len(row['plain_invented_amounts'])}→{len(row['rag_invented_amounts'])}")

    with (out_dir / f"answers_{safe_name(model)}.jsonl").open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    answerable = [r for r in rows if r["answerable"]]
    out = [r for r in rows if not r["answerable"]]
    pct = lambda sel, key: round(100 * sum(bool(r[key]) for r in sel) / max(len(sel), 1), 1)  # noqa: E731
    return {
        "model": model,
        "facts_ok_plain": pct(answerable, "plain_facts_ok"),
        "facts_ok_rag": pct(answerable, "rag_facts_ok"),
        "fee_hallucination_plain": pct(rows, "plain_invented_amounts"),
        "fee_hallucination_rag": pct(rows, "rag_invented_amounts"),
        "abstention_out_of_corpus_rag": pct(out, "rag_abstained"),
        "false_abstention_rag": pct(answerable, "rag_abstained"),
        "lang_consistency_plain": pct(rows, "plain_lang_ok"),
        "lang_consistency_rag": pct(rows, "rag_lang_ok"),
        **{f"facts_ok_rag_{lang}": pct([r for r in answerable if r["language"] == lang], "rag_facts_ok")
           for lang in LANGS},
    }


def write_summary(out_dir: Path, retrieval: dict, answers: dict | None, args, variants=None) -> str:
    best = max(retrieval["sweep"], key=lambda s: (s["balanced"], s["coverage"], -s["max_sources"]))
    lines = [
        "# Évaluation du RAG (SA-58)",
        "",
        f"Jeu de test : `{Path(args.questions).name}` — {retrieval['questions']} questions "
        f"({retrieval['answerable']} avec réponse dans le corpus, {retrieval['questions'] - retrieval['answerable']} "
        "hors corpus), en français, tunisien (lettres arabes) et Arabizi.",
        f"Corpus : {', '.join(f'`{Path(path).name}`' for path in args.chunks)} ; encodeur : `{args.embedding_model}`.",
        "",
        "## Recherche (sans LLM, sans seuil)",
        "",
        f"Variante retenue : passages d'au moins {args.min_chars} caractères, "
        f"{'question reformulée en français par le LLM' if args.rewrite else 'question telle quelle'}.",
        "",
        "| hit@1 | hit@3 | hit@5 | MRR@10 | hit@5 fr | hit@5 tn | hit@5 arabizi |",
        "|---|---|---|---|---|---|---|",
        f"| {retrieval['hit@1']} | {retrieval['hit@3']} | {retrieval['hit@5']} | {retrieval['mrr@10']} | "
        f"{retrieval['hit@5_fr']} | {retrieval['hit@5_tn']} | {retrieval['hit@5_arabizi']} |",
        "",
        f"Score du 1er passage — questions avec réponse : min {retrieval['top1_score_answerable']['min']}, "
        f"médiane {retrieval['top1_score_answerable']['median']} ; questions hors corpus : "
        f"max {retrieval['top1_score_out_of_corpus']['max']}, médiane {retrieval['top1_score_out_of_corpus']['median']}.",
        "",
        *(variant_lines(variants) if variants else []),
        "## Réglage du seuil et du nombre de sources",
        "",
        "`couverture` : questions avec réponse dont un bon passage est transmis au LLM ; "
        "`rejet` : questions hors corpus sans aucun passage (le LLM n'est pas appelé).",
        "",
        "| sources | seuil | couverture % | rejet % | moyenne |",
        "|---|---|---|---|---|",
    ]
    for s in retrieval["sweep"]:
        if s["min_score"] in (0.70, 0.75, 0.78, 0.80, 0.82, 0.84, 0.85, 0.86, 0.88, 0.90):
            mark = " **←**" if s is best else ""
            lines.append(f"| {s['max_sources']} | {s['min_score']} | {s['coverage']} | {s['rejection']} | "
                         f"{s['balanced']}{mark} |")
    lines += ["", f"Meilleur compromis mesuré : `RAG_MAX_SOURCES={best['max_sources']}`, "
                  f"`RAG_MIN_SCORE={best['min_score']}` (couverture {best['coverage']} %, rejet {best['rejection']} %)."]
    if answers:
        lines += [
            "", f"## Réponses : sans RAG → avec RAG (`{answers['model']}`, seuil {args.min_score}, "
                f"{args.max_sources} sources)", "",
            "| métrique | sans RAG | avec RAG |", "|---|---|---|",
            f"| faits attendus présents (%) | {answers['facts_ok_plain']} | {answers['facts_ok_rag']} |",
            f"| montants inventés (%) ↓ | {answers['fee_hallucination_plain']} | {answers['fee_hallucination_rag']} |",
            f"| cohérence de langue (%) | {answers['lang_consistency_plain']} | {answers['lang_consistency_rag']} |",
            f"| abstention hors corpus (%) | — | {answers['abstention_out_of_corpus_rag']} |",
            f"| abstention à tort (%) ↓ | — | {answers['false_abstention_rag']} |",
            "", f"Faits présents avec RAG par langue : fr {answers['facts_ok_rag_fr']} %, "
                f"tn {answers['facts_ok_rag_tn']} %, arabizi {answers['facts_ok_rag_arabizi']} %.",
        ]
    report = "\n".join(lines) + "\n"
    (out_dir / "summary.md").write_text(report, encoding="utf-8")
    return report


def variant_lines(variants: list[dict]) -> list[str]:
    lines = ["## Comparaison des variantes", "",
             "| passages ≥ caractères | reformulation | hit@5 | MRR@10 | hit@5 fr | hit@5 tn | hit@5 arabizi |",
             "|---|---|---|---|---|---|---|"]
    for v in variants:
        r = v["retrieval"]
        lines.append(f"| {v['min_chars']} | {'oui' if v['rewrite'] else 'non'} | {r['hit@5']} | {r['mrr@10']} | "
                     f"{r['hit@5_fr']} | {r['hit@5_tn']} | {r['hit@5_arabizi']} |")
    return lines + [""]


def run_retrieval(questions, chunks, model, args, min_chars: int, rewrite: bool, rewrites: dict | None):
    """Même règle que l'application : les passages trop courts (RAG_MIN_CHUNK_CHARS) sont ignorés."""
    kept = [c for c in chunks if len(c["text"]) >= min_chars]
    all_vectors = corpus_embeddings(model, args.embedding_model, chunks, Path(args.cache_dir))
    index = [i for i, c in enumerate(chunks) if len(c["text"]) >= min_chars]
    vectors = all_vectors[index]
    texts = [rewrites[q["question"]] if rewrite else q["question"] for q in questions]
    encoded = embed_cached(model, args.embedding_model, [f"query: {text}" for text in texts], Path(args.cache_dir),
                           "queries")
    query_vectors = dict(zip([q["question"] for q in questions], encoded, strict=True))
    return kept, vectors, query_vectors


def main() -> None:
    # avant argparse : l'aide contient des caractères (→) que la console Windows (cp1252) ne sait pas afficher
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--questions", default=str(ROOT / "rag" / "questions.jsonl"))
    parser.add_argument("--chunks", nargs="+", default=[str(path) for path in DEFAULT_INPUTS],
                        help="fichiers de passages (par défaut ceux de l'application : IIT, puis ISB, ISA et 2I2S)")
    parser.add_argument("--embedding-model", default=settings.rag_embedding_model)
    parser.add_argument("--out-dir", default=str(ROOT / "results" / "rag"))
    parser.add_argument("--cache-dir", default=str(ROOT / ".cache"))
    parser.add_argument("--llm", action="store_true", help="évalue aussi les réponses (appelle le LLM)")
    parser.add_argument("--llm-model", default=os.getenv("LLM_MODEL", settings.llm_model))
    parser.add_argument("--base-url", default=os.getenv("LLM_BASE_URL", "http://localhost:11434/v1"))
    parser.add_argument("--min-score", type=float, default=settings.rag_min_score)
    parser.add_argument("--max-sources", type=int, default=settings.rag_max_sources)
    parser.add_argument("--min-chars", type=int, default=settings.rag_min_chunk_chars,
                        help="ignore les passages plus courts, en caractères (RAG_MIN_CHUNK_CHARS)")
    parser.add_argument("--rewrite", action="store_true", help="reformule la question en français avant la recherche (RAG_QUERY_REWRITE)")
    parser.add_argument("--compare", action="store_true",
                        help="compare 4 variantes (passages courts ignorés ou non × reformulation ou non)")
    args = parser.parse_args()


    questions = load_jsonl(Path(args.questions))
    chunks = [chunk for path in args.chunks for chunk in load_jsonl(Path(path))]
    settings.llm_base_url, settings.llm_model = args.base_url, args.llm_model
    # reformulations d'abord (LLM seul), puis l'encodeur : les deux ensemble saturent la mémoire d'un PC de 16 Go
    rewrites = rewrite_queries(questions, Path(args.cache_dir)) if args.rewrite or args.compare else None
    model = LazyEncoder(args.embedding_model)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    variants = []
    if args.compare:
        for min_chars in (0, 100):
            for rewrite in (False, True):
                data = run_retrieval(questions, chunks, model, args, min_chars, rewrite, rewrites)
                retrieval = evaluate_retrieval(questions, *data)
                retrieval.pop("per_question")
                variants.append({"min_chars": min_chars, "rewrite": rewrite, "retrieval": retrieval})
    chunks, vectors, query_vectors = run_retrieval(questions, chunks, model, args, args.min_chars, args.rewrite,
                                                   rewrites)
    retrieval = evaluate_retrieval(questions, chunks, vectors, query_vectors)
    (out_dir / "retrieval.json").write_text(json.dumps({**retrieval, "variants": variants}, ensure_ascii=False,
                                                       indent=1), encoding="utf-8")

    del model  # libère l'encodeur avant d'appeler le LLM (mémoire limitée)
    import gc
    gc.collect()

    answers = None
    if args.llm:
        settings.rag_min_score, settings.rag_max_sources = args.min_score, args.max_sources
        answers = evaluate_answers(questions, chunks, vectors, query_vectors, out_dir, args.llm_model)
        (out_dir / f"answers_{safe_name(args.llm_model)}_summary.json").write_text(
            json.dumps(answers, ensure_ascii=False, indent=1), encoding="utf-8")
    print(write_summary(out_dir, retrieval, answers, args, variants))


if __name__ == "__main__":
    main()
