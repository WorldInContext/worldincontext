# Les transports

Combien de passagers et de marchandises voyagent, et si les trains sont à l'heure : par pays, par région, et pour chaque aéroport ou gare. Ce sont des historiques. Les positions et les retards en direct n'y sont pas.

```sh
python manage.py run_pipeline ourairports sncf-stations  # D'abord les lieux
python manage.py run_pipeline eurostat-airport-passengers eurostat-airport-passengers-regions  # etc.
```

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `eurostat-airport-passengers`, `eurostat-airport-freight` | Eurostat, [avia_paoc](https://ec.europa.eu/eurostat/databrowser/view/avia_paoc/default/table) et [avia_gooc](https://ec.europa.eu/eurostat/databrowser/view/avia_gooc/default/table) | CC BY 4.0 | Passagers, fret et courrier des aéroports, par pays d'Europe |
| `eurostat-port-passengers`, `eurostat-port-freight` | Eurostat, [mar_pa_aa](https://ec.europa.eu/eurostat/databrowser/view/mar_pa_aa/default/table) et [mar_go_aa](https://ec.europa.eu/eurostat/databrowser/view/mar_go_aa/default/table) | CC BY 4.0 | Passagers et marchandises des ports de mer, par pays d'Europe |
| Les mêmes, avec `-regions` | Eurostat, `tran_r_avpa_nm`, `tran_r_avgo_nm`, `tran_r_mapa_nm`, `tran_r_mago_nm` | CC BY 4.0 | Régions de France et Länder |
| `eurostat-airport-passengers-each`, `eurostat-airport-freight-each` | Eurostat, `avia_paoa` et `avia_gooa` | CC BY 4.0 | Chaque aéroport d'Europe |
| `sncf-ter-punctuality` | [SNCF, régularité mensuelle TER](https://ressources.data.sncf.com/explore/dataset/regularite-mensuelle-ter/) | ODbL 1.0 | Chaque région et chaque mois depuis 2013 |
| `sncf-tgv-punctuality` | [SNCF, régularité mensuelle TGV](https://ressources.data.sncf.com/explore/dataset/regularite-mensuelle-tgv-aqst/) | ODbL 1.0 | Chaque liaison et chaque mois depuis 2018, dans la fiche de la gare de départ |
| `sncf-station-passengers`, `sncf-station-passengers-each` | [SNCF, archive 2015-2024](https://ressources.data.sncf.com/explore/dataset/frequentation-gares-archive/) | ODbL 1.0 | Voyageurs des gares, par région et département, puis par gare |
| Les mêmes, avec `-2025` | [SNCF, fréquentation en gares](https://ressources.data.sncf.com/explore/dataset/frequentation-gares/) | ODbL 1.0 | La même chose depuis 2025 |

Aucun compte, aucune clé, aucun coût. Les gares elles-mêmes viennent de l'import `sncf-stations` : voir [les infrastructures](../infrastructures/README.md).

**ODbL.** Cette licence demande de citer la SNCF, ce que fait chaque fiche. Une base publiée qui reprend ces données, même corrigées ou mêlées à d'autres, doit être proposée sous la même licence.

L'API donne les chiffres d'un territoire comme les autres indicateurs, et ceux d'un aéroport ou d'une gare avec `/v1/infrastructures/{record}/figures`.

## À savoir

- **Gares : 2025 ne se compare pas.** La SNCF a changé sa façon de compter. Les deux fichiers restent deux sources, et la fiche d'une gare signale le changement.
- **Un voyage, deux gares.** Un voyageur compte là où il monte et là où il descend.
- **Gares fermées.** Environ 230 gares ont des voyageurs mais ne sont plus dans la liste de la SNCF, soit moins de 0,4 % des voyageurs. Elles n'ont pas de fiche ; le code postal les rattache à leur département. Monaco n'est pas en France : la gare est mise de côté.
- **TER : ni l'Île-de-France, ni la Corse.** La source ne les a pas. Un train est en retard s'il arrive à son terminus 5 minutes ou plus après l'heure. Un train supprimé ne compte pas : regardez aussi leur nombre dans la source avant de juger une région.
- **TER : anciennes régions.** La SNCF a gardé leurs noms après 2016. En 2016 et 2017, la région est la somme des anciennes, si elles y sont toutes. Depuis 2025, les lignes confiées à une filiale (Étoile d'Amiens, Loire Océan, Sud Azur) sont rajoutées à leur région.
- **TGV : pas de total.** Un même train compte dans plusieurs liaisons, et la source interdit d'en tirer un taux global. Le retard accepté dépend de la durée du trajet : 5, 10 ou 15 minutes. Paris Vaugirard est compté avec Montparnasse. Lille et Montpellier ont deux gares que la source ne sépare pas : elles ne sont que des destinations.
- **Régions d'Europe : seulement la France et l'Allemagne.** La carte n'a pas encore les contours des autres. L'Allemagne et la France sont comptées dans les limites de l'année.
- **Premières années écartées.** Certains pays ne comptaient pas tout : la France n'a de passagers aériens qu'à partir de 1997, l'Allemagne de 1998. Les années sont dans le fournisseur. Jusqu'en 2003, Eurostat juge les chiffres aériens peu sûrs : ils sont donnés comme estimés.
- **Fret aérien de la France.** Il passe de 1,7 à 2,4 millions de tonnes de 2013 à 2014. Un tel saut vient sans doute de la façon de compter.
- **Ports français en 2016.** La table par région ne donne que la moitié des marchandises : cette année est écartée.
- **Un pays n'est pas la somme de ses régions.** Un vol entre deux régions compte dans chacune d'elles, et une seule fois dans le pays.
- **Deux chiffres de passagers aériens.** Ceux d'ici sont comptés dans les aéroports. Ceux du [catalogue sans code](../../configured/catalogue/), de la Banque mondiale, sont comptés par les compagnies de chaque pays.

## Ajouter une source

1. Écrivez dans `providers/` un fournisseur qui donne des `PopulationRecord`. Chaque source a le sien : ce qui est propre à son format y reste.
2. Ajoutez un import dans `pipelines.py` : `CountryTraffic`, `RegionTraffic`, ou `PlaceTraffic` pour les chiffres d'une infrastructure.
