# django-data-bridge

Des imports qui tournent en tâche de fond, n'enregistrent que ce qui a changé et gardent la trace de tout. Pour Django, avec toutes ses bases de données.

La bibliothèque ne sait rien des données transportées. Vous déclarez d'où elles viennent, ce qu'elles veulent dire et où les écrire ; elle s'occupe du reste :

- le fichier d'origine est conservé, avec son empreinte, sa licence et la citation à afficher ;
- relancer un import ne crée pas de doublon ;
- un fait inutilisable est mis de côté avec la raison, sans arrêter les autres ;
- si un import échoue, les dernières données valides restent en place ;
- une source qui perd soudain plus de 10 % de son contenu est refusée, sauf accord explicite.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI :

```sh
pip install \
  "python-data-bridge @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/python-data-bridge" \
  "django-data-bridge @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-data-bridge"
```

```python
INSTALLED_APPS = [
    "django_boosted",  # avant django.contrib.admin
    # ...
    "django_providerkit",  # facultatif : lit la configuration des fournisseurs dans les réglages
    "django_data_bridge",
]
MIDDLEWARE = [
    # ... après AuthenticationMiddleware, pour savoir qui a demandé un import
    "django_boosted.middleware.CurrentUserMiddleware",
]
MEDIA_ROOT = "…"  # les fichiers d'origine y sont conservés
DATA_BRIDGE_PIPELINES = ["catalogue.pipelines.Parts"]
```

Lancez ensuite `python manage.py migrate`, qui inscrit aussi les imports déclarés dans l'administration.

## Démarrage

```python
from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline


class Parts(Pipeline):
    code = "parts"
    name = "Pièces du fournisseur"
    provider = PartsProvider()  # voir python-data-bridge
    followed_by = ("price-list",)  # à relancer après chaque succès

    def facts(self, records, dataset):
        for row in records:
            if row["price"]:
                yield Fact(row["reference"], row["price"])
            else:
                yield Rejection(row["reference"], "Prix absent.")

    def get_sink(self):
        return PartSink()
```

Pour ne pas lister chaque import, donnez un motif : `DATA_BRIDGE_PIPELINES = ["monprojet.*.pipelines"]` déclare tous ceux que définissent ou importent les modules `pipelines` des packages de `monprojet`.

Pour des imports qui ne sont pas des classes, par exemple décrits dans la base, donnez des fonctions qui renvoient des objets `Pipeline` : `DATA_BRIDGE_PIPELINE_SOURCES = ["monprojet.sources.configured"]`. Elles sont appelées à chaque lecture de la liste, même avant la création de la base : renvoyez alors une liste vide.

`PartSink` écrit dans vos modèles ; voir [l'exemple complet](example/catalogue/pipelines.py) et la description de `Sink` dans [`pipelines.py`](src/django_data_bridge/pipelines.py). Un import sans `provider` calcule ses faits à partir de la base. Si ce qu'il faut demander à la source dépend de la base, redéfinissez `fetch`.

## Lancer un import

- **Dans l'administration :** le bouton **Run** d'un import, ou l'action sur plusieurs. Il faut la permission `run_pipeline`. La liste des exécutions montre l'étape en cours, les nombres de faits et les problèmes.
- **En ligne de commande :** `python manage.py run_pipeline parts` l'exécute tout de suite. `--enqueue` le confie au worker. Sans nom, la commande liste les imports.
- **Depuis du code :** `django_data_bridge.engine.start("parts")`.

### Le worker

Les imports passent par les [tâches de Django](https://docs.djangoproject.com/fr/6.0/topics/tasks/). Django ne fournit pas de worker : par défaut, la tâche s'exécute dans la requête elle-même, et le navigateur attend. En production, installez un backend, par exemple [`django-tasks-db`](https://pypi.org/project/django-tasks-db/), qui garde la file dans la base :

```python
INSTALLED_APPS += ["django_tasks_db"]
TASKS = {"default": {"BACKEND": "django_tasks_db.DatabaseBackend"}}
```

```sh
python manage.py db_worker   # à garder en marche, comme le serveur web
```

## Erreurs

| Erreur d'une exécution | Cause |
|---|---|
| `DownloadError` | Fichier inaccessible, trop gros, ou différent de l'empreinte attendue |
| `TooManyWithdrawals` | La source a perdu trop de faits. Vérifiez-la, puis utilisez **Run and allow withdrawals** ou `--allow-withdrawals` |
| `TooManyIssues` | Plus de la moitié des faits sont inutilisables |

Les seuils se règlent par import : `max_withdrawn_share` et `max_set_aside_share`.

## Limites de cette version

- Chaque import relit le fichier entier : pas de curseur ni de flux continu.
- Tous les faits d'un import tiennent en mémoire.
- L'import et ses modèles doivent être dans la base par défaut.
- Il n'y a pas de planification : appelez la commande depuis `cron`, par exemple.
- Une exécution interrompue brutalement (coupure de courant) reste affichée « running ». Elle ne bloque pas la suivante.
- Il n'y a pas d'étape de relecture avant publication.

## Contribuer

```sh
pip install -e ../python-data-bridge -e . --group dev
ruff check . && ruff format --check .
pytest
```

Pour choisir la base de données, voir [`python/dev`](../dev/README.md#choisir-la-base-de-données).

## Licence

Apache 2.0.
