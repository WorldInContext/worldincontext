# django-data-bridge

Des imports qui tournent en tâche de fond, n'enregistrent que ce qui a changé et gardent la trace de tout. Pour Django, avec toutes ses bases de données.

La bibliothèque ne sait rien des données transportées. Vous déclarez d'où elles viennent, ce qu'elles veulent dire et où les écrire ; elle s'occupe du reste :

- le fichier d'origine est conservé, avec son empreinte, sa licence et la citation à afficher ;
- relancer un import ne crée pas de doublon ;
- un fait inutilisable est mis de côté avec la raison, sans arrêter les autres ;
- si un import échoue, les dernières données valides restent en place ;
- si la source ne répond pas, une copie déposée à la main peut la remplacer ;
- un seul bouton charge toutes les sources dans le bon ordre, puis chacune est actualisée à son rythme ;
- une page montre l'avancement et le temps restant, et dit si un échec vient de la source ;
- une source qui perd soudain plus de 10 % de son contenu est refusée, sauf accord explicite.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Les packages ne sont pas encore sur PyPI :

```sh
pip install \
  "python-data-bridge @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/python-data-bridge" \
  "django-temporal-core @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-temporal-core" \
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
from datetime import timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline


class Parts(Pipeline):
    code = "parts"
    name = "Pièces du fournisseur"
    provider = PartsProvider()  # voir python-data-bridge
    followed_by = ("price-list",)  # à relancer après chaque succès
    refresh_every = timedelta(days=7)

    def facts(self, records, dataset):
        for row in records:
            if row["price"]:
                yield Fact(row["reference"], row["price"])
            else:
                yield Rejection(row["reference"], "Prix absent.")

    def get_sink(self):
        return PartSink()
```

Pour ne pas lister chaque import, donnez un motif : `DATA_BRIDGE_PIPELINES = ["monprojet.*.pipelines"]` déclare tous ceux que définissent ou importent les modules `pipelines` des packages de `monprojet`. Avec `"monprojet.**.pipelines"`, les packages rangés dans d'autres sont lus aussi. Pour faire passer certains packages en premier, écrivez leur motif avant : un import trouvé deux fois garde sa première place.

Pour des imports qui ne sont pas des classes, par exemple décrits dans la base, donnez des fonctions qui renvoient des objets `Pipeline` : `DATA_BRIDGE_PIPELINE_SOURCES = ["monprojet.sources.configured"]`. Elles sont appelées à chaque lecture de la liste, même avant la création de la base : renvoyez alors une liste vide.

