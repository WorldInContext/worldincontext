# django-rust-auth

Les comptes d'un projet Django, sans appeler Django : se connecter avec un mot de passe ou avec un service configuré dans [django-allauth](https://docs.allauth.org/), créer un compte et changer son mot de passe.

Tout est lu et écrit dans la base PostgreSQL du projet. Django peut donc être arrêté. Il garde les migrations et l'administration, et la commande `export_manifest` de [`django-rust-bridge`](../../python/django-rust-bridge/) décrit ses tables.

## Démarrage

```rust
// manifest.json doit se trouver à côté de catalog.toml.
let options = AuthOptions { sign_up: true, ..AuthOptions::default() };
let auth = Auth::connect(&auth_database_url, Path::new("catalog.toml"), options).await?;
let app = bridge.serve(routes, public_routes, auth.access(), allowed_origins);
axum::serve(listener, app.into_make_service_with_connect_info::<SocketAddr>()).await?;
```

`bridge` vient de [`django-rust-bridge`](../django-rust-bridge/). `routes` demande un jeton, `public_routes` non. Sans `into_make_service_with_connect_info`, tous les clients partagent la même limite d'essais.

## Connexion

| Requête | Corps | Réponse |
|---|---|---|
| `GET /v1/auth/options` | | Si l'on peut créer un compte, et les services proposés |
| `POST /v1/auth/login` | `{"username": "…", "password": "…"}` | `access_token` (15 minutes) et `refresh_token` (30 jours) |
| `POST /v1/auth/refresh` | `{"refresh_token": "…"}` | Deux nouveaux jetons ; les anciens ne marchent plus |
| `POST /v1/auth/logout` | `{"refresh_token": "…"}` | 204 ; les deux jetons ne marchent plus |
| `POST /v1/auth/signup` | `{"username": "…", "password": "…"}` | Comme `login` |
| `POST /v1/auth/password` | `{"current_password": "…", "new_password": "…"}`, avec le jeton d'accès | Comme `login` ; toutes les autres sessions sont fermées |
| `POST /v1/auth/providers/{id}/authorize`, puis `login` | Voir [Services externes](#services-externes) | L'adresse à ouvrir, puis comme `login` |

Les autres requêtes portent `Authorization: Bearer <access_token>`.

- **Effet immédiat :** désactiver un compte, changer son mot de passe ou supprimer sa session dans l'administration Django coupe l'accès dès la requête suivante. Chaque requête vérifie en effet le jeton dans la base.
- **Vol de jeton :** un `refresh_token` ne sert qu'une fois. S'il est présenté de nouveau, même après plusieurs renouvellements, la session est fermée. Un client ne doit donc jamais lancer deux renouvellements en même temps. S'il perd la réponse à cause du réseau, l'utilisateur doit se reconnecter.
- **Stockage :** la base ne contient que l'empreinte des jetons.
- **Essais :** 5 échecs par compte et par adresse, et 50 par adresse, en 15 minutes. Au-delà, la réponse est 429 avec `Retry-After`. Les compteurs sont en mémoire, donc propres à chaque processus et remis à zéro au redémarrage.
- **Discrétion :** compte inconnu, désactivé ou mauvais mot de passe donnent la même réponse, dans le même temps. La raison est dans les journaux, sans secret. Si l'inscription est ouverte, elle dit en revanche qu'un identifiant est pris.
- **Double authentification :** un compte qui a un second facteur dans allauth est refusé avec `second_factor_required`, plutôt que d'ouvrir une session sans le demander.

## Mots de passe

| Format de Django | Pris en charge |
|---|---|
| `pbkdf2_sha256` (par défaut) | Oui |
| `argon2` | Oui |
| `pbkdf2_sha1`, `bcrypt`, `bcrypt_sha256`, `scrypt`, format personnalisé | Non : la connexion est refusée et une erreur apparaît dans les journaux. Réinitialisez le mot de passe |

Des [cas partagés](../../contracts/django-rust-bridge/v1/passwords.json) vérifient que Django et Rust donnent le même résultat. Une connexion ne met à jour ni `last_login`, ni un mot de passe dont le format a vieilli.

Pour écrire un mot de passe, la bibliothèque fait comme Django : PBKDF2 avec SHA-256, le nombre d'itérations donné par le manifeste et un sel aléatoire de 22 lettres et chiffres. Django le relit donc sans rien changer. Si le projet a choisi un autre format par défaut, créer un compte et changer un mot de passe restent réservés à Django.

Un modèle d'utilisateur personnalisé fonctionne si ses colonnes sont dans une seule table. Les backends d'authentification personnalisés ne sont pas exécutés.

## Où garder les jetons

- **Application native :** dans le stockage sécurisé du système (Keychain, Keystore, etc.).
- **Web :** en mémoire seulement, pas dans `localStorage`, qu'un script injecté pourrait lire. L'utilisateur se reconnecte donc après un rechargement. Comme l'API n'utilise pas de cookie, elle n'est pas exposée aux attaques CSRF.

## Création de compte

Fermée par défaut, elle s'ouvre avec `AuthOptions::sign_up`.

- **Identifiant :** mêmes caractères que Django, 150 au plus. « Ada » est refusé si « ada » existe.
- **Mot de passe :** 8 caractères au moins, pas seulement des chiffres, différent de l'identifiant, et absent de la liste des mots de passe courants de Django (`src/common-passwords.txt`). `AUTH_PASSWORD_VALIDATORS` est du code Python : il n'est pas appliqué.
- **Droits :** un nouveau compte n'est jamais administrateur. L'API n'a pas le droit d'écrire les colonnes comme `is_staff` ou `is_superuser` : c'est PostgreSQL qui met leur valeur par défaut.
- **Abus :** 5 comptes par adresse en 15 minutes.

Si le modèle d'utilisateur a un champ obligatoire sans valeur par défaut, seul Django peut créer un compte, et l'API refuse de démarrer avec `sign_up`.

## Services externes

Dans l'administration de Django, ajoutez une *Social application* :

| Champ | Google | Autre service OpenID Connect |
|---|---|---|
| Provider | Google | OpenID Connect |
| Provider ID | vide | un nom court, par exemple `entreprise` |
| Client id, Secret key | ceux donnés par le service | ceux donnés par le service |
| Settings | `{}` | `{"server_url": "https://…"}` |

L'API la propose aussitôt, sans redémarrer. Le secret ne sort jamais du serveur.

1. Le client crée trois valeurs aléatoires, `state`, `nonce` et un vérificateur, et les garde. Il envoie les deux premières, l'empreinte du vérificateur et son adresse de retour à `authorize`, puis ouvre l'adresse reçue.
2. Le service renvoie l'utilisateur vers cette adresse de retour, qu'il doit connaître, avec `code` et `state`.
3. Le client vérifie `state`, puis envoie `code`, `nonce` et le vérificateur à `login`. L'API échange le code avec le secret et lit l'identité auprès du service.

Le compte ouvert est, dans l'ordre :

1. celui déjà relié à cet utilisateur (*Social accounts*) ;
2. celui qui a la même adresse vérifiée (*Email addresses*), si l'application a `"email_authentication": true` dans *Settings*. Ne l'activez que pour un service qui vérifie vraiment les adresses ;
3. un nouveau compte sans mot de passe, si la création est ouverte. Si un autre compte a déjà cette adresse vérifiée, la réponse est `email_taken`.

Réglages d'allauth pris en compte : `server_url`, `token_auth_method`, `uid_field`, `email_authentication` et `hidden`, dans *Settings*. Ceux de `settings.py` (`SOCIALACCOUNT_PROVIDERS`…) ne sont pas lus.

## Compte PostgreSQL

Donnez à cette bibliothèque son propre compte, différent de celui des requêtes :

- `Accounts::grants("role")` : lire les comptes et les services, changer un mot de passe, écrire les sessions.
- `Accounts::sign_up_grants("role")` : créer des comptes. Ce SQL donne aussi leur valeur par défaut aux colonnes de la table des comptes.

`connect` vérifie ces droits au démarrage. Gardez l'accès à ce compte aussi secret que celui d'un administrateur : il peut changer tous les mots de passe et lire les secrets des services, qu'allauth enregistre en clair.

## Limites de cette version

- Pas d'e-mail : ni vérification d'adresse à l'inscription, ni mot de passe oublié. Un administrateur peut donner un nouveau mot de passe dans Django.
- Pas de double authentification : les comptes qui en ont une sont refusés.
- Seulement les services OpenID Connect. GitHub, par exemple, demande du code en plus.
- Un compte sans mot de passe ne peut pas en ajouter un, ni relier un second service.
- Pas de groupes ni de permissions : tous les comptes actifs ont le même accès.
- `django.contrib.sites` n'est pas pris en charge.

## Compatibilité

Tant que le crate est en version 0.x, son API peut changer entre deux versions mineures ; le [journal](CHANGELOG.md) le signale. Les [tests](../README.md#tests) se lancent depuis le dépôt.

## Licence

Apache 2.0.
