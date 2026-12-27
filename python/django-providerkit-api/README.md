# django-providerkit-api

Une extension de [ProviderKit](https://pypi.org/project/django-providerkit/) pour ajouter une API web depuis l'administration de Django, sans écrire de code.

On y décrit l'adresse, les paramètres, la clé, les pages, le format, les champs à lire, la licence et la citation. Un bouton **Try** montre ce que donne la première réponse, sans rien enregistrer. La bibliothèque ne sait rien des données : c'est votre projet qui dit quoi en faire.

L'appel et la lecture sont faits par [`python-providerkit-api`](../python-providerkit-api/), qui détaille [chaque entrée d'une description](../python-providerkit-api/README.md#description-dune-api).

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI :

```sh
pip install \
  "python-providerkit-api @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/python-providerkit-api" \
  "django-providerkit-api @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-providerkit-api"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    # ...
    "django_providerkit_api",
]
# Facultatif : les champs que votre projet attend. L'administration les propose dans une liste.
PROVIDERKIT_API_FIELDS = {"country": "Code du pays", "value": "Valeur"}
```

Lancez ensuite `python manage.py migrate`. La bibliothèque fonctionne avec toutes les bases de données de Django.

## Ajouter une API

1. Dans l'administration, ouvrez **APIs**, puis **Add**. Remplissez l'adresse et la licence, puis enregistrez.
2. Appuyez sur **Try**. La page montre tous les chemins du premier enregistrement avec leur valeur. S'il n'y en a aucun, elle dit ce que contient la réponse : corrigez le chemin des enregistrements.
3. Ajoutez un champ par valeur à lire, en copiant son chemin, et des règles pour écarter les lignes inutiles.
4. Essayez de nouveau jusqu'à ce que le tableau soit bon.

**Export** donne la description en JSON, sans la clé. **Add from a description** ou `python manage.py load_api_source source.json` la recrée ailleurs.

## Utiliser les enregistrements

```python
from django_providerkit_api.models import ApiSource

source = ApiSource.objects.get(code="my-source")
provider = source.get_provider()  # un provider ProviderKit
provider.fetch(path)  # écrit les réponses telles quelles
for item in provider.read(path):
    ...  # des Record, ou des Problem avec leur raison
source.get_digest()  # change dès que la description change
```

Pour montrer dans **Try** ce que votre projet fait de chaque ligne, héritez de `ApiSourceAdmin` et redéfinissez `explain_trial`.

## Sécurité

- **Clé.** Elle est chiffrée dans la base, jamais réaffichée, ni exportée, ni écrite dans une erreur. Elle est liée au site pour lequel elle a été tapée : si l'adresse change de site, il faut la taper de nouveau. Le chiffrement utilise `SECRET_KEY` (et `SECRET_KEY_FALLBACKS`), ou la liste `PROVIDERKIT_API_ENCRYPTION_KEYS` si elle existe : la première chiffre, toutes déchiffrent.
- **Adresse.** Seules les adresses `https` publiques sont interrogées ; [les limites derrière un proxy](../python-providerkit-api/README.md#sécurité) sont à connaître. `PROVIDERKIT_API_TRUSTED_HOSTS = ["data.interne.example"]` autorise des exceptions, choisies dans les réglages et pas dans l'administration.
- **Droits.** **Try** envoie une requête avec la clé : il faut le droit de modifier la source.
- **Champs.** Un chemin ne fait que chercher une clé dans les données. Rien n'est exécuté.

## Contribuer

```sh
pip install -e ../python-providerkit-api -e . --group dev
ruff check . && ruff format --check .
pytest
```

Pour choisir la base de données, voir [`python/dev`](../dev/README.md#choisir-la-base-de-données).

## Licence

MIT, comme ProviderKit.
