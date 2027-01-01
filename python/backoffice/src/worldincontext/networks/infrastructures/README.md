# Les infrastructures

Les routes, les voies ferrées, les ports, les aéroports et les centrales électriques du monde, les gares de France, et les câbles sous-marins des mers d'Europe. Les lieux que l'on visite aussi : les musées et les monuments de France, et les parcs nationaux des États-Unis. Le modèle est dans [`django-infrastructures`](../../../../../django-infrastructures/README.md).

```sh
python manage.py run_pipeline natural-earth-roads natural-earth-railways natural-earth-ports
python manage.py run_pipeline ourairports sncf-stations wri-power-plants emodnet-cables
python manage.py run_pipeline french-museums french-national-monuments wikidata-monuments nps-parks
```

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `natural-earth-roads` | [Natural Earth](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/roads/) 5.1.2, 1:10m | Domaine public | 56 600 tronçons de routes et de bacs |
| `natural-earth-railways` | [Natural Earth](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/railroads/) 5.1.2, 1:10m | Domaine public | 25 400 tronçons de voies ferrées |
| `natural-earth-ports` | [Natural Earth](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/ports/) 5.1.2, 1:10m | Domaine public | 1 081 ports de mer |
| `ourairports` | [OurAirports](https://ourairports.com/data/) | Domaine public | 6 350 aéroports, relus tous les 30 jours |
| `sncf-stations` | [SNCF, gares de voyageurs](https://ressources.data.sncf.com/explore/dataset/gares-de-voyageurs/) | ODbL 1.0 | 2 792 gares de France, relues tous les 30 jours |
| `wri-power-plants` | [World Resources Institute](https://github.com/wri/global-power-plant-database) 1.3.0 | CC BY 4.0 | 34 936 centrales : énergie, puissance, propriétaire, année de mise en service |
| `emodnet-cables` | [EMODnet](https://emodnet.ec.europa.eu/en/human-activities), édition du 21 décembre 2026 | CC BY 4.0 | 724 tracés de câbles de télécommunication, publiés par la France, l'Allemagne, l'Espagne et Malte |
| `french-museums` | [Ministère de la Culture, Muséofile](https://pop.culture.gouv.fr/) | Licence Ouverte 2.0 | 1 214 « musées de France », relus tous les 30 jours |
| `french-national-monuments` | [Ministère de la Culture](https://www.data.gouv.fr/datasets/frequentation-des-monuments-nationaux), positions de Wikidata | Licence Ouverte 2.0 | 93 monuments nationaux |
| `wikidata-monuments` | [Wikidata](https://www.wikidata.org/) | CC0 1.0 | 57 autres monuments de France, relus tous les 30 jours |
| `nps-parks` | [National Park Service](https://irma.nps.gov/DataStore/Reference/Profile/2317666), noms et positions de [Wikidata](https://www.wikidata.org/wiki/Property:P4083) | CC0 1.0 | 398 parcs, monuments et lieux de mémoire des États-Unis |

Aucun compte, aucune clé, aucun coût. Ces imports ne dépendent pas des frontières et prennent moins d'une minute chacun.

L'API les donne avec `/v1/infrastructures`. Le trafic des aéroports et des gares vient d'autres imports : voir [les transports](../transport/README.md). Les visites des musées, des monuments et des parcs aussi : voir [le tourisme](../../../../README.md#le-tourisme). Des chiffres par pays, comme la longueur des voies ferrées ou le trafic des ports, sont dans le [catalogue sans code](../../configured/catalogue/), sous le thème « Transports et réseaux ».

## À savoir

- **Peu de dates.** Seule la moitié des centrales a une année de mise en service. Tout le reste n'est montré qu'à partir d'un jour où la source l'a vu : mai 2022 pour Natural Earth, 2025 pour les aéroports et les gares, l'année du relevé ou fin 2021 pour les centrales. Avant ce jour, une carte vide ne veut pas dire qu'il n'y avait rien.
- **Un aéroport ou une gare compté est montré.** Si une source publie son trafic un jour plus ancien, il existait : il est montré ce jour-là aussi. En 2005, la carte n'a donc que les aéroports connus d'Eurostat.
- **2025 pour les aéroports et les gares** est une convention, celle des frontières actuelles : OurAirports et la SNCF ne disent pas depuis quand ils connaissent un lieu. Un aéroport ouvert en 2026 est donc montré un peu trop tôt.
- **Sources arrêtées.** Natural Earth date de 2022, et le World Resources Institute ne met plus sa base à jour. Ce qui a fermé depuis est encore montré, avec `certainly_valid` à faux : les centrales nucléaires allemandes arrêtées en 2023, par exemple.
- **Musées, monuments et parcs** sont dans le thème « Tourisme » de l'application, et non avec les réseaux (`topics.py`). Un parc très étendu, ou fait de plusieurs morceaux, n'est qu'un point.
- **Tracés simplifiés.** Les routes et les voies ferrées sont dessinées à l'échelle d'un pays. Le monde ne montre que les principales. Le détail change d'un pays à l'autre : ne comparez pas des longueurs.
- **Centrales agrandies.** La source donne la moyenne des années de leurs unités.
- **Puissance, pas production.** Un mégawatt solaire produit bien moins dans l'année qu'un mégawatt nucléaire.
- **Aéroports choisis.** Les grands, les moyens, et les petits qui ont des vols réguliers. Les 80 000 autres sont surtout des pistes privées et des héliports.
- **Lieux déjà publics.** Toutes ces positions sont publiées par leurs sources, et bien moins précises qu'une carte routière.
- **Câbles, presque seulement en Europe.** Aucune source libre ne donne les tracés du monde entier : ceux de TeleGeography, les plus connus, se paient, et Wikidata ne connaît que les villes aux deux bouts. Les Pays-Bas ont retiré les leurs pour raison de sécurité, et la couche britannique n'a que des câbles de plateformes pétrolières. Deux pays peuvent tracer le même câble : ne comptez pas les lignes.
- **Un câble hors service** reste souvent au fond de la mer. Son état est celui de 2026, même si l'on regarde 1995. L'édition est annuelle : changez `_EDITION` dans le fournisseur avec elle.

## Ajouter une source

1. Écrivez dans `providers/` un fournisseur qui produit des `InfrastructureFact`. Chaque source a le sien : ce qui est propre à son format y reste.
2. Ajoutez un `InfrastructurePipeline` dans `pipelines.py`. Un nouveau type s'ajoute dans `kinds.py`.

Le modèle, l'API et l'application ne changent pas.
