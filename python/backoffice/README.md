# Back-office de WorldInContext

Le projet Django du produit : il réunit les bibliothèques de `python/` dans une seule base PostgreSQL/PostGIS, que [l'API Rust](../../rust/worldincontext-api/) lit ensuite. Le client Flutter n'appelle jamais ce projet.

**Réglages de développement uniquement** : `settings.py` reprend ceux de [`python/dev`](../dev/README.md), avec une clé publique et un compte `admin` / `admin`.

## Lancer

Pour lancer tout le produit sans rien installer d'autre que Docker, voir [`docker`](../../docker/README.md). Sinon :

Il faut Python 3.12, GDAL et PostGIS ; voir [`python/dev`](../dev/README.md#bibliothèques-géographiques).

```sh
cd python/backoffice
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
(cd .. && docker compose up -d --wait postgres)
python manage.py migrate      # crée la base worldincontext et le compte admin / admin
python manage.py demo         # contours dessinés à la main, population de la France en 1980 et 2020
python manage.py runserver    # http://localhost:8000
```

Les contours de `demo` ne sont pas de vraies frontières. La population vient de l'Insee et de la Banque mondiale.

## Publier des chiffres

```python
from worldincontext.publication import publish

publish(source, domain="population", granularity="country")
```

`publish` recalcule la couverture d'une source à partir de ses chiffres actuels. Appelez-la après chaque import ou correction. Une source appartient à un seul domaine : un second appel avec un autre domaine remplace le premier.

Les chiffres dont la source n'est pas publiée restent invisibles dans l'API.

## Tests

```sh
ruff check . && ruff format --check .
pytest
```
