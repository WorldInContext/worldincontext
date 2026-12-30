# Les liens entre pays

Qui est allié avec qui, qui aide qui. Un lien va d'un pays à un autre, ou d'un pays à une organisation, avec des dates. Le modèle est dans [`django-links`](../../../../django-links/README.md).

```sh
python manage.py run_pipeline wikidata-memberships world-bank-aid   # après les frontières
```

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `wikidata-memberships` | [Wikidata](https://www.wikidata.org/) | CC0 | Les membres d'une trentaine d'alliances et d'organisations, avec leur entrée et leur sortie |
| `world-bank-aid` | [Banque mondiale](https://data.worldbank.org/indicator/DC.DAC.TOTL.CD), séries DC.DAC, d'après l'OCDE | CC BY 4.0 | L'aide au développement de 31 pays et de l'Union européenne à chaque pays, par an depuis 1960 |

Aucun compte, aucune clé, aucun coût.

## À savoir

- **Alliances.** Wikidata est écrite par des bénévoles. Les organisations sont choisies à la main dans `providers/wikidata_memberships.py`, après avoir vérifié leurs membres : celles qui y sont incomplètes, comme la Société des Nations ou le Conseil de coopération du Golfe, ne sont pas importées. Quand la date d'entrée manque, l'application le dit.
- **Aide.** Les donateurs sont ceux du comité d'aide de l'OCDE. La Chine, la Turquie et les pays du Golfe n'en sont pas : leur aide manque. L'aide versée à une organisation comme l'ONU ne va à aucun pays et n'est pas comptée. Les remboursements sont retirés : un chiffre peut être négatif.
- **La période est toujours donnée.** Une valeur est celle de la dernière année connue à la date choisie, si elle a commencé moins de cinq ans avant.
- **Pays sans code sur la carte.** Leurs liens sont mis de côté, et l'import les liste dans ses problèmes.

## Ajouter une source

1. Écrivez dans `providers/` un fournisseur qui produit des `LinkRecord`. Chaque source a le sien : ce qui est propre à son format y reste.
2. Ajoutez un `LinkPipeline` dans `pipelines.py`, avec ses `kinds` : le nom du lien dans les deux sens, son thème et son unité.

Le modèle, l'API et l'application ne changent pas. Les mots de `kinds` ne servent qu'au premier import : ils se changent ensuite dans l'administration.
