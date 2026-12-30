# Rust

| Crate | Rôle |
|---|---|
| [`rust-query-engine`](rust-query-engine/) | Exécute un catalogue de requêtes nommées, typées et bornées. Ne connaît pas Django |
| [`django-rust-bridge`](django-rust-bridge/) | Vérifie la base d'un projet Django et sert des requêtes en HTTP |
| [`django-rust-auth`](django-rust-auth/) | Connecte et crée les comptes d'un projet Django, sans l'appeler |
| [`worldincontext-api`](worldincontext-api/) | L'API du produit : la carte et les fiches |

Les trois premières sont réutilisables et ne dépendent jamais du produit.

## Tests

Il faut Rust 1.94, PostgreSQL avec PostGIS, `psql`, et l'environnement Python de [`python/backoffice`](../python/backoffice/).

```sh
(cd python && docker compose up -d --wait postgres)
cd rust
./dev/prepare-databases.sh    # crée wic_empty et wic_demo, avec les migrations de Django
export DATABASE_URL=postgres://postgres:postgres@localhost/postgres
cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test
```

`prepare-databases.sh` supprime d'abord les bases `wic_empty` et `wic_demo`. Les tests travaillent sur des copies, nommées `wic_test_…` et `bridge_…`, et créent des rôles `wic_test_…`. Utilisez un serveur de développement.

Chaque réponse reçue par les tests de `worldincontext-api` est aussi comparée au contrat OpenAPI : une route, un statut ou un champ qui n'y est pas fait échouer le test.
