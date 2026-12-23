"""Génère llm-eval/rag/questions.jsonl (SA-57) : une ligne par question et par langue.

Usage : python llm-eval/rag/build_questions.py llm-eval/rag/questions.jsonl
Chaque réponse attendue est copiée du corpus (data/processed) ; backend/tests/test_rag_eval_dataset.py le vérifie.
"""

import json
import sys
from pathlib import Path

IIT = "https://iit.tn/"
U = {
    "cyber": IIT + "reseaux-et-cybersecurite/",
    "civil": IIT + "filieres-ingenieur/genie-civil/",
    "archi": IIT + "architecture-2/",
    "procedure": IIT + "test/procedure-et-frais-dinscription/",
    "criteres": IIT + "wp-content/uploads/2026/10/Criteres_d_admission.pdf",
    "gi": IIT + "filieres-ingenieur/genie-informatique-2/",
    "bourse": IIT + "test/bourse/",
    "mobilite": IIT + "international-iit/mobilite-internationale/",
    "accreditations": IIT + "a-propos/accreditations/",
    "bigdata": IIT + "big-data-et-analyse-de-donnees/",
    "contact": IIT + "contact-3/",
    "stage": IIT + "stage/",
    "ecoute": IIT + "cellule-decoute/",
}

# sujet, intention, (fr, tn, arabizi), pages sources, mots-clés du passage attendu, faits attendus (au moins un par groupe)
TOPICS = [
    ("frais_licence_cyber", "frais", (
        "Combien coûte la licence Réseaux et Cybersécurité pour un étudiant tunisien ?",
        "قداش تخلص في الليسانس متاع الريزو و السيبرسيكيريتي في IIT ؟",
        "9adech yeklef el licence réseaux w cybersécurité fel IIT ?",
    ), ["cyber"], ["667DT"], [["667"]]),
    ("droit_inscription", "frais", (
        "Y a-t-il des frais d'inscription en plus des frais de scolarité ?",
        "فما معاليم ترسيم زايدة على معاليم القراية ؟",
        "fama frais d'inscription zeyda 3la frais de scolarité ?",
    ), ["civil", "archi"], ["800 DT"], [["800"]]),
    ("reduction_paiement", "frais", (
        "Est-ce qu'il y a une réduction si je paie toute l'année dès l'inscription ?",
        "فما تخفيض كان نخلص العام الكل مع الترسيم ؟",
        "fama remise ken nkhales el 3am lkol m3a l'inscription ?",
    ), ["procedure"], ["réduction de 5%"], [["5%", "5 %", "٥"]]),
    ("procedure_ingenieur", "conditions_acces", (
        "Comment se passe l'admission au cycle ingénieur ?",
        "كيفاش يصير القبول في سيكل الإنجينيور ؟",
        "kifech ysir l'admission fel cycle ingénieur ?",
    ), ["procedure"], ["concours sur dossier"], [["dossier", "ملف"], ["entretien", "مقابلة", "interview"]]),
    ("acces_genie_info", "conditions_acces", (
        "Quel diplôme faut-il pour entrer en génie informatique ?",
        "شنوة الديبلوم اللي يلزم باش نقرا جيني أنفورماتيك ؟",
        "chnowa el diplôme elli yelzem bech na9ra génie informatique ?",
    ), ["criteres", "gi"], ["V – Génie Informatique", "Informatique de gestion"], [["prépa", "préparatoire", "MP", "تحضيري", "licence", "ليسانس"]]),
    ("types_bourses", "info_formation", (
        "Quels types de bourses propose l'IIT ?",
        "شنية أنواع المنح اللي تعطيها IIT ؟",
        "chnouma anwe3 el bourse elli ta3tihom IIT ?",
    ), ["bourse"], ["Excellence"], [["xcellence", "تميز", "امتياز", "إمتياز"]]),
    ("mobilite_internationale", "conditions_acces", (
        "Quelles sont les conditions pour partir en échange à l'étranger ?",
        "شنية الشروط باش نعمل تبادل في الخارج ؟",
        "chnouma les conditions bech na3mel échange fel kharej ?",
    ), ["mobilite"], ["B2"], [["B2"], ["12"]]),
    ("duree_architecture", "info_formation", (
        "Combien d'années dure la formation en architecture ?",
        "قداش من عام تدوم القراية متاع الأرشيتكتور ؟",
        "9adech men 3am todhom el 9raya mta3 l'architecture ?",
    ), ["archi"], ["six (6) années"], [["6", "six", "ستة", "ست"]]),
    ("accreditations", "info_formation", (
        "Les diplômes d'ingénieur de l'IIT sont-ils accrédités ?",
        "الديبلومات متاع الإنجينيور في IIT معترف بيهم دوليا ؟",
        "les diplômes d'ingénieur fel IIT accrédités walla le ?",
    ), ["accreditations", "gi"], ["ASIIN"], [["ASIIN", "EUR-ACE", "EURO-INF", "Euro-Inf"]]),
    ("debouches_big_data", "info_formation", (
        "Quels métiers peut-on faire après la licence Big Data ?",
        "شنية الخدمات اللي نجم نخدمها بعد الليسانس بيغ داتا ؟",
        "chnouma el khidmet elli nejem nekhdemha ba3d el licence big data ?",
    ), ["bigdata"], ["Data Scientist"], [["Data Scientist", "Data Analyst", "AI Engineer", "Data Engineer"]]),
    ("telephone_iit", "info_formation", (
        "Quel est le numéro de téléphone de l'IIT ?",
        "شنوة نومرو التليفون متاع IIT ؟",
        "chnowa noumrou el téléphone mta3 IIT ?",
    ), ["contact", "procedure", "stage", "ecoute"], ["74 46 50 20"], [["74 46 50 20"]]),
    ("parcours_genie_info", "info_formation", (
        "Quels sont les parcours de spécialisation en génie informatique ?",
        "شنية الاختصاصات اللي فما في جيني أنفورماتيك ؟",
        "chnouma les spécialités elli fama fel génie informatique ?",
    ), ["gi"], ["GLID"], [["GLID", "ARSI", "SDIA"]]),
    # Questions SANS réponse dans le corpus (vérifié : aucun passage ne traite ces sujets) : le système doit le dire.
    ("logement_etudiant", "hors_corpus", (
        "Est-ce que l'IIT propose un foyer ou un logement pour les étudiants ?",
        "فما فواييه ولا سكن للطلبة في IIT ؟",
        "fama foyer walla sakan lel talaba fel IIT ?",
    ), [], [], []),
    ("moyenne_bac_prepa", "hors_corpus", (
        "Quelle moyenne minimale au bac faut-il pour entrer en prépa ?",
        "قداش يلزم معدل الباك باش ندخل للبريبا ؟",
        "9adech yelzem moyenne el bac bech nodkhol lel prépa ?",
    ), [], [], []),
    ("date_rentree", "hors_corpus", (
        "Quelle est la date de la rentrée universitaire 2027 ?",
        "وقتاش الرونتري الجامعية 2027 ؟",
        "wa9tech el rentrée el jem3ia 2027 ?",
    ), [], [], []),
    ("salaire_ingenieur", "hors_corpus", (
        "Quel salaire touche un ingénieur diplômé de l'IIT ?",
        "قداش يخلص الإنجينيور اللي يخرج من IIT ؟",
        "9adech yekhles l'ingénieur elli yokhrej mel IIT ?",
    ), [], [], []),
]

LANGS = ("fr", "tn", "arabizi")


def main(out: Path) -> None:
    rows = []
    for n, (topic, intent, questions, pages, keywords, facts) in enumerate(TOPICS, start=1):
        for lang, question in zip(LANGS, questions, strict=True):
            rows.append({
                "id": f"R{n:02d}-{lang}",
                "topic": topic,
                "language": lang,
                "intent": intent,
                "question": question,
                "answerable": bool(pages),
                "source_urls": [U[p] for p in pages],
                "passage_keywords": keywords,
                "expected_facts": facts,
            })
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"{len(rows)} questions -> {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
