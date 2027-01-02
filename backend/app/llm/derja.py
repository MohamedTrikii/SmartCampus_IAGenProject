"""Lexique tunisien (Arabizi et lettres arabes) → français, pour aider la recherche et les petits modèles.

Un modèle de 3B comprend mal « 9adech » ou « قداش ». Ce lexique traduit les mots courants sans appel au LLM :
  - `to_french`  : question rendue lisible pour la recherche documentaire (mot à mot, pas une vraie traduction) ;
  - `vocabulary` : sens des mots reconnus, ajouté au prompt du chat.
L'Arabizi n'a pas d'orthographe fixe : `_key` réunit les variantes (kifech = kifach, 7 = h, 9 = q, 5 = kh, ou = w).
Pour enrichir : ajouter une ligne « français : variantes ». Un mot au sens vague ne doit pas être ajouté.
"""
import re
import unicodedata

from app.llm.language import detect_language

# sens français (vide = mot outil sans intérêt pour la recherche) → formes tunisiennes
_LATIN = {
    # questions
    "quoi": "chnowa chnoua chneya chniya chnia chnouma chnuma chnou",
    "comment": "kifech kifeh kifesh kifah",
    "pourquoi": "3lech 3lesh 3leh",
    "combien": "9adech 9addech 9adeh 9addeh gaddech kadech chhal",
    "où": "win winou fin",
    "quand": "wa9tech waktech wa9teh wa9tesh",
    "qui": "chkoun chkun",
    "quel": "anehou anehi ena7ou enehi anahou",
    "est-ce que": "zaama za3ma",
    # verbes et tournures
    "je veux": "nheb n7eb n7ib nhib",
    "tu veux": "theb t7eb",
    "je peux": "nejem nejjem najem najjem n9dar",
    "possible": "ynejem ynajem tnejem momken mumkin",
    "il y a": "fama famma fema femma famech",
    "il n'y a pas": "mafamech mafammech mafamach",
    "il faut": "yelzem yelzemni lazem lezem ylzem lezmni lazemni",
    "étudier": "na9ra n9ra ya9ra ta9ra na9raw ya9raw nokra nakra",
    "études": "9raya l9raya 9rayti 9reya",
    "s'inscrire": "nrasem nrassem nsajel nsajjel nsajl trasem tsajel",
    "inscription": "tarsim tersim trasim tasjil tesjil",
    "payer": "nkhallsou nkhalsou nkhalsouha khlas nkhales nkhalles nkhalas ykhales yekhles tkhales ndfa3 nedfa3",
    "coûter": "yeklef yekellef yet2allaf taklef",
    "travailler": "nekhdem nikhdem yekhdem tekhdem nekhdemha khadem",
    "travail": "khedma 5edma khidma khidmet khdem",
    "faire": "na3mel ta3mel ya3mel n3mel",
    "durer": "todhom yod5ol tdoum ydoum todom",
    "choisir": "nakhtar nekhtar nkhtar takhtar",
    "sortir": "yokhrej nokhrej",
    "entrer": "nodkhel nod5ol nodkhol yodkhel tedkhel",
    "changer": "nbadel nbaddel tbadel",
    "envoyer": "nab3ath nab3eth nib3ath teb3ath",
    "aider": "t3awen t3awenni t3aweni 3aweni",
    "savoir": "na3ref ta3ref nefhem na3rfou",
    "donner": "3tini a3tiwni a3tini 3tiwni ta3ti ya3ti ta3tini a3tini ta3tihom",
    "appeler": "nkalem nkallem tkalem",
    "conseiller": "tonso7ni tonsahni tnsahni nas7a",
    "réussir": "nenja7 ninja7 yenja7 njeh njah",
    # noms
    "cher": "ghali ghaliya 8ali",
    "réduction": "takhfidh takhfith",
    "étapes": "mara7el marahel",
    "demandé": "matloub matlouba",
    "connu": "ma3rouf ma3roufa",
    "partir": "nemchi temchi yemchi nsafer",
    "parler": "na7ki nehki ta7ki",
    "commencer": "yebda tebda nabda yabda",
    "envoyer déposer": "n7ot nhot n9adem n9addem",
    "fois": "marra mara",
    "réponse": "jaweb ijaba",
    "lieu": "blasa",
    "gratuit": "blech balech bleech",
    "argent": "flous flus",
    "prix": "soum souma",
    "année": "3am 3amin snin snine",
    "mois": "chhar chahr chhour",
    "aujourd'hui": "lyoum elyoum",
    "demain": "ghodwa 8odwa",
    "maintenant": "tawa taw tawwa",
    "après": "ba3d ba3ed",
    "avant": "9bal 9bel",
    "différence": "far9 fare9 fer9 elfar9",
    "conditions": "chrout chorout chourout",
    "note moyenne": "mo3adel mou3adel mo3addel moadel",
    "documents": "wra9 wrak wthe2e9 awra9 wthaye9",
    "demande": "matlab mtaleb",
    "bourse": "men7a minha min7a mna7",
    "université": "fac",
    "étranger": "kharej el5arej barra",
    "étudiants": "talaba tolleb toleb tlamdha",
    "professeur": "asteth osteth prof",
    "rendez-vous": "maw3ed maou3ed randevou",
    "numéro de téléphone": "noumrou noumro numrou",
    "logement": "sakan foyer mabit",
    "spécialité": "ikhtisas e5tisas ikhtisass takhasos",
    "types": "anwe3 anwa3 naw3 nou3",
    "diplôme": "chhada chahada chehada chhadet",
    "ingénieur": "mohandes mouhandes mhandes handsa",
    "médecine": "tobb tobba",
    "gestion": "tasarrof tassarof",
    "droit": "7o9ou9 ho9ou9",
    "mathématiques": "riadhiyet math riyadhiyet",
    "informatique": "i3lemia i3lamiya e3lemiya info",
    "adresse": "3onwen 3enwen",
    "nouveau": "jdid jdida",
    "beaucoup": "barcha yesser yasser",
    "meilleur": "a7sen ahsen khir",
    "bien": "behi bahi behya",
    "facile": "sehel sahel sehla",
    "difficile": "s3ib s3iba wa3er",
    "tout": "lkol elkol kol lkoll",
    "supplémentaire": "zeyda zeda zayda",
    "obligatoire": "bessif lezma",
    "bon bien": "behin bahin",
    "moins réduction": "yna99sou yna9sou tna99sou na99sou",
    "accepter": "ya9blou ta9blou ya9bel ta9bel ya9blouni",
    "accepté": "ma9boul ma9boula",
    "France": "fransa",
    "Tunisie": "tounes",
    "participer": "ycharek ncharek nchark tcharek",
    "rester": "no93od yo93od ne93od",
    "devenir": "nwalli ywalli nwali",
    "passer": "n3adi t3adi y3adi",
    "premier": "louwel lowel",
    "dernier": "lekher ekher",
    "trouver": "nal9a nel9a yal9a",
    "valable": "s7i7 sa7i7",
    "existe": "mawjoud mawjouda",
    "se passe": "ysir tsir",
    "une": "wa7da",
    "long": "twil twila",
    # mots outils : retirés de la recherche
    "": "elli illi bech bich mta3 mte3 mta3hom mta3i fel fil mel mil el l w wala walla ya3ni ena enti inti howa heya 7aja haja okhra chay chwaya m3a ma3a wa9t "
        "3la 3al m3a ken kan men ama rahou rani hedha hadha hedhi hadhi heka haka ya sahbi khouya brabi "
        "3andi 3andkom 3andek 3andou andi andkom mouch mich mech moch le lel fi ki kif wa7ed rahi fih fiha fihom 3andou 3andha",
    # suites d'études et rendez-vous
    "continuer": "nkammel nkamel nkemmel tkammel",
    "prendre": "nekhou nakhou ta5ou yekhou",
    "me convient": "ynesbni ynasebni ysa3edni tsla7li yosla7li",
    "reporter": "n2a5er nakher n2akher nwakher",
    "je ne peux pas": "mane9derch mana9derch manejemch manajemch",
    "venir": "nji tji yji",
    "prochaine": "jeya jey",
    "entre": "bin bine",
    "fort": "9wi 9awi 9wiya",
    "faible": "dh3if dha3if d3if",
    "rentrée": "roujou3",
    "merci": "aychek 3aychek",
}
_ARABIC = {
    "quoi": "شنوة شنية شنوا شنيا شنو شنوما اشنوة",
    "comment": "كيفاش كيفاه",
    "pourquoi": "علاش علاه",
    "combien": "قداش قداه بقداش",
    "où": "وين فين",
    "quand": "وقتاش وقتاه",
    "qui": "شكون",
    "je veux": "نحب حابب",
    "possible": "نجم تنجم ينجم ممكن",
    "il y a": "فما فمة ثمة ثما",
    "il faut": "يلزم يلزمني لازم لازمني",
    "étudier": "نقرا نقراو يقرا تقرا ندرس",
    "études": "قراية دراسة قرايتي",
    "s'inscrire": "نرسم نسجل نترسم",
    "inscription": "ترسيم تسجيل",
    "payer": "نخلصو يخلصو نخلص تخلص يخلص ندفع خلاص خلصت يدفع",
    "frais": "معاليم معلوم مصاريف تكاليف",
    "argent": "فلوس مبلغ",
    "étapes": "مراحل مرحلة خطوات",
    "demandé": "مطلوب مطلوبة",
    "connu": "معروف معروفة",
    "partir": "نمشي نسافر",
    "commencer": "يبدا تبدا نبدا",
    "envoyer déposer": "نحط نقدم نبعث",
    "réponse": "جواب",
    "où adresse": "عنوان",
    "travail": "خدمة خدمات شغل",
    "travailler": "نخدم يخدم نخدمها تخدم",
    "faire": "نعمل يعمل تعمل",
    "durer": "تدوم يدوم",
    "choisir": "نختار تختار",
    "se passe": "يصير تصير",
    "entrer": "ندخل يدخل تدخل دخول",
    "continuer": "نكمل يكمل تكمل",
    "prendre": "ناخو ناخذ تاخذ ياخذ ناخد",
    "parler": "نحكي نكلم نتكلم",
    "me convient": "يناسبني تناسبني يصلحلي",
    "responsable": "مسؤول مسؤولة",
    "places": "بلايص بلاصة",
    "rentrée": "رونتري رجوع",
    "fort": "قوي قوية",
    "faible": "ضعيف ضعيفة",
    "semaine": "جمعة",
    "entre": "بين",
    "programmation": "برمجة",
    "mathématiques": "ماط رياضيات",
    "technique": "تقني تقنية",
    "web": "ويب",
    "design": "ديزاين",
    "en ligne": "اونلاين",
    "info": "انفو",
    "école": "مدرسة",
    "donner": "أعطيني اعطيني عطيني تعطيها تعطي يعطي اعطيوني",
    "conseiller": "تنصحني ينصحني نصيحة",
    "admission": "قبول",
    "réduction": "تخفيض تخفيظ ينقص",
    "prix": "سوم ثمن سعر",
    "année": "عام سنة سنين عوام",
    "mois": "شهر شهور",
    "maintenant": "توا",
    "après": "بعد",
    "différence": "فرق",
    "conditions": "شروط شرط",
    "note moyenne": "معدل معدلات",
    "documents": "وراق اوراق وثائق وثيقة",
    "bourses": "منحة منح",
    "université": "جامعة جامعية كلية",
    "étranger": "خارج برا",
    "échange": "تبادل",
    "étudiants": "طلبة طالب تلامذة",
    "rendez-vous": "موعد رنديفو",
    "numéro de téléphone": "نومرو رقم",
    "téléphone": "تليفون هاتف",
    "logement": "سكن مبيت فواييه",
    "spécialités": "اختصاصات اختصاص تخصص",
    "types": "انواع نوع",
    "diplôme": "ديبلوم ديبلومات شهادة شهايد شهادات",
    "reconnu accrédité": "معترف",
    "international": "دوليا دولي",
    "supplémentaire": "نزيدو نزيد زايدة زيادة",
    "tout": "كل",
    "beaucoup": "برشا ياسر",
    "meilleur": "خير احسن",
    "bac": "باك باكالوريا بكالوريا",
    "calendrier dates": "رزنامة تواريخ",
    "stage": "ستاج تربص",
    "sécurité": "أمان سلامة امن",
    "moins réduction": "ينقصو ننقص تنقص",
    "bon bien": "باهي باهية باهين",
    "France": "فرانسا فرنسا",
    "Europe": "اوروبا اوربا",
    "Tunisie": "تونس",
    "accepté": "مقبول مقبولة",
    "accepter": "يقبلو تقبلو يقبل نتقبل",
    "premier": "اول لول",
    "dernier": "اخر لخر",
    "devenir": "نولي يولي تولي",
    "long": "طويل طويلة",
    "obtenir": "نتحصل نحصل يتحصل",
    "demander appeler": "نطلبكم نطلب نتصل",
    "trouver": "نلقى تلقى يلقى",
    "parcours": "بركور باركور",
    "sortir": "نخرج يخرج",
    "participer": "نشارك يشارك",
    "adresse": "بلاصتكم",
    # français écrit en lettres arabes
    "licence": "ليسانس اجازة ليسونس",
    "master": "ماستر ماجستير",
    "prépa": "بريبا تحضيري",
    "cycle": "سيكل",
    "ingénieur": "انجينيور مهندس هندسة",
    "génie": "جيني",
    "informatique": "معلوماتية انفورماتيك اعلامية",
    "réseaux": "ريزو شبكات",
    "cybersécurité": "سيبرسيكيريتي",
    "architecture": "ارشيتكتور معمار",
    "gestion": "تصرف",
    "big": "بيغ",
    "data": "داتا",
    "civil": "سيفيل مدنية",
    "mécanique": "ميكانيك",
    "": "الي اللي باش متاع متاعي في من مع على ولا كان و انا هو هي موش عندي عندكم توة يعني هذا هذي اما حاجة وقت مرة وحدة اذا كامل غير واحد شوية كي الواحد فيه فيها فيهم عندو عندها وحدو لا بيهم",
}
# mots français que `_key` confondrait avec un mot tunisien : jamais traduits
_FRENCH = set("le la les l en et est a à au aux mal fin car par pas ton tes sa se ce on ou où si tu il elle un une de "
              "des du je me ma mes mon lui leur tous tout toute toutes même mais bien bon big data web mine mines "
              "fil film fac math info prof foyer que qui quoi quel quelle quels quelles office face chaîne chaine fiche famille loin mère profit amené menée machin main mail aime somme lié allié année".split())
