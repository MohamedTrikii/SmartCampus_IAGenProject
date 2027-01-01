# Synchronisation automatique du catalogue (SA-19)

Le catalogue des formations (formations, conditions d'accès, débouchés, frais) est **rempli et mis à jour
automatiquement** à partir des sites officiels. Personne ne saisit les formations à la main.

| Code | Site | Nom officiel (lu sur les sites) | Résultat de la 1ʳᵉ synchro (18/11/2026) |
|---|---|---|---|
| IIT | https://iit.tn/ | Institut International de Technologie | 69 pages, **17 formations** (prépa, 8 licences, 6 filières ingénieur, mastère, architecture) avec frais |
| ISB | https://isb.tn/ | International School of Business | 13 formations depuis le 01/01/2027 ; en novembre 2026, le site renvoyait une page « Security check » aux robots |
| ISA | https://isa.tn/ | IIT Section of Architecture | 25 pages, **6 formations** (architecture « six ans », génies, mastères), sans frais affichés |
| 2I2S | https://2i2s.tn/ | École Internationale des Sciences de Santé | 32 pages, **1 formation** (Licence en Sciences Infirmières, 3 ans) |
| NAU | https://nau.tn/ | North American Private University | 8 pages gardées pour le RAG ; site du groupe (liste IIT, ISB, ISA), **aucune formation attendue** |

Configuration : `backend/app/scraping/sources.py` (ajouter un site = ajouter une entrée).

## Fonctionnement

```mermaid
flowchart LR
    A[robots.txt] --> B[Sitemap WordPress<br/>sinon liens internes, profondeur 2]
    B --> C[Pages candidates]
    C --> D{Page de formation ?<br/>niveau + frais / conditions / débouchés}
    D -- non --> E[(official_documents<br/>corpus RAG)]
    D -- oui --> F[Extraction par règles]
    F --> G{SYNC_USE_LLM ?}
    G -- oui --> H[LLM complète les champs vides<br/>chaque valeur vérifiée dans la page]
    G -- non --> I
    H --> I{Comparaison avec la base}
    I -- nouvelle --> J[Création]
    I -- page modifiée --> K[Mise à jour + différences]
    I -- identique --> L[Rien]
    I -- saisie manuelle --> M[Ignorée : verrouillée]
    I -- page 404/410 --> N[Désactivation]
    J & K & N --> O[(catalog_sync_runs<br/>journal)]
```

## Règles de fiabilité

1. **Rien n'est inventé.** On ne garde que ce qui est écrit sur la page. Exemple : si la durée n'est pas indiquée,
   le champ reste vide. Quand le LLM est activé, chaque valeur qu'il propose (durée, débouché, section du bac…)
   doit apparaître dans le texte de la page, sinon elle est rejetée (test `test_llm_values_not_in_page_are_rejected`).
2. **Traçabilité.** Chaque formation garde `source_url`, `last_synced_at` et l'empreinte de la page. Chaque
   exécution est enregistrée dans `catalog_sync_runs`, avec le détail des champs modifiés (avant / après).
3. **Corrections manuelles prioritaires.** Une formation saisie dans `data/catalogue.json` est verrouillée
   (`data_source = manual`) : la synchronisation ne l'écrase jamais.
4. **Prudence.** Une formation n'est désactivée que si sa page répond 404 ou 410, jamais sur une coupure réseau.
   Exception : l'accueil du site et les pages institutionnelles (`not_program_paths` dans `sources.py`) ne sont
   jamais des formations ; une fiche créée à tort par une ancienne version est désactivée à la synchro suivante.
   Les fichiers techniques (`.kml`, `.xml`, `.json`…) ne sont ni lus ni cités.
   Un site injoignable n'empêche pas la synchronisation des autres.
5. **Respect des sites.** Le robot respecte `robots.txt`, s'identifie (`SmartCampusAI-bot`), envoie au plus une
   requête par seconde, ne télécharge ni PDF ni images, et visite au plus 150 pages par site.
   Les PDF officiels (règlements, calendriers) passent par `sync_pdf_document` (SA-48) : même User-Agent,
   `robots.txt` vérifié avant le téléchargement, 10 Mio maximum, empreinte SHA-256 pour savoir si le fichier a
   changé (`new`, `changed`, `unchanged`). Son appel par le planificateur et l'indexation dans `rag_chunks`
   arrivent avec SA-49 / SA-50 (une fois le service d'embeddings de SA-53 disponible).
6. **Frais.** Ils sont enregistrés tels qu'affichés, par exemple « 667DT/9 mois » devient le type
   `scolarite_9_mois`, 667 TND. L'année universitaire est celle de la synchronisation. Les sites précisent que ces
   montants sont **indicatifs** : l'assistant doit toujours le dire et renvoyer vers l'établissement.

## Utilisation

```bash
cd backend
python -m scripts.sync_sites --dry-run          # voir ce qui changerait, sans rien enregistrer
python -m scripts.sync_sites                    # synchroniser tous les sites
python -m scripts.sync_sites --site IIT         # un seul site
python -m scripts.sync_sites --use-llm          # compléter avec le LLM (valeurs vérifiées)
```

- **Automatique** : le service `scheduler` de `docker compose` relance la synchro toutes les `SYNC_INTERVAL_HOURS`
  heures (24 par défaut).
- **Purge** : le même service supprime chaque jour les sessions anonymes expirées (voir `docs/architecture.md` §6).
- **API (admin)** : `POST /api/v1/admin/catalog/sync?site=IIT&dry_run=true`, puis `GET /api/v1/admin/catalog/sync-runs`
  pour lire le journal (admin, responsables académiques, direction).

## Vérification sur les vrais sites (18/11/2026)

1. `--dry-run` sur les 5 sites, puis analyse des valeurs extraites page par page.
2. Corrections de l'extracteur, chacune avec un test sur une **page HTML réelle** enregistrée dans
   `backend/tests/fixtures/sites/<site>/reel/` :
   - « Pré-requis : Prépa | Licence | Mastère » faisait classer *Génie des procédés* en licence : le bloc des
     prérequis n'est plus utilisé pour détecter le niveau (`test_real_prerequisite_line_does_not_decide_level`) ;
   - les débouchés et modules de iit.tn ne sont pas des puces `<li>` mais des lignes de texte : lecture des lignes
     sous « Débouchés professionnels » / « Principaux modules », arrêt au pied de page (`test_real_iit_licence_page_big_data`) ;
   - les listes ne sortent plus du contenu principal : le menu du site n'est plus lu comme des débouchés ;
   - deux pages au même code (`genie-mecanique/` et `genie-mecanique-2/`) : la page la plus complète gagne ;
   - un site sans aucune page lisible (ISB) ou sans formation reconnue est signalé dans le journal (`partial`).
3. Synchronisation réelle : 24 formations créées ; un 2ᵉ passage donne 24 « inchangées » (idempotent).

## Le menu du site fait foi (ISB, ISA, 2I2S, 01/01/2027)

Ces sites gardent en ligne des pages oubliées : brouillons (`/__trashed/`), anciennes versions (`…-old/`), formations
de l'IIT recopiées sur isa.tn, site 2I2S en double sous `/public/`. Avec `menu_only=True` (`sources.py`) :

- une formation n'est créée que si sa page est liée depuis l'accueil ; les autres ne sont pas non plus citées par le chat ;
- une formation retirée du menu est désactivée, sauf si le menu est illisible ou si plus aucune formation n'est
  reconnue : dans ce cas rien ne change et le journal le signale ;
- `stale_url_parts` liste les adresses périmées à ne jamais lire.

Résultat sur les vrais sites : 13 formations à l'ISB, 1 à l'ISA, 1 à 2I2S, soit exactement les menus.

Le chatbot lit ces mêmes pages du menu : voir `rag-recherche-reponse.md`, partie 9.

## Limites connues

- **ISB** : le site bloquait le robot en novembre 2026 ; il répond depuis le 01/01/2027. S'il se ferme à nouveau, la
  synchronisation le signale et ne modifie rien.
- **Conditions de bac** publiées pour une partie des formations seulement : 2 licences sur 6 à l'ISB, la licence de
  2I2S ; aucune section précisée pour l'architecture (ISA).
- La **durée** des licences et du cycle ingénieur n'est pas écrite sur iit.tn (elle l'est sur les trois autres sites) : elle reste vide (affichée « non précisée »).
- Les pages en prose (ex. génie mécanique) n'ont pas de liste de débouchés : le champ reste vide ; certaines listes
  contiennent des phrases longues ou un intertitre (ex. « Perspectives » sur isa.tn).
- Une page listant plusieurs formations (ex. « Mastère », « Mastères ») produit **une seule** fiche.
- Les frais de l'ISA et de 2I2S ne sont pas affichés sur leurs pages de formation.
- L'architecture apparaît deux fois : sur iit.tn et sur isa.tn (codes distincts).

## Améliorer l'extracteur

Procédure pour toute formation manquée ou mal lue : enregistrer la page HTML réelle dans
`backend/tests/fixtures/sites/<site>/reel/`, ajouter un test, ajuster l'extracteur, augmenter `EXTRACTOR_VERSION`
(les pages déjà connues sont alors relues), relancer `--dry-run`.
