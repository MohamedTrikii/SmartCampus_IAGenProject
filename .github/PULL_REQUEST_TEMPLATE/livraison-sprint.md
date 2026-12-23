## Livraison du Sprint N : `develop` → `main`

Version : `v0.N.0-sprintN` · Milestone : Sprint N

## Contenu du sprint
<!-- Tâches SA-xx terminées, regroupées par domaine -->
- 

## Reporté au sprint suivant
- 

## Checklist de livraison
- [ ] Toutes les PR du sprint sont fusionnées dans `develop` ; CI verte sur `develop`
- [ ] `cd backend && pytest` et `cd frontend && npm run build` passent
- [ ] `alembic upgrade head` sur une base vide, puis `downgrade` / `upgrade` sans erreur
- [ ] Démo de la revue de sprint jouée sur `develop`
- [ ] Documentation à jour (`docs/api.md`, `docs/modele-donnees.md`, `docs/sprintN-review.md`)
- [ ] Approuvée par un autre membre

Après la fusion : tag `v0.N.0-sprintN` sur `main` et GitHub Release (voir CONTRIBUTING.md).
