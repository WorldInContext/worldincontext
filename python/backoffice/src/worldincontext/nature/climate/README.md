# Climat et montée de la mer

Des chiffres par territoire, du pays à la ville, pour le monde entier. Aucun compte, aucune clé, aucun coût, et l'usage commercial est permis en citant les sources.

```sh
python manage.py run_pipeline era5-temperature cmip6-warming sea-level-projections   # après les frontières
```

Chaque mesure prend environ 5 minutes : 315 Mo téléchargés et 268 000 chiffres. Une projection prend moins d'une minute.

## Mesuré, ou projeté

Les deux ne sont jamais dans le même indicateur.

| Import | Indicateur | Source | Période |
|---|---|---|---|
| `era5-temperature` | Température moyenne | ERA5 | Chaque année depuis 1950 |
| `era5-precipitation` | Pluie et neige | ERA5 | Idem |
| `era5-humidity` | Humidité de l'air | ERA5 | Idem |
| `era5-wind` | Vent moyen | ERA5 | Idem |
| `era5-hot-days` | Jours à 35 °C ou plus | ERA5 | Idem |
| `era5-frost-days` | Jours de gel | ERA5 | Idem |
| `era5-heavy-rain` | Plus forte pluie en 5 jours | ERA5 | Idem |
| `era5-dry-spell` | Plus longue période sans pluie | ERA5 | Idem |
| `sea-level-projections` | Projection : montée de la mer | GIEC, 6e rapport | 2050, 2100 et 2150 |
| `cmip6-warming` | Projection : réchauffement | CMIP6 | 2020-2039, 2040-2059, 2060-2079, 2080-2099 |
| `cmip6-hot-days` | Projection : jours à 35 °C en plus | CMIP6 | Idem |
| `cmip6-precipitation` | Projection : pluie et neige | CMIP6 | Idem |
| `cmip6-heavy-rain` | Projection : fortes pluies | CMIP6 | Idem |

- **ERA5** est une réanalyse du service européen Copernicus : un modèle qui réunit toutes les mesures de l'époque. Ses chiffres ont donc le statut « estimé ».
- **Les projections** suivent un seul scénario d'émissions, l'intermédiaire SSP2-4.5, et donnent la médiane des modèles. Ce ne sont pas des prévisions. Le réchauffement et les pluies sont des écarts avec la moyenne 1995-2014.
- **Aucune prévision météo** des prochains jours n'est importée.

Tout vient des fichiers du [Climate Change Knowledge Portal](https://climateknowledgeportal.worldbank.org/) de la Banque mondiale, sous [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), comme [ERA5](https://forum.ecmwf.int/t/cc-by-licence-to-replace-licence-to-use-copernicus-products-on-02-july-2025/13464) et les [projections du GIEC](https://sealevel.nasa.gov/data/tools/ipcc-ar6-projections-licensing-and-acknowledgements). Une nouvelle année d'ERA5 y arrive en été : l'import la trouve tout seul.

## D'une grille à un territoire

Les sources ne connaissent ni pays ni ville : elles donnent un chiffre par maille. Le chiffre d'un territoire est la moyenne des mailles qu'il couvre, selon la surface couverte. Un pays ajouté à la carte a donc son climat sans rien écrire.

- **Dernières limites.** Tout le passé est lu dans les dernières limites connues du territoire. Sinon, la France semblerait se refroidir de 8 °C quand la carte cesse de lui donner l'Algérie. Sur une carte ancienne, le contour dessiné peut donc être plus grand que le sol mesuré.
- **Un pays entier.** La France comprend la Guyane, et les États-Unis l'Alaska : la moyenne diffère de celle de la seule métropole.
- **Pluie.** Elle est moins sûre que la température : la Banque mondiale [conseille](https://climateknowledgeportal.worldbank.org/metadata) de comparer plusieurs sources. Une seule est importée.
- **Pluie projetée, en pour cent.** Dans un désert, une forte hausse ne fait que quelques millimètres : l'Arabie saoudite a + 52 %.
- **Villes.** Une maille fait jusqu'à 28 km de côté : deux villes voisines ont souvent le même chiffre, et l'effet du béton n'y est pas. Une ville n'a que la moyenne 1991-2020, et pas de projection du climat.
- **Mer.** Seuls les territoires à moins de 10 km environ de l'océan ont un chiffre : la moyenne de la mer le long de leurs côtes. La source ne donne rien là où le sol monte plus vite que la mer, comme en Finlande ou au sud de l'Alaska : ces lieux sont dans les problèmes de l'import. Là où cela ne touche qu'une partie des côtes, comme en Suède, la moyenne ne compte que le reste. La mer Caspienne est ignorée.
- **Pas une carte des inondations.** La montée de la mer ne dit pas quelles rues seront sous l'eau, et une forte pluie n'est pas une crue. Les inondations sont dans [`floods`](../floods/README.md).

## Ajouter une mesure

Le portail en a [plus de 70](https://worldbank.github.io/climateknowledgeportal/), comme la chaleur ressentie ou les nuits tropicales. Ajoutez une classe de quelques lignes dans `pipelines.py`, avec le code de la mesure. Le nom, les couleurs et la publication se changent ensuite dans l'administration.

Pour une autre source en grille, écrivez un fournisseur qui produit des `Layer`, et sa `Grid` si les mailles diffèrent.

## Sources écartées

| Source | Raison |
|---|---|
| [Open-Meteo](https://open-meteo.com/en/terms) | Service gratuit réservé à l'usage non commercial ; l'historique et le climat demandent un abonnement |
| [EM-DAT](https://doc.emdat.be/docs/legal/terms-of-use/) (catastrophes) | Usage commercial payant et rediffusion interdite |
| [Copernicus Climate Data Store](https://cds.climate.copernicus.eu/) | Demande un compte ; les mêmes chiffres d'ERA5 sont dans le portail |
