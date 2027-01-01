"""Collecte les pages officielles de l'ISB, de l'ISA et de 2I2S pour le chatbot (RAG).

    cd backend && python -m scripts.collect_corpus            # lit les sites (environ 2 minutes, 1 page par seconde)

Écrit data/ecoles_documents.json, à passer ensuite dans le pipeline de découpage (voir docs/rag-recherche-reponse.md).
Rien n'est écrit si un des sites est illisible : le corpus précédent reste en place.
"""
import argparse
import json
import sys
from pathlib import Path

from app.scraping.corpus import collect_documents
from app.scraping.fetcher import HttpGetter, SiteCrawler, make_http_getter
from app.scraping.sources import get_site

OUTPUT = Path(__file__).resolve().parents[2] / "data" / "ecoles_documents.json"
SITES = ("ISB", "ISA", "2I2S")  # l'IIT a son propre fichier, data/iit_documents.json


def collect(codes: list[str], http_get: HttpGetter) -> tuple[list[dict], list[str]]:
    """(documents, avertissements) ; RuntimeError si un site ne donne aucune page."""
    documents, warnings = [], []
    for code in codes:
        crawler = SiteCrawler(get_site(code), http_get)
        found = collect_documents(crawler)
        warnings += crawler.errors
        if not found:
            raise RuntimeError(f"Aucune page lue sur le site {code} : collecte abandonnée, rien n'est écrit.")
        print(f"  {code:5} {len(found)} pages")
        documents += found
    return documents, warnings


def main() -> None:
    from scripts import utf8_console

    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sites", nargs="+", default=list(SITES), help="codes des sites à lire")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    try:
        documents, warnings = collect(args.sites, make_http_getter())
    except RuntimeError as error:
        sys.exit(str(error))
    args.output.write_text(json.dumps(documents, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    for warning in warnings:
        print(f"  ignorée : {warning}")
    print(f"{len(documents)} pages écrites dans {args.output}")


if __name__ == "__main__":
    main()
