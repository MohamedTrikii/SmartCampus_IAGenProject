# Suivi du candidat : messages, relances et emails

Application du processus P6 ([acteurs-processus.md](acteurs-processus.md)).

## Messages à chaque étape

`change_status()` crée la notification : la règle est donc la même pour l'API, l'agent et les tâches planifiées.

| Nouvelle étape | Message au candidat |
|---|---|
| Soumise | dossier bien reçu |
| Complément demandé | ce qui manque (commentaire du responsable) |
| En attente de QCM | le QCM est ouvert |
| Prête pour l'entretien | choisir un rendez-vous |
| Entretien planifié | date, heure de Tunis et lieu |
| Acceptée ou refusée | « une décision a été prise » : **la décision n'est pas écrite dans l'email**, elle se lit après connexion |
| Inscrit, abandonnée | inscription enregistrée, dossier fermé |

La veille d'un rendez-vous, un rappel est envoyé.

## Relances

Seulement quand on attend le candidat : brouillon, complément demandé, QCM à passer, rendez-vous à choisir.

| Sans activité depuis | Action |
|---|---|
| 3 jours | relance n°1 |
| + 4 jours | relance n°2, avec une proposition d'aide |
| + 4 jours | dossier confié au responsable de l'établissement (à défaut, un administrateur), qui reçoit un message |
| + 30 jours | dossier passé à *Abandonnée* |

Toute action du candidat (brouillon, pièce, QCM, envoi) remet le compteur à zéro. Le délai de 4 jours avant le
conseiller n'est pas fixé par le processus P6 : valeur proposée, **TODO : à valider par l'équipe**
(`NEXT_STEP_DAYS` dans `app/services/follow_up.py`).

Les textes sont des modèles fixes (`app/domain/messages.py`), pas des textes du LLM comme P6 l'envisageait : un message
officiel ne doit contenir aucune information inventée.

## Où vont les messages

- **Mon espace** : toujours.
- **Email** : seulement si `SMTP_HOST` est rempli dans `.env` (variables `SMTP_*`). Avec Docker, le service `scheduler`
  envoie chaque minute et lance les relances toutes les heures. Sans Docker : `python -m scripts.suivi` (`--dry-run`
  pour voir le bilan sans rien faire).
- Si le serveur d'email est en panne, l'envoi est retenté pendant 2 jours. Une adresse refusée passe en *Échec*.

## Limites

- L'adresse email n'est pas vérifiée à l'inscription : **à faire avant un usage réel**, sinon un message peut partir
  chez quelqu'un d'autre.
- Messages en français seulement.
- Les demandes d'équivalence n'envoient pas encore de message.
