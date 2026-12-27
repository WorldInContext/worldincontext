# django-rust-bridge (Rust)

Sert la base PostgreSQL d'un projet Django par une API Rust en lecture seule. Django garde les migrations, l'administration et les écritures.

La partie Python, qui exporte le manifeste, est dans [`python/django-rust-bridge`](../../python/django-rust-bridge/).

## Démarrage

```rust
// manifest.json doit se trouver à côté de catalog.toml.
let bridge = Bridge::connect(&database_url, Path::new("catalog.toml")).await?;
let auth = Auth::connect(&auth_database_url, Path::new("catalog.toml"), AuthOptions::default()).await?;
let app = bridge.serve(routes, public_routes, Access::Authenticated(auth), allowed_origins);
axum::serve(listener, app.into_make_service_with_connect_info::<SocketAddr>()).await?;
```

`connect` refuse de démarrer si la base ne correspond pas au manifeste (migration oubliée, type différent, droit manquant) ou si une requête est invalide. Le message liste toutes les différences.

`routes` demande un jeton, `public_routes` non. `Access::Open` supprime la connexion, pour le développement local seulement. Sans `into_make_service_with_connect_info`, tous les clients partagent la même limite d'essais.

`serve` complète vos propres routes Axum avec :

| Ajout | Détail |
|---|---|
| `GET /v1/queries/{id}` | Exécute une requête `exposed`. Les autres répondent 404, comme si elles n'existaient pas |
| `POST /v1/auth/login`, `refresh`, `logout` | Voir [Connexion](#connexion) |
| `GET /healthz` | Vérifie que la base répond |
| Erreurs | `{"error": {"code": "…", "message": "…"}}`. Les détails internes vont dans les journaux, pas au client |
| `ETag` | Un client qui a déjà la réponse reçoit un 304 vide |
| CORS | Seules les origines données peuvent lire l'API depuis un navigateur |

Dans vos routes, `State<Bridge>` donne accès au moteur de requêtes, et `ApiQuery`, `ApiPath` et `ApiError` donnent les mêmes erreurs.

## Connexion

L'API vérifie elle-même le mot de passe et l'état du compte dans les tables de Django, sans appeler Django.

| Requête | Corps | Réponse |
|---|---|---|
| `POST /v1/auth/login` | `{"username": "…", "password": "…"}` | `access_token` (15 minutes) et `refresh_token` (30 jours) |
| `POST /v1/auth/refresh` | `{"refresh_token": "…"}` | Deux nouveaux jetons ; les anciens ne marchent plus |
| `POST /v1/auth/logout` | `{"refresh_token": "…"}` | 204 ; les deux jetons ne marchent plus |

Les autres requêtes portent `Authorization: Bearer <access_token>`.

- **Effet immédiat :** désactiver un compte, changer son mot de passe ou supprimer sa session dans l'administration Django coupe l'accès dès la requête suivante. Chaque requête vérifie en effet le jeton dans la base.
- **Vol de jeton :** un `refresh_token` ne sert qu'une fois. S'il est présenté de nouveau, même après plusieurs renouvellements, la session est fermée. Un client ne doit donc jamais lancer deux renouvellements en même temps. S'il perd la réponse à cause du réseau, l'utilisateur doit se reconnecter.
- **Stockage :** la base ne contient que l'empreinte des jetons.
- **Essais :** 5 échecs par compte et par adresse, et 50 par adresse, en 15 minutes. Au-delà, la réponse est 429 avec `Retry-After`. Les compteurs sont en mémoire, donc propres à chaque processus et remis à zéro au redémarrage.
- **Discrétion :** compte inconnu, désactivé ou mauvais mot de passe donnent la même réponse, dans le même temps. La raison est dans les journaux, sans secret.

### Mots de passe pris en charge

| Format de Django | Pris en charge |
|---|---|
| `pbkdf2_sha256` (par défaut) | Oui |
| `argon2` | Oui |
| `pbkdf2_sha1`, `bcrypt`, `bcrypt_sha256`, `scrypt`, format personnalisé | Non : la connexion est refusée et une erreur apparaît dans les journaux. Réinitialisez le mot de passe |

Des [cas partagés](../../contracts/django-rust-bridge/v1/passwords.json) vérifient que Django et Rust donnent le même résultat. L'API n'écrit jamais dans la table des comptes : elle ne met à jour ni `last_login`, ni un mot de passe dont le format a vieilli. Django le fait à la prochaine connexion au back-office.

Un modèle d'utilisateur personnalisé fonctionne si ses colonnes sont dans une seule table. Les backends d'authentification personnalisés ne sont pas exécutés.

### Où garder les jetons

- **Application native :** dans le stockage sécurisé du système (Keychain, Keystore, etc.).
- **Web :** en mémoire seulement, pas dans `localStorage`, qu'un script injecté pourrait lire. L'utilisateur se reconnecte donc après un rechargement. Comme l'API n'utilise pas de cookie, elle n'est pas exposée aux attaques CSRF.

## Comptes PostgreSQL

Les requêtes tournent dans des transactions en lecture seule. Utilisez en plus deux comptes limités :

- `Manifest::grants("role")` : lire les colonnes du manifeste. Même une requête mal écrite ne pourra pas lire les mots de passe.
- `Manifest::auth_grants("role")` : lire les colonnes utiles des comptes, et écrire les sessions.

`connect` vérifie ces droits au démarrage.

## Limites de cette version

- Pas de groupes ni de permissions : tous les comptes actifs ont le même accès.
- Pas de double authentification.
- Pas de ressources REST générées depuis les modèles : il faut écrire les requêtes.
- Clés, index et contraintes ne sont pas vérifiés.
- Seules les connexions sont limitées en débit, et l'API ne chiffre pas : placez l'API derrière un proxy HTTPS.

## Compatibilité

Tant que le crate est en version 0.x, son API peut changer entre deux versions mineures ; le [journal](CHANGELOG.md) le signale. Les [formats](../../contracts/django-rust-bridge/README.md) sont versionnés à part. Les [tests](../README.md#tests) se lancent depuis le dépôt.

## Licence

Apache 2.0.
