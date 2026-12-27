# django-rust-bridge (Rust)

Sert la base PostgreSQL d'un projet Django par une API Rust en lecture seule. Django garde les migrations, l'administration et les écritures.

> **Il n'y a pas encore d'authentification : n'exposez pas cette API publiquement.**

La partie Python, qui exporte le manifeste, est dans [`python/django-rust-bridge`](../../python/django-rust-bridge/).

## Démarrage

```rust
// manifest.json doit se trouver à côté de catalog.toml.
let bridge = Bridge::connect(&database_url, Path::new("catalog.toml")).await?;
let app = bridge.serve(Router::new(), allowed_origins);
axum::serve(listener, app).await?;
```

`connect` refuse de démarrer si la base ne correspond pas au manifeste (migration oubliée, type différent, droit manquant) ou si une requête est invalide. Le message liste toutes les différences.

`serve` complète vos propres routes Axum avec :

| Ajout | Détail |
|---|---|
| `GET /v1/queries/{id}` | Exécute une requête `exposed`. Les autres répondent 404, comme si elles n'existaient pas |
| `GET /healthz` | Vérifie que la base répond |
| Erreurs | `{"error": {"code": "…", "message": "…"}}`. Les détails internes vont dans les journaux, pas au client |
| `ETag` | Un client qui a déjà la réponse reçoit un 304 vide |
| CORS | Seules les origines données peuvent lire l'API depuis un navigateur |

Dans vos routes, `State<Bridge>` donne accès au moteur de requêtes, et `ApiQuery`, `ApiPath` et `ApiError` donnent les mêmes erreurs.

## Compte PostgreSQL

Les transactions sont en lecture seule. Utilisez en plus un compte limité aux colonnes du manifeste : `Manifest::grants("role")` produit les `GRANT` nécessaires. Même une requête mal écrite ne pourra alors pas lire autre chose, par exemple les mots de passe.

## Limites de cette version

- Pas d'authentification, de groupes ni de permissions.
- Pas de ressources REST générées depuis les modèles : il faut écrire les requêtes.
- Clés, index et contraintes ne sont pas vérifiés.
- Pas de limitation de débit : placez l'API derrière un proxy.

## Compatibilité

Tant que le crate est en version 0.x, son API peut changer entre deux versions mineures ; le [journal](CHANGELOG.md) le signale. Les [formats](../../contracts/django-rust-bridge/README.md) sont versionnés à part. Les [tests](../README.md#tests) se lancent depuis le dépôt.

## Licence

Apache 2.0.
