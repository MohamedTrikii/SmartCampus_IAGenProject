"""Textes des sites officiels pour le chatbot (RAG), au format d'entrée de `src.pipeline`.

Seules les pages liées depuis l'accueil de chaque site sont reprises : une vieille page oubliée ne doit pas être citée.
Le texte vient de la page elle-même ; on n'enlève que ce qui n'est pas une information officielle (restes techniques,
liens vers d'autres formations, numéro factice). Le nom de l'école est ajouté au titre, pour que le chatbot ne confonde
pas les frais ou les conditions de deux établissements.
"""
import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup, NavigableString

from app.scraping.extractor import content_hash, parse_page
from app.scraping.fetcher import SiteCrawler, allowed_url

# pages du menu sans information à citer : actualités, vidéos, visite virtuelle, assistant IA propre au site 2I2S
NOT_CITED = ("/post/", "/nostalgie-des-alumni/", "/loi-de-finance/", "/youtube/", "/campus-3d/", "/assistant-ia/")
MIN_CHARS = 100

# isb.tn : bandeau de liens vers les AUTRES formations ; 2i2s.tn : appel à la pré-inscription en bas de chaque page
REPEATED_BLOCKS = (".eael-img-accordion", "section.appel")
INLINE_TAGS = ["strong", "b", "em", "i", "u"]
CSS_RULE = re.compile(r"[.#][\w–-]+(?:\s+[\w.]+)?\s*\{[^{}]*\}")  # feuille de style collée dans le texte (isb.tn)
LEFTOVER_LINE = re.compile(r"^(copier la réponse|[{}→“”»«\"]+)$", re.I)
# 2i2s.tn : numéro et consigne laissés par les auteurs du site (« +216 74 000 000 », « déposez les fichiers… »)
PLACEHOLDER_PHONE = re.compile(r"(?:\bau\s+)?\+?216\s*\d\d\s*000\s*000(?:\s+ou\b)?\s*")
SITE_AUTHOR_NOTE = re.compile(r"Déposez les fichiers PDF dans.*?pour activer ces liens\.\s*", re.S)


def clean_html(html: str) -> str:
    """HTML sans blocs répétés, avec la vraie valeur des compteurs animés et des phrases d'un seul tenant."""
    soup = BeautifulSoup(html, "html.parser")
    for block in soup.select(", ".join(REPEATED_BLOCKS)):
        block.decompose()
    for counter in soup.select("[data-to-value]"):  # affiché « 0 » tant que l'animation n'a pas tourné
        counter.string = counter["data-to-value"]
    for tag in soup.find_all(INLINE_TAGS):  # sinon chaque mot en gras coupe la phrase
        tag.unwrap()
    soup.smooth()
    for string in soup.find_all(string=re.compile(r"\n")):  # retours à la ligne du code source, pas du texte
        if type(string) is NavigableString and string.parent.name != "pre":  # ni commentaire, ni script
            string.replace_with(re.sub(r"\s+", " ", string))
    return str(soup)


def clean_text(text: str) -> str:
    text = SITE_AUTHOR_NOTE.sub("", CSS_RULE.sub("", text))
    text = PLACEHOLDER_PHONE.sub("", text)
    lines = (line.strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line and not LEFTOVER_LINE.match(line))


def collect_documents(crawler: SiteCrawler, now: datetime | None = None) -> list[dict]:
    """Un enregistrement par page utile du menu ; les pages illisibles sont signalées dans `crawler.errors`."""
    site = crawler.site
    now = now or datetime.now(timezone.utc)
    documents = []
    for url in crawler.menu_links():
        if not allowed_url(url, site) or any(part in url.lower() for part in NOT_CITED):
            continue
        result = crawler.fetch(url)
        if result.status != 200:
            crawler.errors.append(f"{url} : réponse {result.status}")
            continue
        page = parse_page(url, clean_html(result.html))
        text = clean_text(page.text)
        if len(text) < MIN_CHARS:
            continue
        title = re.sub(r"\s+", " ", page.title).strip() or site.institution_name
        documents.append({
            "url": url,
            "title": f"{title} — {site.institution_code}",
            "text": text,
            "institution": site.institution_code,
            "doc_type": "html",
            "language": None,
            "source_date": None,  # date de publication non communiquée par ces sites
            "content_hash": content_hash(text),
            "scraped_at": now.isoformat(),
        })
    return documents
