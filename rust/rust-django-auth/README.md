# rust-django-auth

Les comptes d'un projet Django, sans appeler Django : se connecter avec un mot de passe ou avec un service configuré dans [django-allauth](https://docs.allauth.org/), créer un compte, changer son mot de passe et activer la double authentification.

Tout est lu et écrit dans la base PostgreSQL du projet. Django peut donc être arrêté. Seule exception, facultative : [les e-mails](#liens-par-e-mail), que Django envoie. Il garde les migrations et l'administration, et la commande `export_manifest` de [`rust-django-bridge`](../../python/django-rust-bridge/) décrit ses tables.

## Démarrage

```rust
// manifest.json doit se trouver à côté de catalog.toml.
let options = AuthOptions { sign_up: true, ..AuthOptions::default() };
let auth = Auth::connect(&auth_database_url, Path::new("catalog.toml"), options).await?;
let app = bridge.serve(routes, public_routes, auth.access(), allowed_origins);
axum::serve(listener, app.into_make_service_with_connect_info::<SocketAddr>()).await?;
```

`bridge` vient de [`rust-django-bridge`](../rust-django-bridge/). `routes` demande un jeton, `public_routes` non. Sans `into_make_service_with_connect_info`, tous les clients partagent la même limite d'essais.

## Connexion

| Requête | Corps | Réponse |
|---|---|---|
| `GET /v1/auth/options` | | Si l'on peut créer un compte ou recevoir un lien par e-mail, et les services proposés |
| `POST /v1/auth/login` | `{"username": "…", "password": "…"}` | `access_token` (15 minutes) et `refresh_token` (30 jours) |
| `POST /v1/auth/refresh` | `{"refresh_token": "…"}` | Deux nouveaux jetons ; les anciens ne marchent plus |
| `POST /v1/auth/logout` | `{"refresh_token": "…"}` | 204 ; les deux jetons ne marchent plus |
| `POST /v1/auth/signup` | `{"username": "…", "password": "…"}` | Comme `login` |
| `POST /v1/auth/password` | `{"current_password": "…", "new_password": "…"}`, avec le jeton d'accès | Comme `login` ; toutes les autres sessions sont fermées |
| `POST /v1/auth/providers/{id}/authorize`, puis `login` | Voir [Services externes](#services-externes) | L'adresse à ouvrir, puis comme `login` |
| `/v1/auth/email-links` et `/v1/auth/email` | Voir [Liens par e-mail](#liens-par-e-mail) | |
| `/v1/auth/second-factor` | Voir [Double authentification](#double-authentification) | |
| `GET /v1/auth/preferences` | | `{"appearance": …}`, nul si le compte n'a rien choisi |
| `POST /v1/auth/preferences` | `{"appearance": {…}}` | 204 ; remplace le choix précédent. L'API garde cet objet tel quel, sans en connaître le sens |

Les autres requêtes portent `Authorization: Bearer <access_token>`.

- **Effet immédiat :** désactiver un compte, changer son mot de passe ou supprimer sa session dans l'administration Django coupe l'accès dès la requête suivante. Chaque requête vérifie en effet le jeton dans la base.
- **Vol de jeton :** un `refresh_token` ne sert qu'une fois. S'il est présenté de nouveau, même après plusieurs renouvellements, la session est fermée. Un client ne doit donc jamais lancer deux renouvellements en même temps. S'il perd la réponse à cause du réseau, l'utilisateur doit se reconnecter.
- **Stockage :** la base ne contient que l'empreinte des jetons.
- **Essais :** 5 échecs par compte et par adresse, et 50 par adresse, en 15 minutes. Au-delà, la réponse est 429 avec `Retry-After`. Les compteurs sont en mémoire, donc propres à chaque processus et remis à zéro au redémarrage.
- **Sessions :** un compte en garde 20. Au-delà, celles qui n'ont pas été renouvelées depuis le plus longtemps sont fermées. Une page web en ouvre une à chaque chargement.
- **Lectures :** 4 requêtes à la fois par compte sur les routes protégées, pour qu'un compte ne prenne pas toutes les connexions à la base. Les autres attendent leur tour, et reçoivent 429 `too_many_requests` après 10 secondes. Une requête abandonnée par le client garde son tour jusqu'à la fin, car PostgreSQL continue de la calculer. Ce compte est propre à chaque processus.
- **Discrétion :** compte inconnu, désactivé ou mauvais mot de passe donnent la même réponse, dans le même temps. La raison est dans les journaux, sans secret. Si l'inscription est ouverte, elle dit en revanche qu'un identifiant est pris.
- **Double authentification :** si le compte l'a activée, la réponse est 202 avec `second_factor_token` à la place des jetons.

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

## Liens par e-mail

Un lien permet de se connecter, de remplacer un mot de passe oublié ou de confirmer une adresse. Il faut django-allauth, qui garde les adresses vérifiées, et [l'envoi d'e-mails côté Django](../../python/django-rust-bridge/README.md#e-mails) :

```rust
let emails = EmailOptions { url: "http://emails:8000/emails/".parse()?, secret };
let options = AuthOptions { emails: Some(emails), ..AuthOptions::default() };
```

| Requête | Corps | Réponse |
|---|---|---|
| `POST /v1/auth/email-links` | `{"kind": "sign_in", "email": "…"}`, ou `"reset_password"` | 202, que l'adresse soit connue ou non |
| `POST /v1/auth/email-links/login` | `{"token": "…"}` | Comme `login` |
| `POST /v1/auth/email-links/password` | `{"token": "…", "new_password": "…"}` | Comme `login` ; toutes les autres sessions sont fermées |
| `POST /v1/auth/email` | `{"email": "…", "current_password": "…"}`, avec le jeton d'accès | 202 ; envoie un lien pour ajouter cette adresse au compte |
| `POST /v1/auth/email/verify` | `{"token": "…"}`, avec le jeton d'accès | 204 ; l'adresse est ajoutée |

- **Django n'apprend rien au client :** Rust lui donne la sorte de lien et l'adresse, et il répond seulement par un code. Rust ne voit le lien qu'au moment où l'utilisateur s'en sert, et n'a pas le droit d'en créer.
- **Usage unique :** un lien marche une fois, pendant 15 minutes. La base ne contient que son empreinte.
- **Attendez un clic :** certaines messageries ouvrent les liens pour les contrôler. L'application doit montrer un bouton avant d'envoyer le jeton.
- **Création de compte :** si elle est ouverte, un lien de connexion crée un compte sans mot de passe pour une adresse inconnue.
- **Ajout d'une adresse :** il faut le mot de passe actuel, car une adresse ouvre le compte. Le lien ne marche qu'avec le compte qui l'a demandé, pour que personne n'ajoute l'adresse d'un autre au sien.
- **Essais :** 5 demandes par adresse e-mail et par client, et 50 par client, en 15 minutes. Django envoie en plus 3 messages au maximum par adresse e-mail en 15 minutes.
- **Réseau :** sans HTTPS, n'appelez Django que sur un réseau privé, car le secret passe dans chaque requête.

## Double authentification

Chaque compte choisit de l'activer ou non. Un code est alors demandé après le mot de passe, le lien ou le service externe. Il vient d'une application comme Google Authenticator (TOTP, RFC 6238), ou de la liste de 10 codes de secours. Il faut `allauth.mfa` dans `INSTALLED_APPS`.

| Requête | Corps | Réponse |
|---|---|---|
| `POST /v1/auth/second-factor/login` | `{"second_factor_token": "…", "code": "…"}` | Comme `login` |
| `GET /v1/auth/second-factor` | | Si elle est activée, et combien de codes de secours restent |
| `POST /v1/auth/second-factor/setup` | | Un secret nouveau et l'adresse `otpauth://` à montrer en QR code. Rien n'est encore enregistré |
| `POST /v1/auth/second-factor/activate` | `{"secret": "…", "code": "…", "current_password": "…"}` | Les codes de secours, montrés une seule fois. Les autres sessions sont fermées |
| `POST /v1/auth/second-factor/recovery-codes` | `{"code": "…"}` | De nouveaux codes de secours ; les anciens ne marchent plus |
| `POST /v1/auth/second-factor/deactivate` | `{"code": "…"}` | 204 |

Toutes sauf la première demandent le jeton d'accès.

- **Usage unique :** un code ne sert qu'une fois. Un décalage d'horloge de 30 secondes est accepté.
- **Essais :** 5 codes faux par compte en 15 minutes, d'où qu'ils viennent. Le compte est ensuite bloqué jusqu'à la fin de ce délai, et ce compteur est dans la base. Seul quelqu'un qui connaît déjà le mot de passe, ou a ouvert une session, peut provoquer ce blocage.
- **Mot de passe oublié :** le lien reçu par e-mail le remplace, mais le code reste demandé.
- **Compte sans mot de passe :** pour activer, il doit s'être connecté depuis moins de 10 minutes, sinon la réponse est `sign_in_again`.
- **Compatible avec allauth :** les secrets sont enregistrés comme il le fait, donc en clair. Si le projet les chiffre avec son propre `MFA_ADAPTER`, l'API ne peut pas vérifier les codes et refuse ces comptes.
- **Hors de l'API :** l'administration de Django ne demande pas de code par elle-même. Le [back-office](../../python/backoffice/README.md#lentrée-de-ladministration) montre comment l'ajouter avec allauth.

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

- `Accounts::grants("role")` : lire les comptes et les services, changer un mot de passe, écrire les sessions, les préférences et les seconds facteurs.
- `Accounts::sign_up_grants("role")` : créer des comptes. Ce SQL donne aussi leur valeur par défaut aux colonnes de la table des comptes.
- `Accounts::email_grants("role")` : utiliser les liens reçus par e-mail et ajouter une adresse vérifiée.

`connect` vérifie ces droits au démarrage. Gardez l'accès à ce compte aussi secret que celui d'un administrateur : il peut changer tous les mots de passe et lire les secrets des services, qu'allauth enregistre en clair.

## Limites de cette version

- Un compte créé avec un identifiant n'a pas d'adresse tant que l'utilisateur n'en ajoute pas une. Sans elle, seul un administrateur peut remplacer un mot de passe oublié.
- Ajouter une adresse ne change pas le champ `email` du compte dans Django, seulement ses *Email addresses*.
- Pas de clés de sécurité : un compte qui n'a que ce second facteur dans allauth est refusé avec `second_factor_unsupported`. Les codes de secours importés d'une autre bibliothèque (`migrated_codes`) ne sont pas lus.
- Un utilisateur qui perd son application et ses codes de secours doit s'adresser à un administrateur, qui supprime ses *Authenticators* dans l'administration.
- Seulement les services OpenID Connect. GitHub, par exemple, demande du code en plus.
- Un compte sans mot de passe peut en choisir un avec un lien « mot de passe oublié », mais ne peut pas relier un second service.
- Pas de groupes ni de permissions : tous les comptes actifs ont le même accès.
- `django.contrib.sites` n'est pas pris en charge.

## Compatibilité

Tant que le crate est en version 0.x, son API peut changer entre deux versions mineures ; le [journal](CHANGELOG.md) le signale. Les [tests](../README.md#tests) se lancent depuis le dépôt.

## Licence

Apache 2.0.
