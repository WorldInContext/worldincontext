# Les liens entre pays

Qui est allié avec qui, qui aide, sanctionne, vend des armes ou accueille des réfugiés. Un lien va d'un pays à un autre, ou d'un pays à une organisation, avec des dates. Le modèle est dans [`django-links`](../../../../django-links/README.md). Les [propriétaires des médias](media/README.md) et [ceux des monuments](monuments/README.md) sont aussi des liens, dans les dossiers `media` et `monuments`.

```sh
python manage.py run_pipeline wikidata-memberships eu-sanctions world-bank-aid   # après les frontières
python manage.py run_pipeline unhcr-refugees un-migrants cepii-trade eurostat-visitors
```

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `wikidata-memberships` | [Wikidata](https://www.wikidata.org/) | CC0 | Les membres d'une trentaine d'alliances et d'organisations, avec leur entrée et leur sortie |
| `world-bank-aid` | [Banque mondiale](https://data.worldbank.org/indicator/DC.DAC.TOTL.CD), séries DC.DAC, d'après l'OCDE | CC BY 4.0 | L'aide au développement de 31 pays et de l'Union européenne à chaque pays, par an depuis 1960 |
| `eu-sanctions` | [Carte des sanctions de l'UE](https://www.sanctionsmap.eu/) | CC BY 4.0, la règle générale des sites de la Commission | Les sanctions en vigueur de l'Union européenne et de l'ONU |
| `cepii-trade` | [CEPII, BACI](https://www.cepii.fr/CEPII/fr/bdd_modele/bdd_modele_item.asp?id=37) 202601, d'après UN Comtrade | Licence Ouverte 2.0 | Le commerce de marchandises et d'armes entre pays, par an de 1995 à 2024 |
| `unhcr-refugees` | [HCR](https://www.unhcr.org/refugee-statistics/) | CC BY 4.0 | Réfugiés, demandeurs d'asile et autres personnes à protéger, au 31 décembre depuis 1951 |
| `un-migrants` | [ONU, International Migrant Stock](https://www.un.org/development/desa/pd/content/international-migrant-stock) 2024 | CC BY 3.0 IGO | Les personnes nées dans un pays et vivant dans un autre, tous les cinq ans depuis 1990, puis en 2024 |
| `eurostat-visitors` | [Eurostat, tour_occ_arnraw](https://ec.europa.eu/eurostat/databrowser/view/tour_occ_arnraw/default/table) | CC BY 4.0 | Les touristes venus d'une quarantaine de pays et accueillis dans une trentaine de pays d'Europe, par an depuis 1990 |

Aucun compte, aucune clé, aucun coût.

## À savoir

- **Alliances.** Wikidata est écrite par des bénévoles. Les organisations sont choisies à la main dans `providers/wikidata_memberships.py`, après avoir vérifié leurs membres : celles qui y sont incomplètes, comme la Société des Nations ou le Conseil de coopération du Golfe, ne sont pas importées. Quand la date d'entrée manque, l'application le dit.
- **Aide.** Les donateurs sont ceux du comité d'aide de l'OCDE. La Chine, la Turquie et les pays du Golfe n'en sont pas : leur aide manque. L'aide versée à une organisation comme l'ONU ne va à aucun pays et n'est pas comptée. Les remboursements sont retirés : un chiffre peut être négatif.
- **Sanctions.** Seules celles qui sont en vigueur sont publiées : quand l'une est levée, elle disparaît. Celles d'un seul pays, comme les États-Unis, n'y sont pas. La source range sous l'Ukraine trois régimes qui répondent aux actions de la Russie : ils sont rattachés à la Russie (`_AIMED_AT_RUSSIA`). Les raisons en français sont écrites à la main (`_REASONS`) ; un nouveau régime garde les mots anglais de la source.
- **Commerce.** Le fichier du CEPII pèse 2,4 Go et a une ligne par produit. L'import le lit sur le serveur et ne garde que les sommes par couple de pays, à partir de 10 000 dollars. Le code « Autre Asie » est rattaché à Taïwan, comme le conseille le CEPII. La Belgique et le Luxembourg n'ont qu'un chiffre commun jusqu'en 1998 : il est mis de côté.
- **Armes.** Ce sont les produits des douanes 93 (armes et munitions, chasse comprise) et 8710 (blindés). Les avions de combat sont mêlés aux avions civils, et les navires de guerre à d'autres navires : ils ne sont pas comptés. Le [SIPRI](https://www.sipri.org/databases/armstransfers), plus complet, ne permet pas de republier ses données librement.
- **Réfugiés.** Les Palestiniens aidés par l'UNRWA et les personnes déplacées dans leur propre pays n'y sont pas. Les personnes sans origine connue ou apatrides sont mises de côté.
- **Migrants.** Un total de personnes présentes, pas des arrivées dans l'année. Il comprend une partie des réfugiés : n'additionnez pas les deux.
- **Touristes.** Eurostat compte les clients à l'arrivée dans chaque hébergement : un voyageur qui change d'hôtel compte deux fois. Les voyages hors d'Europe n'y sont pas. La Suisse et le Liechtenstein ont un seul chiffre comme pays d'origine : il est donné à la Suisse. Un zéro est mis de côté, car il veut souvent dire que le pays ne distingue plus cette origine.
- **La période est toujours donnée.** Une valeur est celle de la dernière année connue à la date choisie, si elle a commencé moins de cinq ans avant.
- **Pays sans code sur la carte.** Leurs liens sont mis de côté, et l'import les liste dans ses problèmes.

## Ajouter une source

1. Écrivez dans `providers/` un fournisseur qui produit des `LinkRecord`. Chaque source a le sien : ce qui est propre à son format y reste.
2. Ajoutez un `LinkPipeline` dans `pipelines.py`, avec ses `kinds` : le nom du lien dans les deux sens, son thème et son unité.

Le modèle, l'API et l'application ne changent pas. Les mots de `kinds` ne servent qu'au premier import : ils se changent ensuite dans l'administration.
