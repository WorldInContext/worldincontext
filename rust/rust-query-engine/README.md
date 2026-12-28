# rust-query-engine

Exécute un catalogue de requêtes SQL nommées sur PostgreSQL, en lecture seule.

Vous écrivez le SQL dans des fichiers. Un catalogue dit ce que chaque requête reçoit, ce qu'elle renvoie et ce qu'elle peut coûter. Le moteur garantit que :

- les valeurs sont vérifiées puis liées, jamais insérées dans le SQL ;
- seules les colonnes déclarées sortent, dans un ordre déclaré ;
- un résultat trop grand ou trop lent est une erreur, jamais une réponse coupée en silence ;
- toutes les requêtes d'un même `Snapshot` voient le même état de la base, et aucune ne peut écrire.

Il ne dépend pas de Django et ne construit pas de SQL à votre place.

## Démarrage

Le crate n'est pas encore sur crates.io :

```toml
rust-query-engine = { git = "https://github.com/worldincontext/worldincontext" }
```

```rust
let engine = Engine::new(Catalog::load("catalog.toml")?, pool);
engine.check().await?; // au démarrage : PostgreSQL analyse chaque requête

let mut snapshot = engine.snapshot().await?;
let parts: Vec<Part> = snapshot.fetch("parts_in_stock", &[("at_least", "1")]).await?;
```

Les paramètres sont donnés en texte et convertis selon le type déclaré. Chaque ligne est lue dans un type `serde`, par exemple `serde_json::Value`.

`fetch_among` ne garde que les lignes dont une colonne déclarée est dans une liste, par exemple les stocks de quelques pièces. C'est PostgreSQL qui filtre, sans rien changer au SQL ni au catalogue.

Le format du catalogue est [décrit ici](../../contracts/django-rust-bridge/README.md). L'exemple [`examples/stock`](examples/stock/) fonctionne sur n'importe quel PostgreSQL, même vide :

```sh
DATABASE_URL=postgres://… cargo run --example stock
```

## Erreurs

| Erreur | Cause |
|---|---|
| `CatalogError` | Fichier absent, champ inconnu, nom invalide, version non prise en charge |
| `Error::BrokenQuery` | `check()` a trouvé une erreur de SQL, une colonne absente ou un nombre de paramètres différent |
| `Error::InvalidParameter` | Paramètre absent, inconnu, donné deux fois ou mal écrit. Le message peut être montré à l'appelant |
| `Error::TooManyRows`, `Error::Timeout` | Une limite du catalogue est dépassée |
| `Error::UnexpectedRow` | Le type Rust demandé ne correspond pas aux colonnes déclarées |
| `Error::UnknownQuery`, `Error::Database` | Requête inconnue, erreur de PostgreSQL |

## Limites de cette version

- PostgreSQL uniquement.
- Pas de pagination : `max_rows` borne chaque résultat.
- Pas de filtre choisi par l'appelant, sauf celui de `fetch_among`, ni de tri, et pas de composition de requêtes.
- Les noms de paramètres et de colonnes s'écrivent en minuscules, chiffres et `_`.

## Compatibilité

Tant que le crate est en version 0.x, son API peut changer entre deux versions mineures ; le [journal](CHANGELOG.md) le signale. Le format du catalogue est versionné à part. Les [tests](../README.md#tests) se lancent depuis le dépôt.

## Licence

Apache 2.0.