_TOKEN = re.compile(r"[\w'ً-ْ-]+|[^\w\s]+")
_ARABIC_LETTERS = re.compile(r"[ء-ي]")


def _key(word: str) -> str:
    """Forme commune des variantes d'écriture d'un mot en Arabizi."""
    word = "".join(c for c in unicodedata.normalize("NFD", word.lower()) if unicodedata.category(c) != "Mn")
    word = word.replace("sh", "ch").replace("5", "kh").replace("7", "h").replace("8", "gh").replace("q", "9")
    word = re.sub(r"ou|[ouw]", "o", word)
    word = re.sub(r"[aei]|y(?![aeio])", "a", word)
    return re.sub(r"(.)\1+", r"\1", word)


def _arabic_key(word: str) -> str:
    word = "".join(c for c in word if unicodedata.category(c) not in ("Mn", "Lm"))
    return re.sub("[أإآٱ]", "ا", word).replace("ى", "ي").replace("ة", "ه")


_BY_KEY = {_key(form): french for french, forms in _LATIN.items() for form in forms.split()}
_BY_ARABIC = {_arabic_key(form): french for french, forms in _ARABIC.items() for form in forms.split()}
_PREFIXES = ("وال", "بال", "فال", "لل", "ال", "و", "ف", "ب", "ل")
_SUFFIXES = ("وها", "وهم", "كم", "هم", "ها", "ني", "لي", "ين", "ات", "و", "ي", "ك", "ه")
_LATIN_PREFIXES = tuple(_key(p) for p in ("el", "l", "b", "f", "w"))
_LATIN_SUFFIXES = tuple(dict.fromkeys(_key(x) for x in ("ouha", "ouhom", "kom", "hom", "ha", "ni", "li", "in", "et", "ou", "ek", "i")))


