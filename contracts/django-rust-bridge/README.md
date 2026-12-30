# Formats du pont Django/Rust

Deux fichiers décrivent ce qu'une API Rust peut lire dans la base d'un projet Django. Ils vivent côte à côte et sont versionnés dans Git.

| Fichier | Écrit par | Lu par |
|---|---|---|
| `catalog.toml` | vous | [`rust-query-engine`](../../rust/rust-query-engine/) et `export_manifest` |
| `manifest.json` | la commande `export_manifest` de [`django-rust-bridge`](../../python/django-rust-bridge/) | [`django-rust-bridge`](../../rust/django-rust-bridge/) et [`django-rust-auth`](../../rust/django-rust-auth/) (Rust) |

Chaque format a son numéro de version. Un lecteur refuse une version ou un champ qu'il ne connaît pas.

## `catalog.toml`, version 1

```toml
catalog_version = 1

[[query]]
id = "parts_in_stock"        # minuscules, chiffres et _
version = 1                  # à augmenter quand le sens ou les colonnes changent
sql = "parts_in_stock.sql"   # chemin relatif au catalogue
exposed = true               # accessible à tous par son id ; false par défaut
parameters = [{ name = "at_least", type = "integer" }]   # dans l'ordre de $1, $2…
order_by = ["quantity desc", "code"]
max_rows = 1000              # au-delà, c'est une erreur, jamais une coupure silencieuse
timeout_ms = 1000
output = { code = "text", quantity = "integer", supplier = "text" }

[query.reads]                # tables et colonnes nécessaires
stock_part = ["code", "quantity", "supplier_id"]
stock_supplier = ["id", "name"]
```

- **Paramètres :** `text`, `integer`, `date` (`1980-06-01`), `timestamp` (RFC 3339) ou `uuid`. Avec `required = false`, un paramètre absent vaut `NULL`.
- **Colonnes de sortie :** `text`, `text[]`, `integer`, `boolean`, `decimal`, `date`, `timestamp`, `uuid`, `json` ou `geojson` (géométrie PostGIS, arrondie à 5 décimales). Une colonne du SQL qui n'est pas déclarée n'est jamais renvoyée. Un `decimal` devient une chaîne, pour ne pas être arrondi.
- **SQL :** une seule instruction `SELECT`, écrite pour PostgreSQL, sans point-virgule final.
- **`exposed` :** une requête non exposée ne sert qu'au code Rust de l'application, qui applique ses propres règles autour.

## `manifest.json`, version 3

```json
{
  "manifest_version": 3,
  "database": "postgresql",
  "tables": {
    "stock_supplier": {
      "model": "stock.Supplier",
      "columns": {
        "id": {"type": "bigint", "null": false},
        "name": {"type": "varchar(100)", "null": false}
      }
    }
  },
  "auth": {
    "user_table": "auth_user",
    "user_columns": {"id": "id", "username": "username", "password": "password", "is_active": "is_active"},
    "session_table": "django_rust_bridge_session",
    "social": {"app_table": "socialaccount_socialapp", "account_table": "socialaccount_socialaccount", "email_table": "account_emailaddress"},
    "authenticator_table": "mfa_authenticator",
    "password_iterations": 1500000,
    "sign_up": {"email": "email", "defaults": {"is_staff": false, "date_joined": {"now": true}}},
    "tables": {}
  }
}
```

`tables` contient seulement les colonnes citées dans `reads`. `auth` décrit à part ce qui sert à la connexion, dans le même format (`auth.tables` est abrégé ici) ; les requêtes n'y ont pas accès. `is_active` est nul si le modèle d'utilisateur n'a pas cette colonne. Au démarrage, Rust vérifie que chacune existe dans la base, avec ce type et cette nullabilité, et que son compte peut la lire. La longueur d'un `varchar` et la précision d'un `numeric` ne sont pas comparées.

Pour les comptes :

- `social` et `authenticator_table` donnent les tables de django-allauth. Ils sont nuls s'il n'est pas installé.
- `password_iterations` est le nombre d'itérations de `pbkdf2_sha256`. Il est nul si Django écrit les nouveaux mots de passe dans un autre format : l'API n'en écrit alors aucun.
- `sign_up` donne la colonne de l'e-mail et la valeur des autres colonnes d'un nouveau compte ; `{"now": true}` est l'heure de la création. Il est nul si seul Django peut créer un compte.

La version 1 n'avait pas `auth`, et la version 2 n'avait que la connexion par mot de passe.

## Mots de passe

[`v1/passwords.json`](v1/passwords.json) contient des mots de passe synthétiques, tels que Django les enregistre, avec la réponse attendue. Les tests Python et Rust les vérifient tous.
