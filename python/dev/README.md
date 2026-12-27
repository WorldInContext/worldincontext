# Environnement de développement des bibliothèques Django

`devproject` est un petit projet Django partagé par les bibliothèques de `python/`. Il n'est jamais publié ni inclus dans leurs packages.

## Lancer une bibliothèque

Il faut Python 3.12. Par défaut, chaque bibliothèque utilise un fichier SQLite :

```sh
cd python/django-temporal-core
python -m venv .venv && . .venv/bin/activate
pip install -e . --group dev       # pip 25.1 ou plus récent
python manage.py migrate           # crée la base et le compte admin / admin
python manage.py runserver         # http://localhost:8000
```

`migrate` ne crée le compte `admin` / `admin` que s'il n'existe aucun superutilisateur. Ce compte est réservé au développement : n'exposez pas ce serveur et ne visez pas une base partagée.

## Choisir la base de données

Les bibliothèques réutilisables doivent fonctionner avec toutes les bases de Django. La variable `DATABASE` choisit celle des commandes et des tests :

| `DATABASE` | Serveur | Réglages |
|---|---|---|
| `sqlite` (par défaut) | aucun | fichier `python/dev/<bibliothèque>.sqlite3` |
| `postgres` | `docker compose up -d --wait postgres` | `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE` |
| `mysql` (ou MariaDB) | `docker compose up -d --wait mysql` | `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE` ; installez aussi `--group mysql` |

Les commandes `docker compose` se lancent dans `python/`. Par exemple : `DATABASE=postgres pytest`. La CI teste les trois bases.

Pour repartir de zéro, supprimez le fichier `.sqlite3`, ou lancez `docker compose down --volumes` (efface les bases de toutes les bibliothèques).

## Bibliothèques géographiques

La géographie est propre au produit et n'utilise que PostGIS. GeoDjango a aussi besoin de GDAL sur votre machine : `sudo apt install gdal-bin`, `brew install gdal`, ou les [instructions Windows de Django](https://docs.djangoproject.com/fr/6.0/ref/contrib/gis/install/). Avec un PostgreSQL local, installez aussi PostGIS.

Dans `example/settings.py`, ajoutez `django.contrib.gis` aux applications et utilisez `postgres("ma_bibliotheque", engine="django.contrib.gis.db.backends.postgis")` au lieu de `databases()`. Dans le workflow de CI, ajoutez `postgis: true`.

## Ajouter une bibliothèque

1. Copiez `manage.py` depuis `django-temporal-core`, sans le modifier.
2. Créez `example/settings.py` et une application d'exemple dans `example/` :

   ```python
   from devproject.settings import *  # noqa: F403
   from devproject.settings import INSTALLED_APPS, databases

   INSTALLED_APPS = [*INSTALLED_APPS, "ma_bibliotheque", "mon_exemple"]
   DATABASES = databases("ma_bibliotheque")
   ```

3. Dans `pyproject.toml`, reprenez le groupe `dev` et les sections `tool.pytest`, `tool.coverage` et `tool.ruff`.
4. Copiez `.github/workflows/django-temporal-core.yml` et changez le nom et les chemins. Les étapes communes sont dans `django-package.yml`.

### Dépendre d'une autre bibliothèque du dépôt

Déclarez-la normalement dans `pyproject.toml`, par exemple `django-temporal-core>=0.1,<0.2`. Comme elle n'est pas sur PyPI, installez-la d'abord avec `pip install -e ../django-temporal-core`. En CI, donnez son dossier dans `local-dependencies` (plusieurs noms séparés par des espaces) et ajoutez-le aux chemins qui déclenchent le workflow.
