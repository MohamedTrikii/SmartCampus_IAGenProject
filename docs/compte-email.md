# Compte : adresse confirmée et mot de passe oublié (SA-84)

Les deux fonctions envoient un lien par email. Elles ont besoin de `SMTP_HOST` dans `.env` ; sans lui, l'inscription et
la connexion marchent comme avant, et la page *Mot de passe oublié* indique de contacter l'administration.

| | Confirmer son adresse | Mot de passe oublié |
|---|---|---|
| Quand | à l'inscription, ou *Renvoyer le lien* dans *Mon espace* | lien sur la page de connexion |
| Page du lien | `/confirmer-email` | `/mot-de-passe/nouveau` |
| Validité | 3 jours | 30 minutes, un seul usage |
| Effet | les emails de suivi peuvent partir | nouveau mot de passe, tous les appareils déconnectés |

Une adresse non confirmée ne bloque aucune démarche : seuls les emails de suivi attendent, et les messages restent
visibles dans *Mon espace*. Les comptes créés avant la migration 0014 sont à confirmer aussi.

## Règles de sécurité

- Le lien est un jeton signé avec `JWT_SECRET`. Il n'est ni enregistré en base, ni affiché dans *Mon espace*, ni écrit
  dans le journal. Il ne permet pas de se connecter.
- La réponse est la même que le compte existe ou non. Limite : 3 demandes en 15 minutes par adresse.
- `users.token_version` augmente quand le mot de passe change : les jetons de connexion déjà donnés sont refusés.
- Google et LinkedIn certifient l'adresse : elle est confirmée à la connexion. Si un compte avec mot de passe existait
  déjà sur une adresse **non confirmée**, ce mot de passe est retiré (emails activés seulement) : il a pu être posé par
  quelqu'un d'autre. La personne peut en choisir un nouveau avec *Mot de passe oublié*.

## Limites

- L'email part juste après la réponse de l'API. Si le serveur d'email est en panne, il faut redemander un lien.
- Le compteur de demandes est en mémoire, par processus (comme les autres limites).
- Pas encore essayé avec un vrai fournisseur SMTP.
