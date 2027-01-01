# Guide de la version pilote (SA-102)

Installer SmartCampus AI, l'utiliser comme candidat ou comme responsable, et préparer la démo.
Version visée : `v0.3.0-sprint3`. Pour développer le projet, voir plutôt le [README](../README.md).

- [1. Installer et lancer](#1-installer-et-lancer)
- [2. Préparer les données de démonstration](#2-préparer-les-données-de-démonstration)
- [3. Guide du candidat](#3-guide-du-candidat)
- [4. Guide du responsable](#4-guide-du-responsable)
- [5. Scénario de démo](#5-scénario-de-démo)
- [6. En cas de problème](#6-en-cas-de-problème)
- [7. Limites de la version pilote](#7-limites-de-la-version-pilote)

## 1. Installer et lancer

**Il faut** : Windows, [Docker Desktop](https://www.docker.com/products/docker-desktop/), Git et un accès à
internet. Les ports 3000, 5433, 8000 et 11434 doivent être libres.

```powershell
git clone https://github.com/MohamedTrikii/SmartCampus_IAGenProject.git smartcampus-ai
cd smartcampus-ai
```

Choisir ensuite **une** façon de démarrer :

| Commande | Réponses du chat | Pour |
|---|---|---|
| `.\demarrer.bat -Fake` | simulées, instantanées | montrer les écrans sur un petit poste |
| `.\demarrer.bat -Modele qwen2.5:3b` | vrai modèle, **sans** documents officiels | essayer le chat |
| `.\demarrer.bat -Modele qwen2.5:3b -Rag` | vrai modèle, **avec** sources officielles | la démo complète |
| ajouter `-Voix` | message vocal dans le chat ([détails](message-vocal.md)) | dicter en français ou en tunisien |

Le premier lancement construit les images (5 à 10 minutes), puis lit les formations sur les sites officiels (environ
10 minutes). Le script crée le fichier `.env` et ouvre l'application à la fin.

| Adresse | Contenu |
|---|---|
| http://localhost:3000 | l'application |
| http://localhost:8000/docs | l'API (Swagger), pour ce qui n'a pas encore d'écran |

**Mémoire** : `-Rag` demande environ 2 Go de plus. Sur un PC de 16 Go, Docker s'est arrêté quand le modèle de langage,
E5 et PostgreSQL tournaient ensemble avec d'autres logiciels. Fermer le reste, ou prendre une machine plus puissante.

**Arrêter** : `.\arreter.bat` (les données sont conservées).

## 2. Préparer les données de démonstration

L'application étant lancée :

```powershell
# avec -Rag : publie les documents officiels et calcule l'index (plusieurs minutes)
docker compose exec backend python -m scripts.demo --publier

# sans -Rag : même chose, sans l'index (le chat répond sans sources)
docker compose exec backend python -m scripts.demo --publier --sans-index
```

La commande crée un compte candidat et des créneaux d'entretien, puis affiche un bilan et ce qui manque. Elle peut être
relancée sans créer de doublon. Détails : [demo.md](demo.md).

### Comptes

| Compte | Email par défaut | Mot de passe (fichier `.env`) |
|---|---|---|
| Administrateur | `admin@smartcampus.local` | `ADMIN_PASSWORD` |
| Candidat de démo | `candidat.demo@smartcampus.local` | `DEMO_CANDIDATE_PASSWORD` |

Ces mots de passe sont connus de tous : les changer dans `.env` **avant** le premier lancement si l'application est
accessible à d'autres personnes.

### Créer un responsable d'entretien

Il est **indispensable pour la démo** : lui seul peut accepter ou refuser un dossier après l'entretien, l'administrateur
ne le peut pas. Il n'y a pas encore d'écran pour cela. Dans PowerShell, en adaptant les valeurs :

```powershell
$api = "http://localhost:8000/api/v1"
$adminEmail = "admin@smartcampus.local"
$adminPassword = "<ADMIN_PASSWORD du fichier .env>"
$email = "entretien.demo@exemple.tn"
$password = "<mot de passe d'au moins 8 caractères>"

$jeton = (Invoke-RestMethod "$api/auth/login" -Method Post -Body @{ username = $adminEmail; password = $adminPassword }).access_token
$compte = Invoke-RestMethod "$api/auth/register" -Method Post -ContentType "application/json" -Body (@{ email = $email; password = $password; full_name = "Responsable Entretien" } | ConvertTo-Json)
Invoke-RestMethod "$api/users/$($compte.id)/role" -Method Patch -ContentType "application/json" -Headers @{ Authorization = "Bearer $jeton" } -Body (@{ role = "interviewer" } | ConvertTo-Json)
```

Autres rôles possibles : `academic_iit`, `academic_isb`, `direction`, `admin`. Une adresse en `.local` est refusée à
l'inscription.

## 3. Guide du candidat

**Sans compte**

- **Discuter** : poser une question en français, en tunisien ou en Arabizi. Si la réponse s'appuie sur un document
  officiel, la source est affichée dessous. Un lien s'ouvre quand le document vient du site de l'établissement.
- **Formations** : chercher une formation, voir ses conditions, ses frais et ses matières. « Non communiqué » veut dire
  que le site officiel ne donne pas l'information.
- **Orientation** : saisir son profil pour trier les formations. « Conditions d'accès non renseignées » veut dire que
  l'application ne peut pas se prononcer. Le résultat est indicatif.

**Avec un compte candidat**

| Étape | Page | Ce que fait le candidat | Ensuite |
|---|---|---|---|
| 1 | Préinscription | choisit une formation, complète ses informations, donne son accord et soumet | un responsable examine le dossier |
| 2 | QCM | répond aux questions, peut s'arrêter et reprendre | la page de rendez-vous s'ouvre |
| 3 | Rendez-vous | choisit un créneau libre et confirme | l'entretien a lieu |
| 4 | Préinscription ou Mon espace | suit l'état de son dossier | la décision est prise par une personne |

Une conversation commencée sans compte continue après l'inscription. Sur téléphone, toutes les pages sont sous le
bouton **Menu**.

L'application n'envoie pas encore d'email : il faut revenir voir l'état du dossier.

## 4. Guide du responsable

Après la connexion, ouvrir **Gestion**. Chacun ne voit que les écrans de son rôle :

| Écran | Administrateur | Resp. académique IIT / ISB | Resp. d'entretien | Direction |
|---|---|---|---|---|
| Documents officiels | oui | – | – | – |
| Catalogue et tarifs | oui | oui | – | consultation |
| Dossiers des candidats | oui | son établissement | oui | consultation |

### Traiter un dossier (Gestion › Dossiers des candidats)

| État du dossier | Qui agit | Boutons |
|---|---|---|
| Soumise | administrateur ou resp. académique | Prendre en traitement |
| En traitement | administrateur ou resp. académique | Valider pour QCM · Demander un complément · Refuser |
| En attente QCM, puis Prête entretien | le candidat | – |
| Entretien planifié | **resp. d'entretien** | Accepter · Refuser · Demander un complément |
| Acceptée | administrateur ou resp. académique | Finaliser l'inscription |

Un commentaire est obligatoire pour refuser. Chaque changement est gardé dans l'historique du dossier. La synthèse du
QCM aide à préparer l'entretien : elle ne décide de rien.

### Publier un document (Gestion › Documents officiels)

1. Déposer un PDF (10 Mio au plus) avec son titre et son type. Il n'est **pas** encore visible par le chat.
2. Le relire, puis cliquer sur **Publier**.
3. Vérifier qu'il est indexé (il faut avoir démarré avec `-Rag`) : le chat peut alors le citer.

**Retirer de la publication** empêche aussitôt le chat de le citer.

### Mettre à jour le catalogue (Gestion › Catalogue et tarifs)

Les formations et les frais viennent des sites officiels : ils ne se saisissent pas à la main. L'administrateur lance
d'abord la simulation, la relit, puis lance la synchronisation réelle. Une mise à jour automatique a aussi lieu toutes
les 24 heures.

### Ce qui se fait encore dans Swagger

Sur http://localhost:8000/docs, bouton **Authorize** avec l'email et le mot de passe :

| Besoin | Route | Rôles |
|---|---|---|
| Saisir les conditions d'accès et les remises | `POST /rules` ([règles métier](regles-metier.md)) | administrateur, direction, resp. académique |
| Ajouter des questions de QCM | `POST /programs/{code}/question-bank` | administrateur, resp. académique |
| Publier un créneau d'entretien | `POST /availability-slots` | resp. d'entretien, administrateur |

Les conditions d'accès doivent venir de l'établissement : ne jamais les inventer pour la démo.

## 5. Scénario de démo

**La veille**

- [ ] Lancer l'application et préparer les données (parties 1 et 2) sur la machine de la démo.
- [ ] Créer le responsable d'entretien.
- [ ] Jouer le scénario en entier avec le vrai modèle, et noter le temps de réponse du chat.
- [ ] Vérifier qu'il reste des créneaux libres : ceux de la démo couvrent les 3 prochains jours ouvrés.
- [ ] Garder les [captures des parcours](tests-parcours.md) ouvertes, au cas où la machine ralentit.

**Le jour même** : ouvrir trois fenêtres séparées (navigation privée ou autre navigateur) pour le candidat,
l'administrateur et le responsable d'entretien.

| # | Qui | Action | À montrer |
|---|---|---|---|
| 1 | Visiteur | pose une question sur une formation dans le chat | réponse sans compte, avec sa source |
| 2 | Visiteur | écrit « nheb na3mel preinscription » | l'assistant demande un compte, sans donnée personnelle |
| 3 | Candidat | se connecte | la même conversation continue |
| 4 | Candidat | soumet une préinscription | accord obligatoire, référence du dossier |
| 5 | Administrateur | « Prendre en traitement », puis « Valider pour QCM » | historique du dossier |
| 6 | Candidat | répond au QCM | reprise possible, aucune note affichée |
| 7 | Candidat | réserve un créneau | rendez-vous dans la liste |
| 8 | Resp. d'entretien | lit la synthèse, puis « Accepter » | **la décision est humaine** |
| 9 | Candidat | rouvre Préinscription | dossier « Acceptée » |
| 10 | Administrateur | retire le document cité à l'étape 1, puis repose la question | le chat ne cite plus **ce** document |

Après la démo, republier le document de l'étape 10.

## 6. En cas de problème

| Problème | Que faire |
|---|---|
| Docker ne démarre pas | ouvrir Docker Desktop, attendre qu'il soit prêt, relancer `demarrer.bat` |
| « Le backend ne répond pas encore » | `docker compose logs backend`, puis relancer `demarrer.bat` |
| Le chat répond « [fake-llm] … » | le modèle est simulé : relancer avec `-Modele qwen2.5:3b` |
| Le chat répond sans source | vérifier : démarrage avec `-Rag`, document publié et indexé |
| Le chat est très lent ou Docker s'arrête | mémoire insuffisante : fermer les autres logiciels, ou démarrer avec `-Fake` |
| Aucune formation | `.\demarrer.bat -Synchro` (accès aux sites officiels nécessaire) |
| Aucun créneau libre | relancer la commande de la partie 2 |
| « Trop de requêtes » à la connexion | attendre une minute (10 essais ratés par minute au plus) |
| Retour à la page de connexion | la session dure 60 minutes : se reconnecter |

## 7. Limites de la version pilote

- **Assistant** : avec le modèle par défaut, l'Arabizi est mal compris dans environ la moitié des questions du banc
  d'essai ([choix-llm.md](choix-llm.md)). Le chat peut aussi citer un document proche du sujet sans répondre à la
  question : vérifier la source.
- **Parcours réel** : les tests automatiques utilisent un modèle simulé. L'ensemble vrai modèle, E5 et PostgreSQL
  n'a pas encore été joué en entier.
- **ISB** : son site bloque la lecture automatique, donc ses formations manquent au catalogue.
- **Conditions d'accès** : aucune n'est fournie. L'orientation ne peut pas dire si un profil convient tant qu'un
  responsable ne les a pas saisies.
- **Pas encore disponible** : report ou annulation d'un rendez-vous, écran candidat pour les équivalences,
  « mot de passe oublié ».
- **Emails** : non envoyés tant que `SMTP_HOST` est vide dans `.env` ; les messages et relances restent visibles dans
  *Mon espace* ([détails](suivi-candidat.md)).
- **Texte de consentement** : rédigé par l'équipe. TODO : le faire valider par l'établissement avant tout usage réel.
