# Règles métier définies par les responsables (SA-83)

Les règles d'orientation ne sont pas écrites dans le code : un responsable les enregistre dans la table
`business_rules` via l'API (`/api/v1/rules`, Swagger → *Authorize*). Le chatbot et la route
`POST /orientation/evaluate` les appliquent aussitôt.

> Le résultat est une **pré-orientation indicative**. La décision d'admission reste humaine (règle du projet).
> Les exemples ci-dessous (section Mathématiques, remise de 10 %) sont des **exemples** : seules les valeurs
> saisies par un responsable, d'après les documents officiels, font foi.

## 1. Trois sortes de règles

| `kind` | Rôle | Champs utilisés |
|---|---|---|
| `eligibility` | condition d'accès à une formation | `field`, `operator`, `value`, `message` |
| `discount` | remise sur les frais officiels | `field`, `operator`, `value`, `discount_percent`, `fee_type`?, `message` |
| `required_info` | information à obtenir avant de proposer une orientation | `field`, `question`? |

**Portée** (facultative, cumulable) : `program_code` (une formation), `program_level` (`prepa`, `licence`,
`ingenieur`…), `institution_code` (`IIT`, `ISB`). Sans portée, la règle vaut pour tout le catalogue.

**Champs du profil** : `bac_section`, `bac_average`, `math_grade`, `bac_year`, `current_level`, `interests`,
`city`, `payment_mode` (`full` = tout payer en une fois, `installments` = par tranches).

**Opérateurs** : `eq`, `neq`, `in`, `not_in` (liste), `gte`, `gt`, `lte`, `lt` (nombre). Les textes sont comparés
sans tenir compte de la casse ni des accents (« mathematiques » = « Mathématiques »).

**Priorité** : plus le nombre est petit, plus la question est posée tôt (100 par défaut).

## 2. Exemples

Seuls les bacheliers Mathématiques accèdent à la prépa :
```json
{"kind": "eligibility", "name": "Prépa : bac Mathématiques", "program_level": "prepa",
 "field": "bac_section", "operator": "in", "value": ["Mathématiques"],
 "message": "La prépa est réservée aux bacheliers de la section Mathématiques."}
```

Remise si le candidat paye la totalité en une fois :
```json
{"kind": "discount", "name": "Paiement en une fois", "field": "payment_mode", "operator": "eq",
 "value": "full", "discount_percent": 10, "fee_type": "scolarite_annuelle",
 "message": "Remise de 10 % si tu payes la totalité en une fois."}
```

Demander la section et la moyenne du bac avant toute orientation :
```json
{"kind": "required_info", "name": "Section du bac", "field": "bac_section", "priority": 10}
{"kind": "required_info", "name": "Moyenne du bac", "field": "bac_average", "priority": 20,
 "question": "Chnowa el moyenne mte3ek fil bac ?"}
```

## 3. Comment les règles sont appliquées

- **Information manquante** : une règle dont le champ est inconnu ne refuse rien. La formation passe
  `a_completer` et la question est ajoutée à `questions` (triées par priorité). Le chatbot reçoit la même
  consigne : poser une question à la fois au lieu de proposer une formation.
- **Éligibilité** : une condition fausse donne `non_eligible`, avec le `message` de la règle comme raison.
- **Aucune condition saisie** : `has_conditions` vaut `false`. L'interface et l'agent disent « conditions non
  renseignées » et ne présentent jamais la formation comme accessible.
- **Remises** : appliquées aux frais **officiels** (`is_official`) uniquement, avec le montant final arrondi au
  centime. Une remise dont la condition n'est pas remplie (ou pas encore connue) est seulement signalée dans
  `possible_discounts`. Les remises **ne se cumulent pas** : seule la plus forte s'applique.
  TODO : faire confirmer ce choix par la direction.
- **Droits** : `admin` et `direction` gèrent toutes les règles. Un responsable académique ne gère que les
  règles de son établissement, et ne peut pas créer de règle générale. Les règles de l'ISA et de 2I2S sont gérées par
  `admin` et `direction` : ces établissements n'ont pas de rôle académique.
- **Désactiver plutôt que supprimer** : `PUT /rules/{id}` avec `"is_active": false` garde la trace de la règle.

## 4. Règles proposées d'après les sites officiels (SA-87)

La synchronisation lit déjà les sections du bac acceptées sur les pages de formation. L'écran
`/gestion/regles` (ou `GET /rules/proposals`) les présente au responsable avec la phrase de la page :

- **Valider et publier** enregistre la règle active : l'orientation l'applique aussitôt ;
- **Écarter** enregistre la règle inactive : la décision est gardée et la proposition ne revient pas, sauf si la page change ;
- si la règle enregistrée et la page ne disent pas la même chose, l'écart est affiché ; rien n'est remplacé tout seul ;
- une règle active plus large (niveau, établissement) sur le même champ l'emporte : pas de proposition.

Rien n'est publié automatiquement, et une fiche sans `source_url` ne donne aucune proposition. Les conditions de
diplôme (« préparatoire MP/PC/PT ou licence en… ») ne sont pas traduites : aucun champ du profil ne les décrit. Ces
formations restent « conditions non renseignées ».

## 5. Suite prévue

L'agent d'orientation (SA-66) appellera `POST /orientation/evaluate` comme un outil, avec le profil construit
au fil de la conversation (`conversations.memory`). En attendant, les règles sont injectées dans le prompt du
chat (`rules_context`).
