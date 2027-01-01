# Préparer une démo (SA-100)

`scripts/demo.py` prépare la base en une commande et dit ce qui manque encore. Toutes les étapes peuvent être
relancées sans risque : rien n'est créé deux fois, et une décision déjà prise par un responsable (document retiré)
n'est pas annulée.

## Commandes

Depuis `backend/`, base démarrée (`docker compose up -d db`) et migrations appliquées (`alembic upgrade head`) :

```powershell
python -m scripts.demo --dry-run              # montre ce qui serait fait, n'enregistre rien
python -m scripts.demo --synchro --publier    # première démo : catalogue + documents publiés + index RAG
python -m scripts.demo --publier --sans-index # poste sans sentence-transformers (le chat répondra sans sources)
```

| Option | Effet |
|---|---|
| *(aucune)* | compte admin et établissements (`seed`), fiches des documents officiels **non publiées**, index RAG s'il manque, compte candidat de démo, créneaux d'entretien de démo s'il en manque, bilan |
| `--synchro` | synchronise d'abord les formations depuis les sites officiels (accès réseau, quelques minutes) |
| `--publier` | publie les documents officiels du corpus : c'est la décision de la personne qui lance le script, comme le bouton du responsable |
| `--sans-index` | ne calcule pas les embeddings E5 (environ 2 Go de mémoire en plus, `requirements-rag.txt`) |
| `--dry-run` | n'enregistre rien |

## D'où viennent les données

- **Formations** : sites officiels (`scripts.sync_sites`, voir `synchro-catalogue.md`).
- **Documents officiels** : une fiche par page ou PDF des fichiers `data/processed/iit_documents_chunked.jsonl`
  (IIT) et `ecoles_documents_chunked.jsonl` (ISB, ISA, 2I2S), extraits des sites. La fiche est reliée à ses passages par l'URL : c'est la jointure utilisée par la recherche du
  chat (`app/services/semantic_search.py`). La page d'exemple de WordPress (`/page-d-exemple/`) n'est jamais publiée.
- **Comptes** : `ADMIN_EMAIL` / `ADMIN_PASSWORD` et `DEMO_CANDIDATE_EMAIL` / `DEMO_CANDIDATE_PASSWORD` du `.env`.
  Les valeurs par défaut sont des valeurs de démo : à changer hors poste de développement.
- **Créneaux d'entretien** : 9 créneaux de 30 minutes au nom du compte admin (3 prochains jours ouvrés, à 9 h,
  10 h et 11 h, heure de Tunis), lieu « Démo : lieu à confirmer par le responsable d'entretien ». Ce n'est pas un
  calendrier officiel : les vrais créneaux sont créés par les responsables (`POST /availability-slots`). Relancer
  le script ne crée pas de doublon. Les jours fériés ne sont pas pris en compte.

## Ce que le script ne fait pas

- **Règles d'éligibilité** : jamais créées par le script. Sans règle, l'orientation range toutes les
  formations sous « conditions non renseignées » : un responsable académique doit valider les conditions dans *Gestion → Règles d'orientation*.
- **Décisions officielles** : aucune préinscription, aucun statut de dossier n'est créé. Pour réserver un
  créneau, le dossier du candidat doit être « prêt pour un entretien » (`prete_entretien`) : il y passe après le
  QCM, une fois la synthèse générée (`app/domain/workflow.py`). Le script ne force pas ce statut.

## Exemple de bilan

```text
Démo SmartCampus AI

  Formations actives      : 65
  Documents officiels     : 67 (+67 créés)
  Documents publiés       : 66 (+66 publiés)
      non publié (pas du contenu officiel) : https://iit.tn/page-d-exemple/
  Passages indexés (RAG)  : 216 / 216 — 216 passages indexés avec intfloat/multilingual-e5-base
  Créneaux libres à venir : 9 (+9 créés pour la démo)
  Règles d'éligibilité    : 0
  Compte admin            : admin@smartcampus.local
  Compte candidat de démo : candidat.demo@smartcampus.local (créé)
  Mots de passe           : ADMIN_PASSWORD et DEMO_CANDIDATE_PASSWORD du fichier .env

À faire :
  - Aucune règle d'éligibilité : toutes les formations seront « conditions non renseignées » dans l'orientation. …
```
