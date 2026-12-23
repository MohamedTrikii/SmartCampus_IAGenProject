# Organisation Scrum de l'équipe

SmartCampus AI est mené en Scrum, avec des sprints courts et un incrément livré sur `main` à la fin de chaque sprint.
Les tickets `SA-xx` de Project Supervision (Visiora) restent la référence de l'encadrant ; GitHub en est le miroir
de travail pour l'équipe : issues, branches, PR, tableau et releases.

## 1. Calendrier des sprints

| Sprint | Période | Objectif | Livraison sur `main` |
|---|---|---|---|
| Sprint 0 « Initialisation » | 10 → 16/11/2026 | cadrage, acteurs et processus, architecture, monorepo | `v0.0.0-sprint0` |
| Sprint 1 « Socle technique » | 17 → 27/11/2026 | backend, base et migrations, catalogue synchronisé, sessions, auth, choix du LLM | `v0.1.0-sprint1` |
| Sprint 2 « RAG, agent et services » | 28/11 → 13/12/2026 | documents officiels, RAG pgvector, agent IA, équivalence, préinscription, rendez-vous, entretien | `v0.2.0-sprint2` |

Chaque sprint correspond à une **itération** du champ *Sprint* du tableau et à une **milestone** du dépôt.

## 2. Rôles

| Rôle | Qui | Responsabilité |
|---|---|---|
| Product Owner | TODO : à confirmer par l'équipe (encadrant ?) | priorise le backlog, accepte les stories à la revue |
| Scrum Master / coordination | Mohamed TRIKI | anime les cérémonies, lève les blocages, intègre le sprint et le livre sur `main` |
| Équipe de développement | Mohamed TRIKI, Skandar Soussi, Yassine Koubaa, Ibrahim Ben Abdallah | estime, développe, relit (voir `docs/repartition-equipe.md`) |

## 3. Artefacts sur GitHub

| Artefact Scrum | Où le trouver |
|---|---|
| Product backlog | [Project « SmartCampus AI — Scrum »](https://github.com/users/MohamedTrikii/projects/7), vue *Product Backlog* (tableau trié par priorité) |
| Sprint backlog | vue *Sprint courant* (kanban du sprint en cours, par membre) ; vue *Par membre* (travail livré par chacun) ; vue *Mes tâches* |
| Avancement | vue *Kanban*, vue *Roadmap* (frise des sprints), barre de progression des milestones |
| Hiérarchie | Epic → Story → Tâche `SA-xx`, en **sous-issues** (barre *Sub-issues progress*) |
| Incrément | un commit par sprint sur `main`, tag `v0.N.0-sprintN` et GitHub Release |
| Revue | `docs/sprintN-review.md` (démo, preuves, rétrospective) |

### Champs du tableau

- **Status** : `Backlog` → `Todo` → `In Progress` → `In Review` → `Done` (et `Blocked` si une dépendance bloque).
- **Sprint** : itération (Sprint 0, 1, 2…).
- **Type** : Epic, Story, Tâche, Anomalie, Spike (étude).
- **Epic** : EP-01 Cadrage et conception · EP-02 Socle technique · EP-03 LLM et évaluation · EP-04 Gestion documentaire ·
  EP-05 RAG · EP-06 Agent IA et orientation · EP-07 Services au candidat · EP-08 Interface candidat ·
  EP-09 Dashboard responsable · EP-10 Intégration et version pilote.
- **Priorité** (MoSCoW) : Must, Should, Could, Won't (cette version).
- **Points** : estimation relative en suite de Fibonacci (1, 2, 3, 5, 8, 13), fixée en planning poker.
- **Domaine** : label `agent`, `rag`, `documents`, `évaluation`, `frontend`, `sécurité`, `infra`, `documentation`.

## 4. Cérémonies

| Cérémonie | Quand | Durée | Résultat |
|---|---|---|---|
| Sprint planning | 1er jour du sprint | 1 h | objectif du sprint, stories choisies, tâches `SA-xx` estimées et assignées, milestone et itération remplies |
| Daily | chaque jour de travail | 10 min | hier / aujourd'hui / blocages ; tableau à jour (*In Progress*, *Blocked*) |
| Affinage du backlog | milieu de sprint | 30 min | stories du sprint suivant prêtes (Definition of Ready) |
| Revue de sprint | dernier jour | 30 min | démo sur `develop`, stories acceptées ou reportées, `docs/sprintN-review.md` |
| Rétrospective | après la revue | 20 min | à garder / à améliorer / actions, notées dans la revue |

## 5. Definition of Ready (une story peut entrer dans un sprint)

- [ ] écrite sous la forme « En tant que … je veux … afin de … », avec des critères d'acceptation vérifiables ;
- [ ] découpée en tâches `SA-xx` (sous-issues) de 1 à 3 jours, chacune avec un responsable ;
- [ ] estimée (Points), priorisée (MoSCoW), rattachée à un epic ;
- [ ] données officielles nécessaires identifiées (sinon TODO explicite, jamais inventées).

## 6. Definition of Done (une tâche est *Done*)

- [ ] code sur une branche `feature/SA-xx-nom`, commits `SA-xx: …` ;
- [ ] tests pytest (et `npm run build` si frontend) ; CI verte ;
- [ ] migration Alembic upgrade **et** downgrade testée si le schéma change ;
- [ ] documentation à jour (`docs/api.md`, `docs/modele-donnees.md`…) ;
- [ ] PR relue et approuvée par un autre membre, fusionnée dans `develop` ;
- [ ] l'issue est fermée (automatique avec `Closes #n`) et passe en *Done* sur le tableau.

Une **story** est *Done* quand toutes ses tâches le sont et que ses critères d'acceptation sont montrés à la revue.

## 7. Branches et historique

```
feature/SA-xx-nom ──PR + relecture + CI──► develop ──(fin de sprint) PR « Sprint N » en squash──► main ──► tag + Release
                                              ▲                                                    │
                                              └────────── PR main → develop (rattachement) ◄───────┘
```

- `develop` garde **tout le détail** : une PR par tâche, avec son numéro `SA-xx`.
- `main` ne contient que **les incréments** : le commit d'initialisation, puis un commit par sprint
  (`Sprint 0 — Initialisation`, `Sprint 1 — Socle technique`, `Sprint 2 — RAG, agent et services`…).
  `git log --oneline main` se lit comme le journal des livraisons.

### Livrer un sprint sur `main`

1. Vérifier la checklist du modèle *livraison-sprint* (CI verte, migrations, revue écrite).
2. Ouvrir la PR `develop` → `main` intitulée `Sprint N — <objectif>` avec le modèle
   (`?template=livraison-sprint.md`), la faire approuver, puis la fusionner avec **Squash and merge** :
   titre `Sprint N — <objectif>`, message = contenu du sprint, dernière ligne
   `Historique détaillé : branche develop (PR #a à #b).`
3. Tag et release :
   ```bash
   git fetch origin && git tag -a v0.N.0-sprintN origin/main -m "Sprint N — <objectif>"
   git push origin v0.N.0-sprintN
   gh release create v0.N.0-sprintN --title "v0.N.0 — Sprint N « <objectif> »" --notes-file docs/sprintN-review.md
   ```
4. Rattacher `develop` au nouveau commit de `main` (sinon la livraison suivante est en conflit) :
   PR `main` → `develop` intitulée `Sprint N: rattacher develop à main`, fusionnée avec **Create a merge commit**
   (aucun fichier ne change).
5. Fermer la milestone et passer l'itération suivante en cours.
