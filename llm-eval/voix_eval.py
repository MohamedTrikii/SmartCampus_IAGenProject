"""Mesure la transcription des messages vocaux : taux d'erreur et temps de réponse, avec le code du backend.

    cd backend && python ../llm-eval/voix_eval.py <dossier> [--modeles base small]

Le dossier contient les enregistrements et `phrases.csv` (UTF-8) : fichier,langue,texte
    01.webm,fr,Quels sont les frais de la licence informatique ?
    02.webm,tn,شنوة الفرق بين البريبا و الليسونس
Le texte est celui qui a vraiment été prononcé. Ne pas mettre ces enregistrements dans le dépôt : ce sont des voix
de personnes.

WER = mots à corriger pour 100 mots dits ; CER = la même chose en caractères. Plus bas = mieux. En tunisien, un mot a
plusieurs orthographes correctes : le WER exagère l'erreur, regarder aussi le CER et les phrases.
"""
import argparse
import csv
import re
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.stdout.reconfigure(encoding="utf-8")

from app.core.config import settings  # noqa: E402
from app.services.speech import LocalTranscriber, load_model  # noqa: E402


def normalize(text: str) -> str:
    """Sans casse, ponctuation ni voyelles arabes ; formes du alif réunies."""
    text = "".join(c for c in unicodedata.normalize("NFKC", text.casefold()) if unicodedata.category(c) != "Mn")
    text = re.sub("[أإآ]", "ا", text)
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def distance(a, b) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dossier", type=Path)
    parser.add_argument("--modeles", nargs="+", default=[f"{settings.stt_model}+{settings.stt_model_tn}"],
                        help="modèle général, ou général+tunisien comme dans l'application")
    parser.add_argument("--details", action="store_true", help="affiche chaque phrase et sa transcription")
    args = parser.parse_args()
    with open(args.dossier / "phrases.csv", encoding="utf-8-sig", newline="") as f:
        phrases = list(csv.DictReader(f))

    for model in args.modeles:
        settings.stt_model, _, settings.stt_model_tn = model.partition("+")
        load_model(settings.stt_model)
        if settings.stt_model_tn:
            load_model(settings.stt_model_tn)
        totals = defaultdict(lambda: [0, 0, 0, 0, 0.0, 0])  # erreurs/total mots, erreurs/total lettres, temps, phrases
        for p in phrases:
            data = (args.dossier / p["fichier"]).read_bytes()
            start = time.perf_counter()
            got = LocalTranscriber().transcribe(data, p["fichier"], "")
            elapsed = time.perf_counter() - start
            said, heard = normalize(p["texte"]), normalize(got.text)
            t = totals[p["langue"]]
            t[0] += distance(said.split(), heard.split())
            t[1] += len(said.split())
            t[2] += distance(said, heard)
            t[3] += len(said)
            t[4] += elapsed
            t[5] += 1
            if args.details:
                print(f"[{p['langue']}, reconnu {got.language}, {elapsed:.1f} s]\n  dit      : {p['texte']}\n"
                      f"  transcrit : {got.text}")
        for language, (we, w, ce, c, seconds, n) in sorted(totals.items()):
            print(f"{model:10} {language:8} {n:3} phrases  WER {100 * we / max(w, 1):5.1f} %  "
                  f"CER {100 * ce / max(c, 1):5.1f} %  {seconds / n:.1f} s par phrase", flush=True)


if __name__ == "__main__":
    main()