def _meaning(token: str) -> str | None:
    """Sens français ; "" pour un mot outil ; None si le mot est inconnu."""
    if _ARABIC_LETTERS.search(token):
        return _lookup(_arabic_key(token), _BY_ARABIC, _PREFIXES, _SUFFIXES)
    if token.lower() in _FRENCH or token.isdigit():
        return None
    return _lookup(_key(token), _BY_KEY, _LATIN_PREFIXES, _LATIN_SUFFIXES)


def _lookup(word: str, lexicon: dict[str, str], prefixes: tuple, suffixes: tuple) -> str | None:
    """Mot tel quel, puis sans article ou préposition collés (« lkhedma », « b9adech »), puis sans pronom ou pluriel
    (« mte3kom », « nsajlou ») ; une racine de moins de 3 lettres n'est pas retenue."""
    if word in lexicon:
        return lexicon[word]
    for suffix in ("", *suffixes):
        for prefix in ("", *prefixes):
            if word.startswith(prefix) and word.endswith(suffix):
                root = word[len(prefix):len(word) - len(suffix)]
                if len(root) >= 3 and root in lexicon:
                    return lexicon[root]
    return None


def to_french(text: str) -> str:
    """Mots tunisiens remplacés par leur sens, mots outils retirés ; le reste (français, noms propres) est gardé."""
    words = [(t, _meaning(t)) for t in _TOKEN.findall(text)]
    return " ".join(t if meaning is None else meaning for t, meaning in words if meaning != "").strip()


def vocabulary_note(text: str) -> str:
    """Ligne du prompt du chat qui donne au modèle le sens des mots tunisiens du message."""
    words = vocabulary(text)
    if not words:
        return ""
    return ("VOCABULARY of the candidate's message (Tunisian = French, approximate, never mention this list): "
            + "; ".join(f"{word} = {meaning}" for word, meaning in words.items()))


def vocabulary(text: str) -> dict[str, str]:
    """Mots du message reconnus par le lexique, avec leur sens (vide si le message est en français)."""
    if detect_language(text) == "fr":
        return {}
    return {t: meaning for t in _TOKEN.findall(text) if (meaning := _meaning(t))}
