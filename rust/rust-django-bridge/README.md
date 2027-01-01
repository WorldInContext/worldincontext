# rust-django-bridge

Sert la base PostgreSQL d'un projet Django par une API Rust en lecture seule. Django garde les migrations, l'administration et les écritures.

La partie Python, qui exporte le manifeste, est dans [`python/django-rust-bridge`](../../python/django-rust-bridge/).

## Démarrage

```rust
// manifest.json doit se trouver à côté de catalog.toml.
let bridge = Bridge::connect(&database_url, Path::new("catalog.toml")).await?;
let app = bridge.serve(routes, public_routes, Access::Open, allowed_origins);
axum::serve(listener, app).await?;
```

`connect` refuse de démarrer si la base ne correspond pas au manifeste (migration oubliée, type différent, droit manquant) ou si une requête est invalide. Le message liste toutes les différences.

`Access::Open` ne demande pas de compte : gardez-le pour le développement local. `Access::Restricted` reçoit la fonction qui protège `routes` et les requêtes, mais pas `public_routes`. [`rust-django-auth`](../rust-django-auth/) en fournit une, avec les comptes de Django.

`serve` complète vos propres routes Axum avec :

| Ajout | Détail |
|---|---|
| `GET /v1/queries/{id}` | Exécute une requête `exposed`. Les autres répondent 404, comme si elles n'existaient pas |
| `GET /healthz` | Vérifie que la base répond |
| Erreurs | `{"error": {"code": "…", "message": "…"}}`. Les détails internes vont dans les journaux, pas au client |
| `ETag` | Un client qui a déjà la réponse reçoit un 304 vide |
| CORS | Seules les origines données peuvent lire l'API depuis un navigateur |

Dans vos routes, `State<Bridge>` donne accès au moteur de requêtes, et `ApiQuery`, `ApiPath` et `ApiError` donnent les mêmes erreurs.

## Garder les réponses longues à calculer

```rust
let kept = from_fn_with_state(Memory::new(&bridge, 64 * 1024 * 1024), remembered);
let routes = Router::new().route("/v1/map", get(map).layer(kept));
```

Une réponse gardée n'est jamais périmée : à chaque requête, PostgreSQL dit si une transaction qui a écrit s'est terminée depuis le calcul, quels que soient son auteur et la table. Il n'y a rien à vider après un import ou une correction. En contrepartie, toute écriture fait oublier toutes les réponses, même dans une autre base du même serveur.

À réserver aux routes dont la réponse ne dépend que de l'adresse et de la base, jamais de l'utilisateur. Une requête qui compare avec l'heure actuelle peut avoir jusqu'à 10 minutes de retard sur l'horloge.

## Compte PostgreSQL

Les requêtes tournent dans des transactions en lecture seule. Utilisez en plus un compte limité : `Manifest::grants("role")` donne le SQL qui l'autorise à lire les colonnes du manifeste, et rien d'autre. Même une requête mal écrite ne pourra pas lire les mots de passe. `connect` vérifie ces droits au démarrage.

## Limites de cette version

- Pas de ressources REST générées depuis les modèles : il faut écrire les requêtes.
- Clés, index et contraintes ne sont pas vérifiés.
- L'API ne limite pas le débit et ne chiffre pas : placez-la derrière un proxy HTTPS.

## Compatibilité

Tant que le crate est en version 0.x, son API peut changer entre deux versions mineures ; le [journal](CHANGELOG.md) le signale. Les [formats](../../contracts/django-rust-bridge/README.md) sont versionnés à part. Les [tests](../README.md#tests) se lancent depuis le dépôt.

## Licence

Apache 2.0.
