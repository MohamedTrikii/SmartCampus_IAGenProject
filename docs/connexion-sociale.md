# Connexion avec Google, Microsoft, Facebook et LinkedIn (SA-82)

En plus de l'email et du mot de passe, un candidat peut se connecter avec un compte existant. Rien n'est
obligatoire : un bouton « Continuer avec … » n'apparaît que si le fournisseur est configuré dans `.env`.

## 1. Fonctionnement

```mermaid
sequenceDiagram
    participant N as Navigateur
    participant B as Backend /api/v1
    participant P as Fournisseur (Google…)
    N->>B: GET /auth/oauth/google/start?session_id=…
    B-->>N: 302 vers Google (+ cookie httpOnly avec un nonce)
    N->>P: le candidat accepte
    P-->>N: 302 vers /auth/oauth/google/callback?code=…&state=…
    N->>B: callback (code, state, cookie)
    B->>P: échange du code (avec le secret) puis lecture de l'identité
    B-->>N: 302 vers le frontend /connexion/oauth#token=<JWT>
```

- Le **secret** du fournisseur reste dans le backend. Le frontend n'appelle que le backend (règle n°1).
- Le `state` est signé et vaut 10 minutes. Il est lié au navigateur par un cookie : un lien de callback forgé
  ou ouvert dans un autre navigateur est refusé.
- Première connexion : un compte **candidat** est créé, sans mot de passe. La session visiteur du navigateur
  est rattachée, donc l'historique du chat suit le compte (comme à l'inscription).
- Si un compte existe déjà avec le même email, il est rattaché **seulement si le fournisseur certifie que
  l'email est vérifié** (Google, LinkedIn). Avec Microsoft ou Facebook, on refuse (`EMAIL_ALREADY_USED`) :
  sinon quelqu'un pourrait prendre le compte d'un autre. La personne se connecte alors avec son mot de passe.
- Les connexions suivantes retrouvent le compte par l'identifiant du fournisseur (table `user_identities`),
  même si l'email a changé chez lui.

## 2. Créer les applications chez les fournisseurs

Pour chaque fournisseur, déclarer l'**URL de retour** (en local) :
`http://localhost:8000/api/v1/auth/oauth/<fournisseur>/callback`, puis copier l'identifiant et le secret
dans `.env` (`OAUTH_<FOURNISSEUR>_CLIENT_ID` et `OAUTH_<FOURNISSEUR>_CLIENT_SECRET`). Redémarrer le backend.

| Fournisseur | Où | Remarques |
|---|---|---|
| Google | console.cloud.google.com → *API et services* → *Identifiants* → *ID client OAuth* (application Web) | écran de consentement en mode « test » : ajouter les comptes des testeurs |
| Microsoft | portal.azure.com → *Inscriptions d'applications* | type de compte « tous les comptes Microsoft » (`OAUTH_MICROSOFT_TENANT=common`), créer un *secret client* |
| Facebook | developers.facebook.com → *Créer une app* → *Facebook Login* | permission `email` ; TODO : vérifier la version de l'API Graph utilisée (`v19.0` dans `app/core/oauth.py`) |
| LinkedIn | linkedin.com/developers → *Create app* → produit *Sign In with LinkedIn using OpenID Connect* | |

En production, remplacer `PUBLIC_API_URL` et `FRONTEND_URL` par les adresses publiques (https) et déclarer
la nouvelle URL de retour chez chaque fournisseur.

## 3. Messages d'erreur

Le backend redirige vers `/connexion/oauth#error=<CODE>` :

| Code | Cas |
|---|---|
| `OAUTH_DENIED` | le candidat a annulé chez le fournisseur |
| `OAUTH_STATE_INVALID` | lien expiré, forgé ou ouvert dans un autre navigateur |
| `OAUTH_FAILED` | le fournisseur n'a pas répondu correctement |
| `EMAIL_REQUIRED` | le fournisseur n'a pas donné d'email (Facebook sans la permission `email`) |
| `EMAIL_ALREADY_USED` | un compte existe avec cet email et le fournisseur ne le certifie pas |
| `ACCOUNT_DISABLED` | compte désactivé |
