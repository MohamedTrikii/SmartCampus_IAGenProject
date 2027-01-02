# Frontend : squelette commun du Sprint 3 (SA-100)

Base commune des écrans. Tous les écrans du Sprint 3 sont en place ; `e2e/ecrans.e2e.ts` ouvre chacun d'eux avec
chaque rôle, en grand et en largeur mobile, et échoue si une requête est refusée, si une erreur s'affiche ou si la
page déborde (voir `tests-parcours.md`). Un nouvel écran ajouté dans `navigation.ts` est testé automatiquement.

## Où sont les choses

| Fichier | Rôle |
|---|---|
| `src/lib/roles.ts` | rôles (mêmes valeurs que `UserRole` du backend), libellés, groupes de rôles |
| `src/lib/navigation.ts` | liste des pages : chemin, libellé, qui la voit, ticket, responsable, prête ou non ; menu selon le rôle ; `safeNext` |
| `src/components/Header.tsx` | menu du haut, filtré selon le rôle de la personne connectée |
| `src/components/RoleGuard.tsx` | garde de page : visiteur → connexion puis retour à la page, mauvais rôle → « Accès réservé » |
| `src/components/PageEnConstruction.tsx` | page d'attente : titre, ticket, responsable |
| `src/lib/api.ts` | **seul** accès au backend : `api.get/post/put/patch/delete` pour les nouveaux écrans |
| `src/lib/useNextPath.ts` | page où revenir après connexion ou inscription (`?next=`) |

## Écrans et accès

| Page | Ticket | Responsable | Qui la voit |
|---|---|---|---|
| `/` chat | SA-83 | Mohamed | tout le monde |
| `/formations` | SA-86 | Yassine | tout le monde |
| `/orientation` | SA-87 | Mohamed | tout le monde (`POST /orientation/evaluate` est public) |
| `/preinscription` | SA-89 | Yassine | candidat |
| `/rendez-vous` | SA-90 | Yassine | candidat |
| `/qcm` | SA-79 | Mohamed | candidat |
| `/mon-espace` | SA-84 | Mohamed | toute personne connectée |
| `/gestion` | SA-100 | Mohamed | tout le personnel (liste des écrans permis par le rôle) |
| `/gestion/documents` | SA-93, SA-94 | Skandar | admin (routes `/rag/documents`) |
| `/gestion/catalogue` | SA-96 | Ibrahim | admin, responsables académiques IIT / ISB, direction |
| `/gestion/regles` | SA-87 | Mohamed | admin, responsables académiques IIT / ISB, direction (routes `/rules`) |
| `/gestion/dossiers` | SA-97 | Ibrahim | admin, responsables académiques, responsable entretien, direction |
| `/gestion/avis` | SA-58 | Mohamed | admin (route `/admin/chat-feedback`) |

Les groupes de rôles de `roles.ts` suivent les contrôles des routes du backend. La garde du frontend sert
seulement le confort d'affichage : **la règle qui fait foi reste celle du backend**, qui refuse toute requête
sans le bon rôle (401 / 403).

## Remplacer une page d'attente par l'écran réel

1. Écrire l'écran dans `src/app/<chemin>/page.tsx`, entouré de la garde :

   ```tsx
   "use client";
   import RoleGuard from "@/components/RoleGuard";
   import { api } from "@/lib/api";
   import { pageFor } from "@/lib/navigation";

   export default function PreinscriptionPage() {
     return (
       <RoleGuard audience={pageFor("/preinscription")!.audience} path="/preinscription">
         {/* l'écran ; appels : await api.get<Application[]>("/applications") */}
       </RoleGuard>
     );
   }
   ```

2. Passer `ready: true` sur l'entrée de la page dans `src/lib/navigation.ts`.
3. Ajouter des tests vitest pour la logique (formatage, validation) dans `src/lib/*.test.ts`.
4. Vérifier : `npm test`, `npx tsc --noEmit`, `npm run build`.

## Règles

- Jamais de `fetch` direct dans une page : tout passe par `src/lib/api.ts` (règle n°1 de l'architecture).
- Une donnée officielle absente (frais, moyenne, date) s'affiche « non communiquée », jamais une valeur inventée.
- Les écrans du personnel affichent les décisions ; l'acceptation, le refus et l'inscription restent des
  actions humaines (le backend passe par `change_status`).
- Une page qui demande un compte envoie vers `loginHref(chemin)` : après la connexion ou l'inscription,
  la personne revient à cette page. `safeNext` refuse toute adresse externe (`https://…`, `//…`).
