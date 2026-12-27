# worldincontext-api

L'API que consomme le client Flutter : une carte à une date, et ce qu'on peut y ouvrir. Elle lit la base du [back-office Django](../../python/backoffice/) et n'y écrit jamais.

> **Il n'y a pas encore d'authentification : n'exposez pas cette API publiquement.** Par défaut, elle n'écoute que sur votre machine.

## Lancer

Pour lancer tout le produit sans rien installer d'autre que Docker, voir [`docker`](../../docker/README.md). Sinon :

Préparez la base avec `migrate` puis `demo`, comme dans [`python/backoffice`](../../python/backoffice/). Puis, depuis la racine du dépôt :

```sh
export DATABASE_URL=postgres://postgres:postgres@localhost/worldincontext
cargo run --manifest-path rust/Cargo.toml -p worldincontext-api
curl "http://127.0.0.1:8080/v1/map?at=1980-06-01&perspective=demo&domain=population&language=fr"
```

| Variable | Rôle | Défaut |
|---|---|---|
| `DATABASE_URL` | Base à lire | obligatoire |
| `LISTEN` | Adresse d'écoute | `127.0.0.1:8080` |
| `ALLOWED_ORIGINS` | Origines des clients web, séparées par des virgules | aucune |
| `CATALOG` | Chemin du catalogue | `contracts/worldincontext/v1/catalog.toml` |
| `RUST_LOG` | Filtre des journaux | `info` |

Hors développement, donnez à l'API un compte PostgreSQL limité. Cette commande affiche les droits à accorder à un rôle existant :

```sh
cargo run --manifest-path rust/Cargo.toml -p worldincontext-api -- grants mon_role
```

## Routes

| Route | Contenu |
|---|---|
| `GET /v1/map?at&perspective&domain&language` | Les territoires de ce jour, en GeoJSON, avec leurs capacités |
| `GET /v1/territories/{id}?at&domain&language` | La fiche : noms, chiffres et sources |
| `GET /v1/queries/perspectives` | Les perspectives proposées pour la carte |
| `GET /v1/openapi.json` | Le [contrat complet](../../contracts/worldincontext/v1/openapi.json) |
| `GET /healthz` | L'état du service |

Pour le client :

- Un territoire est cliquable si `coverage.capabilities` contient `open_profile`. Le statut sert seulement à l'affichage.
- L'API vérifie de nouveau à l'ouverture. Une fiche refusée répond 404 `profile_unavailable`, sans dire si des données existent. Cela peut arriver entre l'affichage et le clic.
- La perspective est obligatoire et doit être indiquée à l'utilisateur.
- Une fiche peut avoir plusieurs chiffres pour le même indicateur, un par source. Ils ne mesurent pas toujours la même chose : ne les additionnez pas.
- `value` est une chaîne, pour rester exacte. Si elle est nulle, `status` dit pourquoi : n'affichez jamais zéro à la place.

## Limites de cette version

- Pas de tuiles vectorielles ni de simplification : la carte renvoie les contours complets.
- La carte n'indique pas la source de chaque contour, seulement la perspective.
- L'API montre toujours les meilleures connaissances actuelles : pas encore de paramètre `known_at`.
- Le lien entre un domaine et ses indicateurs est écrit dans le code, en attendant les configurations publiées par Django. Seul `population` existe.
- Seules les données publiques sont servies.

## Licence

Apache 2.0.