`PartSink` écrit dans vos modèles ; voir [l'exemple complet](example/catalogue/pipelines.py) et la description de `Sink` dans [`pipelines.py`](src/django_data_bridge/pipelines.py). Un import sans `provider` calcule ses faits à partir de la base. Si ce qu'il faut demander à la source dépend de la base, redéfinissez `fetch`.

### Ordre, rythme et mise à jour

Tous ces attributs sont facultatifs :

| Attribut | Rôle |
|---|---|
| `needs` | Imports qui doivent avoir réussi au moins une fois. Sinon, l'exécution est passée, avec la raison |
| `after` | Imports à lancer avant, s'ils font partie du même chargement, même s'ils échouent |
| `followed_by` | Imports à relancer après chaque succès. L'actualisation automatique et la relance des échecs s'en passent si rien n'a changé |
| `follows_everything` | L'import passe à la fin de chaque lot, après tous les autres : pour un bilan de tout ce qui est enregistré |
| `keep_files` | Nombre de fichiers d'origine gardés sur le disque, les derniers d'abord. `None` pour tous |
| `may_be_empty` | Un succès sans aucun fait est normal. Sinon, la liste le signale |
| `refresh_every` | Rythme de l'actualisation. `None` pour une édition fixe ou un calcul |
| `revision` | À augmenter quand le code tire d'autres faits de la même source : les bases existantes se mettent alors à jour |
| `alert_after` | Durée d'une panne avant d'être [prévenu](#être-prévenu-dune-panne), 3 jours par défaut. `None` pour ne jamais l'être |
| `max_duration` | Durée après laquelle une exécution est considérée comme perdue, 30 minutes par défaut |
| `record_by` | Nombre de faits à enregistrer à la fois, pour un import qui dure des heures. S'il s'arrête, ce qui est enregistré reste, et la prochaine exécution continue. `None`, par défaut, pour tout enregistrer ou rien |
| `asks_while_recording` | L'enregistrement interroge lui-même la source : aucun autre fichier de ce site n'est téléchargé pendant ce temps |

## Lancer un import

- **Dans l'administration :** le bouton **Load everything** de la liste charge tout, dans le bon ordre. Le bouton **Run** d'un import, ou l'action sur plusieurs, ne lance que ceux-là et ce qui les suit. Il faut la permission `run_pipeline`. La liste des exécutions montre celles qui attendent, l'étape en cours, les nombres de faits et les problèmes.
- **Pour relancer ce qui n'a rien donné :** le bouton **Retry failed imports** de la liste relance les imports en échec, ceux qui ont été passés faute d'une source, et ceux qui ont réussi sans aucun fait. Il les nomme avant de demander confirmation. Les autres ne sont pas refaits, sauf ceux qui suivent un import dont les données changent. Un import désactivé ou non configuré est laissé de côté, avec ceux qui en ont besoin.
- **Pour suivre un chargement :** la page **Progress** du lot se recharge seule. Elle donne le nombre d'imports finis, ceux en cours, les échecs et le temps restant. C'est une estimation : chaque import compte pour sa durée de la dernière fois ou, à défaut, pour la moyenne du lot.
- **Pour désactiver un import :** décochez *enabled* dans sa fiche, ou utilisez l'action **Disable the selected pipelines**. Rien ne le lance plus, pas même **Load everything**. Ses données restent.
- **En ligne de commande :** `python manage.py run_pipeline --all` charge tout, et `run_pipeline parts` un seul import. `--enqueue` les confie au worker. Sans nom, la commande liste les imports.
- **Depuis du code :** `start_everything()` et `start("parts")`, dans `django_data_bridge.engine`, et `retry()`, dans `django_data_bridge.schedule`.

Les imports d'une même demande passent l'un après l'autre. Un échec n'arrête pas les suivants : ils utilisent les dernières données valides.

### Le worker

Les imports passent par les [tâches de Django](https://docs.djangoproject.com/fr/6.0/topics/tasks/). Django ne fournit pas de worker : par défaut, la tâche s'exécute dans la requête elle-même, et le navigateur attend. En production, installez un backend, par exemple [`django-tasks-db`](https://pypi.org/project/django-tasks-db/), qui garde la file dans la base :

```python
INSTALLED_APPS += ["django_tasks_db"]
TASKS = {"default": {"BACKEND": "django_tasks_db.DatabaseBackend"}}
```

```sh
python manage.py db_worker   # à garder en marche, comme le serveur web
```

### Télécharger d'avance

`DATA_BRIDGE_DOWNLOADS_AHEAD = 4` télécharge jusqu'à quatre fichiers des imports suivants du lot pendant qu'un import s'enregistre. Par défaut, rien n'est téléchargé d'avance.

- **Le résultat est le même.** Les imports sont lus et enregistrés un par un, dans le même ordre.
- **Un site n'est interrogé que pour un fichier à la fois.**
- **Certains imports attendent leur tour :** ceux qui redéfinissent `fetch()`, car leur question peut dépendre de la base, et ceux que l'actualisation peut passer.
- **Gardez un seul worker.** Les fichiers attendent dans son dossier temporaire, au plus 60. Aucun téléchargement ne commence s'ils font déjà 3 Go.

### L'actualisation automatique

```sh
python manage.py refresh_pipelines --every 5   # à garder en marche : vérifie toutes les 5 minutes
python manage.py refresh_pipelines             # une seule vérification, par exemple depuis cron
```

La commande ne fait que confier au worker ce qui est dû :

- **une source** dont le rythme est atteint. Un administrateur peut le changer dans la fiche de l'import : un nombre de jours, ou `0` pour arrêter ;
- **un échec**, une heure après, puis de moins en moins souvent, jusqu'à une fois par jour ;
- **un import dont la déclaration a changé** : autre `revision`, autre version, adresse ou empreinte du fichier ;
- **un nouvel import**, si quelqu'un a déjà demandé de tout charger.

Rien ne démarre tout seul dans une base vide. Une source essayée seule est ensuite actualisée, sans entraîner les autres.

La liste des imports montre la dernière mise à jour, la prochaine et l'état de chacun. Des messages en haut signalent :

- **les sources indisponibles**, par exemple en maintenance : elles sont redemandées toutes seules ;
- **les accès refusés** : attendre suffit rarement ;
- **les autres échecs** ;
- **les imports non configurés**, avec la variable à définir. Ils sont passés, pas tentés ;
- **les imports réussis mais vides** ;
- **les sources en retard** de plus d'un jour.

### Montrer l'avancement d'une étape longue

`report(done, total)`, dans `data_bridge`, dit où en est un téléchargement ou un enregistrement. `track(items, total)` le fait pour une boucle. L'appel est gratuit si personne n'écoute. Avec SQLite, qui n'accepte qu'une écriture à la fois, seule l'étape est montrée.

## Quand la source ne répond pas

Chaque import essaie d'abord la source. Si elle est injoignable (`DownloadError`), ou si elle envoie un mauvais fichier, il essaie les moyens de repli du provider, puis utilise la copie la plus récente qu'il a, sans jamais remplacer des données par de plus anciennes.

### Un mauvais fichier

Un site en maintenance envoie souvent une page web à la place du fichier. Deux contrôles évitent de la prendre pour des données :

- **À la réception :** un fichier vide, une page web, ou un fichier d'un autre type que celui annoncé par l'adresse est refusé. Il n'est pas gardé. Pour un provider qui redéfinit `fetch()`, le type n'est vérifié que s'il donne `source_file_type`.
- **À la lecture :** un fichier que le provider ne peut pas lire jusqu'au bout est gardé, pour comprendre pourquoi, mais ne sert jamais de copie. Une copie illisible ou vide est ignorée, et la précédente est essayée.

Un provider adapte le premier contrôle avec `source_file_type`, par exemple `".zip"`, ou `".html"` s'il attend une page. Pour tout autre cas, il redéfinit `check_source_file()` :

```python
from data_bridge import DataProvider
from providerkit import InvalidFile


class RatesProvider(DataProvider):
    def check_source_file(self, file, name=""):
        super().check_source_file(file, name)
        if b"EUR" not in file.read(1000):
            raise InvalidFile("Le fichier ne contient pas l'euro.")
```

### Déposer une copie

Pour déposer une copie, ouvrez l'import dans l'administration, puis **Add a copy**. Donnez le fichier tel que la source le publie et le jour où il en vient. Il faut la permission `run_pipeline` et celle de modifier un import. Un fichier illisible, vide, ou différent de l'empreinte attendue est refusé. L'import est ensuite lancé.

- **Ce qui se voit :** l'import passe à l'état « from a copy », avec le jour de la copie. L'exécution garde l'erreur de la source dans `source_error`.
- **Ensuite :** la source est redemandée chaque jour. Dès qu'elle répond, ses données remplacent celles de la copie. Avec `refresh_days` à `0`, elle ne l'est plus.
- **Copie d'une autre installation :** le bouton **Download** d'un fichier conservé (« snapshot ») donne de quoi la déposer ailleurs. C'est le moyen de le faire pour un import qui réunit plusieurs fichiers.
- **Licence :** vérifiez que celle de la source permet de garder une copie. La bibliothèque l'affiche, mais ne juge pas.

Un provider peut avoir ses propres moyens de repli, par exemple un miroir ou une archive. Il les essaie dans `find_fallback()`, écrit le fichier au chemin donné, et dit d'où il vient et de quel jour il est :

```python
from datetime import date

from data_bridge import DataProvider, download
from providerkit import Fallback


class RatesProvider(DataProvider):
    def find_fallback(self, service_name, dataset, path):
        download("https://mirror.example.org/rates.csv", path)
        return Fallback(path, origin="mirror.example.org", day=date(2026, 12, 1))
```

Ce fichier est gardé comme une copie : les mêmes règles s'appliquent, et la plus récente sert.

Une copie n'est pas utilisée si l'adresse de la source a changé depuis son dépôt, car c'est souvent une autre édition. Une copie jamais utilisée peut être supprimée.

## Être prévenu d'une panne

`DATA_BRIDGE_ALERTS = "monprojet.alerts.send"` donne la fonction qui envoie le message, par le moyen de votre choix. Sans ce réglage, les problèmes ne se voient que dans l'administration.

```python
def send(report):
    lines = [
        f"{one.state} : {one.level.label} depuis le {one.since:%d/%m}. {one.reason}"
        for one in report.problems
    ]
    lines += [f"{state} : rétabli" for state in report.recovered]
    mail_admins("Imports", "\n".join(lines))  # une exception fait réessayer plus tard
```

`refresh_pipelines` l'appelle quand un import, depuis `alert_after` :

- **échoue** à chaque essai (`failing`) ;
- **vient d'une copie**, car la source ne répond pas (`copy`) ;
- **n'est plus relancé** alors qu'il est dû (`late`) : le worker est sans doute arrêté.

Tous les problèmes sont dans le même message. Un autre part dès qu'il y a un nouveau problème ou qu'une source remarche, mais au plus un par jour. Sans changement, un rappel part tous les 7 jours. Un import désactivé, non configuré ou dont l'actualisation est arrêtée n'est jamais signalé.

## Erreurs

| Erreur d'une exécution | Cause |
|---|---|
| `DownloadError` | Fichier inaccessible, trop gros, ou différent de l'empreinte attendue |
| `UnreadableFile` | Le provider ne peut pas lire le fichier : il est abîmé, ou la source a changé de format |
| `TooManyWithdrawals` | La source a perdu trop de faits. Vérifiez-la, puis utilisez **Run and allow withdrawals** ou `--allow-withdrawals` |
| `TooManyIssues` | Plus de la moitié des faits sont inutilisables |

Les seuils se règlent par import : `max_withdrawn_share` et `max_set_aside_share`.

## Limites de cette version

- Chaque import relit le fichier entier : pas de curseur ni de flux continu.
- Tous les faits d'un import tiennent en mémoire.
- L'import et ses modèles doivent être dans la base par défaut.
- Une exécution interrompue brutalement (worker arrêté ou rechargé, coupure de courant) reste affichée « running » jusqu'à `max_duration`. `refresh_pipelines` la déclare alors en échec et reprend la suite.
- Si `refresh_pipelines` s'arrête, aucune alerte ne part : surveillez cette commande comme le serveur web.
- Il n'y a pas d'étape de relecture avant publication.

## Contribuer

```sh
pip install -e ../python-data-bridge -e ../django-temporal-core -e . --group dev
ruff check . && ruff format --check .
pytest
```

Pour choisir la base de données, voir [`python/dev`](../dev/README.md#choisir-la-base-de-données).

## Licence

Apache 2.0.
