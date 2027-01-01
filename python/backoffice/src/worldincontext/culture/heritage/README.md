# Le patrimoine

Le patrimoine mondial de l'Unesco et les monuments protégés, à la date choisie. Le modèle est dans [`django-heritage`](../../../../../django-heritage/README.md). Les inventions sont des événements : elles sont dans [la documentation des événements](../../../../README.md#les-événements).

```sh
python manage.py run_pipeline wikidata-heritage   # une quinzaine de minutes
```

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `wikidata-heritage` | [Wikidata](https://www.wikidata.org/) | CC0 | Fin 2026 : 1 208 sites du patrimoine mondial et 9 337 monuments |

Aucun compte, aucune clé, aucun coût. L'import repasse tous les 30 jours. Presque toute sa durée est de l'attente : le service de Wikidata limite le nombre de questions.

## À savoir

- **Patrimoine mondial.** Un site est montré de son inscription à son retrait éventuel, comme le port de Liverpool en 2021. La liste commence en 1978. Quand Wikidata n'a pas l'année, comme pour le Taj Mahal, le site est là dès 1978 avec la mention « date incertaine ». Quelques dizaines de sites manquent.
- **Monuments.** Des constructions et des sites archéologiques qui ont une protection, d'un pays ou d'ailleurs, et une page dans au moins dix Wikipédias. L'Europe et l'Amérique du Nord sont donc mieux décrites que le reste du monde.
- **Dates.** Un monument est montré depuis sa construction. Quand elle n'est pas datée, ce qui est le cas de 2 096 monuments, il n'apparaît qu'à partir de sa protection, et l'application le dit. Une date peut être celle du début du chantier ou d'un premier bâtiment disparu.
- **Avant l'an 1.** La carte commence en l'an 1 : un monument plus ancien y est dès le début, et sa fiche donne la vraie date, comme « Ve siècle av. J.-C. » pour le Parthénon.
- **Ce qui a disparu.** Le mur de Berlin est montré jusqu'en 1989. Un monument détruit et jamais protégé n'est pas dans la source.
- **Mis de côté**, avec la raison dans les problèmes de l'import : 1 807 monuments sans aucune date, 38 détruits avant l'an 1, et 31 dont la fin précède le début.
- **Lieux.** Les noms sont ceux de Wikidata, le plus souvent ceux d'aujourd'hui. Une vingtaine de sites mondiaux et 14 monuments n'ont pas de point : ils ne sont que dans la liste.

Qui possède ou gère un site vient d'[un autre import](../../links/monuments/README.md).

## Ajouter un inventaire

Les inventaires officiels, comme la base Mérimée en France, sont plus complets pour leur pays.

1. Écrivez dans `providers/` un fournisseur qui produit des `Fact` avec un `SiteFact`. Chaque source a le sien : ce qui est propre à son format y reste.
2. Ajoutez un import dans `pipelines.py`.

Le modèle, l'API et l'application ne changent pas. Rien ne rapproche deux sources : un même monument y serait deux fois.
