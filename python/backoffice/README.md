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
python manage.py run_pipeline natural-earth cliopatria   # vraies frontières, une à deux minutes
python manage.py run_pipeline wikidata-names             # noms français, environ cinq minutes
python manage.py runserver    # http://localhost:8000
python manage.py db_worker    # dans un autre terminal : exécute les imports demandés dans l'administration
```

`python manage.py demo` ajoute un petit jeu d'essai, utilisé par les tests de l'API : des contours dessinés à la main, dans la perspective `demo`, et la population de la France en 1980 et 2020. Cette population vient de l'Insee et de la Banque mondiale.

## Les frontières

| Import | Source | Licence | Période utilisée |
|---|---|---|---|
| `natural-earth` | [Natural Earth](https://www.naturalearthdata.com/) 5.1.2, 1:50m | Domaine public | Depuis 2025 |
| `cliopatria` | [Cliopatria](https://github.com/Seshat-Global-History-Databank/cliopatria) 0.2.1 | CC BY 4.0 | De l'an 1 à 2024 |
| `border-takeovers` | Calculé à partir des contours | | Toute la période ; relancé après chaque import |
| `wikidata-names` | [Wikidata](https://www.wikidata.org/) | CC0 | Partout où la fiche du territoire est connue |

La carte les réunit dans la perspective `reference`. Les empires et alliances, qui recouvrent d'autres territoires, sont dans `reference-groups`. **La licence de Cliopatria oblige à la citer là où la carte est montrée** : la description de la perspective, que renvoie l'API, contient les crédits.

Pour ajouter une source, écrivez dans `src/worldincontext/providers/` un fournisseur qui produit des `BorderRecord`, puis dans `borders/pipelines.py` un import de quelques lignes qui dit pour quelle période l'utiliser (`since`, `until`). Rien d'autre ne change.

À savoir avant de se fier à la carte :

- **Dates à l'année près.** Pendant une année de changement, l'ancien contour et le nouveau sont tous deux possibles : `certainly_valid` est faux.
- **Contrôle de fait.** Cliopatria dessine qui contrôle un territoire, selon ses auteurs. Ainsi, la Tchécoslovaquie est comprise dans l'URSS de 1969 à 1990.
- **Lacunes.** Une zone vide n'est pas documentée par la source. Les entités disparues avant l'an 1 sont listées dans les problèmes de l'import.
- **Rupture en 2025.** Au changement de source, les contours et le nombre de territoires changent (petits États et dépendances en plus) sans que le monde ait changé.
- **Noms.** Avant 2025, les noms français viennent de Wikidata. Cliopatria relie parfois un État à une mauvaise fiche, comme le Danemark à celle du roi Christophe II. Un nom n'est donc repris que si deux sources donnent la même fiche, ou si Wikidata la connaît aussi sous le nom anglais du territoire. Les autres restent sans nom français et sont listés dans les problèmes de l'import.

Relancez `wikidata-names` après un import de frontières : il ne les suit pas tout seul, car Wikidata peut refuser de répondre. L'import respecte les attentes que demande Wikimedia. Pour un usage régulier, présentez-vous avec `DATA_BRIDGE_WIKIDATA_USER_AGENT`, par exemple `MonSite/1.0 (contact@example.org)` : les clients anonymes sont plus limités.

[CShapes 2.0](https://icr.ethz.ch/data/cshapes/), plus précis depuis 1886, interdit l'usage commercial : il n'est pas utilisé.

## Publier des chiffres

```python
from worldincontext.publication import publish

publish(source, domain="population", granularity="country")
```

`publish` recalcule la couverture d'une source à partir de ses chiffres actuels. Appelez-la après chaque import ou correction. Une source appartient à un seul domaine : un second appel avec un autre domaine remplace le premier.

Les chiffres dont la source n'est pas publiée restent invisibles dans l'API.

## Quelle source passe en premier

L'ordre se règle par type de donnée et par territoire, dans l'administration : « Source rules ». Pour chaque cas, la source officielle est la référence si elle a un chiffre ce jour-là ; sinon, la suivante prend sa place et l'application dit qu'elle n'est pas officielle. Les autres sources restent visibles : elles complètent la référence (`enrichment`) ou la vérifient (`validation`). Voir [`django-data-coverage`](../django-data-coverage/README.md#quelle-source-croire-dabord).

Un import crée ses règles avec `get_or_create`, pour ne jamais écraser le choix d'un administrateur.

`python manage.py run_pipeline source-comparison` compare les sources de vérification à la référence. Les écarts de plus de 1 % sont dans « Series comparisons », à relire. Un résultat qui change est à relire de nouveau. Lancez-le aussi après avoir changé une règle.

## Tests

```sh
ruff check . && ruff format --check .
pytest
```
