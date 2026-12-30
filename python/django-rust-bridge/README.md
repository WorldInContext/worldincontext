# django-rust-bridge

Pour Django, avec toutes ses bases de données : décrire précisément ce qu'une API Rust a le droit de lire.

Une API Rust lit les tables de Django sans passer par Django. Ce package produit le **manifeste** qui rend cela sûr :

- **Rien n'est exposé par défaut.** Le manifeste ne contient que les colonnes que vos requêtes déclarent. Un nouveau modèle ou un nouveau champ reste privé.
- **Une incompatibilité se voit tôt.** Un champ renommé fait échouer l'export en CI, et une base qui ne correspond pas au manifeste empêche l'API de démarrer.

Django garde les migrations, l'administration et les écritures. Seule exception : les comptes. L'API écrit ses connexions dans la table `Session` de ce package et, si vous l'y autorisez, crée des comptes et change des mots de passe. La partie Rust, qui lit le manifeste et sert l'API, est dans [`rust/django-rust-bridge`](../../rust/django-rust-bridge/). Elle ne lit que PostgreSQL.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Le package n'est pas encore sur PyPI :

```sh
pip install "django-rust-bridge @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-rust-bridge"
```

Ajoutez `"django_rust_bridge"` à `INSTALLED_APPS`, avec `django.contrib.auth`, puis lancez `python manage.py migrate`.

## Démarrage

Écrivez un catalogue de requêtes, au [format décrit ici](../../contracts/django-rust-bridge/README.md). Chaque requête déclare les tables et les colonnes qu'elle lit :

```toml
[query.reads]
stock_part = ["code", "quantity", "supplier_id"]
stock_supplier = ["id", "name"]
```

Puis exportez le manifeste, qui est écrit à côté du catalogue, et versionnez les deux :

```sh
python manage.py export_manifest chemin/catalog.toml
python manage.py export_manifest chemin/catalog.toml --check   # en CI : échoue si le manifeste n'est pas à jour
```

Le dossier [`example/`](example/) contient un stock de pièces où le téléphone du fournisseur reste privé.

## Connexions à l'API

L'administration liste les sessions ouvertes sur l'API Rust. Supprimer une session déconnecte aussitôt l'appareil. Désactiver un compte ou changer son mot de passe ferme aussi ses sessions.

Le manifeste indique où se trouvent les comptes, y compris avec un modèle d'utilisateur personnalisé. Les formats de mots de passe acceptés sont listés [côté Rust](../../rust/django-rust-auth/README.md#mots-de-passe).

Si [django-allauth](https://docs.allauth.org/) est installé, le manifeste décrit aussi ses tables : l'API peut alors connecter les utilisateurs avec les services saisis dans l'administration. Il ne contient que des noms de colonnes, jamais les secrets. `django.contrib.sites` n'est pas pris en charge avec `allauth.socialaccount`.

## API publique

| Élément | Rôle |
|---|---|
| `export_manifest` | La commande ci-dessus. `--database` choisit une autre connexion |
| `django_rust_bridge.manifest.build_manifest(catalog_path, using="default")` | Le même manifeste, sous forme de dictionnaire |
| `django_rust_bridge.manifest.ManifestError` | Une table ou une colonne déclarée n'existe pas dans les modèles |
| `django_rust_bridge.MANIFEST_VERSION` | La version du format |

## Limites de cette version

| Fonctionnalité de Django | Prise en charge |
|---|---|
| Modèles gérés ou non, tables de relations M2M, héritage multi-table | Oui, table par table |
| Types des colonnes et colonnes nullables | Oui |
| Clés, index et contraintes | Pas encore exportés |
| Valeurs par défaut, `clean()`, signaux, managers, serializers | Non, et ils ne seront jamais traduits en Rust |
| Comptes et mots de passe | Oui, pour se connecter, créer un compte et changer un mot de passe |
| django-allauth | Services OpenID Connect et adresses vérifiées |
| Groupes et permissions | Pas encore |

La commande n'a pas besoin des tables, mais avec MySQL le serveur doit être joignable. Les types dépendent de la base : exportez le manifeste avec la même sorte de base que la production.

## Compatibilité

Tant que le package est en version 0.x, l'API Python peut changer entre deux versions mineures ; le journal le signale. Le format du manifeste est versionné à part.

## Contribuer

```sh
pip install -e . --group dev
ruff check . && ruff format --check .
pytest
```

Les tests utilisent SQLite par défaut ; `DATABASE=postgres` ou `DATABASE=mysql` choisit [une autre base](../dev/README.md).

Le manifeste de l'exemple est aussi lu par les tests Rust. Si le catalogue ou les modèles de l'exemple changent, exportez-le depuis PostgreSQL : `DATABASE=postgres python manage.py export_manifest example/catalog/catalog.toml`.

## Licence

Apache 2.0.
