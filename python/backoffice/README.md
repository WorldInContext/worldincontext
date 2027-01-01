# Back-office de WorldInContext

Le projet Django du produit : il réunit les bibliothèques de `python/` dans une seule base PostgreSQL/PostGIS, que [l'API Rust](../../rust/worldincontext-api/) lit ensuite. Le client Flutter n'appelle jamais ce projet.

**Réglages de développement uniquement** : `settings.py` reprend ceux de [`python/dev`](../dev/README.md), avec une clé publique et un compte `admin` / `admin`.

## Lancer

Pour lancer tout le produit sans rien installer d'autre que Docker, voir [`docker`](../../docker/README.md). Sinon :

Il faut Python 3.12, GDAL et PostGIS ; voir [`python/dev`](../dev/README.md#bibliothèques-géographiques).

```sh
cd python/backoffice
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -c constraints.txt
(cd .. && docker compose up -d --wait postgres)
python manage.py migrate      # crée la base worldincontext et le compte admin / admin
python manage.py add_catalogue   # ajoute les sources livrées sans code
python manage.py add_translations   # ajoute les noms en anglais
python manage.py run_pipeline --all   # charge toutes les sources, dans le bon ordre
python manage.py runserver    # http://localhost:8000
python manage.py db_worker    # dans un autre terminal : exécute les imports demandés dans l'administration
python manage.py refresh_pipelines --every 5   # dans un troisième : actualise chaque source à son rythme
```

La base démarre vide. Le bouton **Load everything** de l'[administration](http://localhost:8000/admin/django_data_bridge/pipelinestate/) fait la même chose que `run_pipeline --all`, en tâche de fond.

## L'entrée de l'administration

[`accounts`](src/worldincontext/accounts/) fait passer la connexion par [django-allauth](https://docs.allauth.org/) :

- **Essais :** 5 échecs par compte et par adresse, et 50 par adresse, en 15 minutes, comme dans l'API. Les compteurs sont dans la base : ils valent pour tous les processus et survivent à un redémarrage. Ils sont séparés de ceux de l'API.
- **Double authentification :** un compte qui l'a [activée dans l'application](../../rust/rust-django-auth/README.md#double-authentification) donne aussi un code, ou un code de secours. Après 5 codes faux, il attend 15 minutes, d'où que viennent les essais. Les sessions déjà ouvertes sans code se ferment dès l'activation.
- **Usage unique :** un code de secours utilisé ici ne marche plus dans l'API, et inversement. Un code d'application ne sert qu'une fois ici, mais reste accepté par l'API pendant les quelques dizaines de secondes où il est valable.
- **Personnel seulement :** les autres comptes reçoivent la même réponse qu'avec un mauvais mot de passe.

**Téléphone et codes de secours perdus :** un autre administrateur supprime les lignes du compte dans [*Authenticators*](http://localhost:8000/admin/mfa/authenticator/). S'il n'y en a pas d'autre, depuis le serveur :

```sh
python manage.py shell -c "from allauth.mfa.models import Authenticator; Authenticator.objects.filter(user__username='admin').delete()"
```

Derrière un proxy, indiquez à allauth où lire l'adresse du client, avec [`ALLAUTH_TRUSTED_PROXY_COUNT`](https://docs.allauth.org/en/latest/common/rate_limits.html) : sinon, tous les visiteurs partagent la même limite.

## Garder les données à jour

- **Source vivante** (population, IGN, Wikidata, travaux) : redemandée tous les 7 ou 30 jours. Chaque import déclare son rythme avec `refresh_every`.
- **Édition fixe** (Natural Earth, Cliopatria, contours du BKG et du Census Bureau, population de l'ONU) : la nouvelle édition s'indique dans le code, et les bases existantes la chargent alors toutes seules.
- **Calcul** : refait après les sources dont il dépend, si quelque chose a changé.

Seul ce qui a changé est enregistré, et l'ancienne version est gardée. Le rythme de chaque source se change dans l'administration. Les échecs et les retards y sont signalés en haut de la liste. Voir [`django-data-bridge`](../django-data-bridge/README.md#lactualisation-automatique).

**Si une source reste en panne 3 jours**, un e-mail prévient les adresses de `ALERT_EMAIL`, séparées par des virgules, ou à défaut les superutilisateurs. Il dit ce qui échoue, ce qui vient d'une copie et ce qui n'est plus actualisé, puis ce qui remarche. Chaque import peut changer ce délai avec `alert_after`. Tant que [l'envoi d'e-mails](../../docker/README.md#envoyer-de-vrais-e-mails) n'est pas réglé, le message reste dans l'administration. Voir [`django-data-bridge`](../django-data-bridge/README.md#être-prévenu-dune-panne).

**Si un site ne répond pas**, déposez une copie de son fichier : dans l'administration, ouvrez l'import, puis **Add a copy**. Les données sont chargées, et l'application affiche « Copie du… » jusqu'à ce que le site réponde. Voir [`django-data-bridge`](../django-data-bridge/README.md#quand-la-source-ne-répond-pas).

**Un import de plusieurs heures** (votes des parlements) reprend où il s'est arrêté : les fichiers déjà reçus attendent dans `media/data-bridge-received`. L'archive complète d'une autre installation, déposée comme copie, évite aussi le premier chargement.

**Une base existante n'a jamais besoin d'être vidée.** Après une mise à jour du code, `migrate` puis `refresh_pipelines` suffisent.

`python manage.py demo` ajoute un petit jeu d'essai, utilisé par les tests de l'API : des contours dessinés à la main, dans la perspective `demo`, la population et les dirigeants de la France en 1980 et 2020, et des travaux inventés. Cette population vient de l'Insee et de la Banque mondiale.

## Les frontières

| Import | Source | Licence | Période utilisée |
|---|---|---|---|
| `natural-earth` | [Natural Earth](https://www.naturalearthdata.com/) 5.1.2, 1:50m | Domaine public | Depuis 2025 |
| `cliopatria` | [Cliopatria](https://github.com/Seshat-Global-History-Databank/cliopatria) 0.2.1 | CC BY 4.0 | De l'an 1 à 2024 |
| `ign-france` | [IGN, ADMIN EXPRESS](https://www.data.gouv.fr/datasets/admin-express/) | Licence Ouverte 2.0 | France depuis 2025 |
| `bkg-germany` | [BKG, VG-Hist](https://sgx.geodatenzentrum.de/web_public/gdz/dokumentation/deu/vg-hist.pdf) 2026 | CC BY 4.0 | RFA et RDA depuis le 7 octobre 1949, Allemagne depuis le 3 octobre 1990 |
| `census-united-states` | [Census Bureau, Cartographic Boundary Files](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.2025.html) 2025, 1:5 000 000 | Libre, en citant la source | États-Unis, Porto Rico, Guam, Samoa américaines, îles Mariannes du Nord et îles Vierges depuis 1990 |
| `border-corrections` | Contours de Cliopatria à d'autres dates, pour les États qu'elle oublie | CC BY 4.0 | Trois cas justifiés ; relancé après `cliopatria` |
| `reference-borders` | La mieux classée des sources ci-dessus | | Toute la période ; relancé après chaque import |
| `border-takeovers` | Calculé à partir des contours | | Toute la période ; relancé après chaque import |
| `wikidata-names` | [Wikidata](https://www.wikidata.org/) | CC0 | Partout où la fiche du territoire est connue |

Chaque source garde ses contours dans sa propre perspective, qui porte le code de l'import. La perspective `reference` montre, pour chaque territoire et chaque période, ceux de la source la mieux classée. La source officielle d'un pays passe d'abord, puis les sources mondiales. L'ordre se change dans l'administration, dans les règles de sources de `django-data-coverage` (domaine `borders`, sujet `territory`). Relancez ensuite `reference-borders`.

Les empires et alliances, qui recouvrent d'autres territoires, sont dans `reference-groups`. **Les licences de Cliopatria et du BKG obligent à les citer là où la carte est montrée** : la description de la perspective, que renvoie l'API, contient les crédits.

Pour ajouter une source, écrivez un fournisseur dans `src/worldincontext/providers/`, puis un import de quelques lignes dans `geography/borders/pipelines.py`. Il est déclaré tout seul :

- **source mondiale :** le fournisseur produit des `BorderRecord`, et l'import est un `BorderPipeline` qui dit pour quelle période l'utiliser (`since`, `until`) ;
- **source officielle d'un pays :** le fournisseur produit des `OfficialOutline`, et l'import est un `OfficialBorders`. Chaque contour porte le code ISO d'un pays actuel (`country`) ou la fiche Wikidata d'un État disparu (`wikidata`). Donnez à l'import `since`, le jour où la source prend le relais, si aucun événement réel n'a eu lieu ce jour-là. Importez d'abord une source mondiale, qui fait connaître ces territoires.

À savoir avant de se fier à la carte :

- **Dates à l'année près** dans Cliopatria. Pendant une année de changement, l'ancien contour et le nouveau sont tous deux possibles : `certainly_valid` est faux. Une source officielle datée au jour près remplace ces dates, mais pas celles des voisins : la Sarre rejoint la RFA le 1er janvier 1957, et ne quitte la France de Cliopatria qu'en 1958.
- **Contrôle de fait.** Cliopatria dessine qui contrôle un territoire, selon ses auteurs. Ainsi, le Viêt Nam du Sud est compris dans les États-Unis de 1967 à 1972, et la Roumanie dans l'URSS en 1945 et 1946.
- **Régimes.** Un État qui existe toujours reste un seul territoire quand son régime change : le Zaïre et la République démocratique du Congo, ou l'Iran des Pahlavi et l'Iran actuel. Seul le nom change avec le temps. Quand cette liste change, augmentez `revision` dans `HistoricalBorders` et `WikidataNames` : les bases existantes se mettent à jour, et les chiffres saisis à la main sur l'ancien territoire passent à l'État. Une correction faite à la main sur les frontières ou les noms de l'ancien territoire y reste, et l'import la liste dans ses problèmes. La liste est dans `providers/cliopatria.py` ; les États qui ont éclaté ou fusionné, comme la Tchécoslovaquie, restent à part. Cliopatria nomme parfois mal un contour : de 1947 à 1955, celui du « Qatar Protectorate » est l'Oman.
- **Corrections.** Un État membre de l'ONU ne doit ni manquer ni être dessiné dans un autre. Trois cas sont corrigés dans `geography/borders/corrections.py` : la Tchécoslovaquie (1969 à 1990, dans l'URSS), le Salvador (1979 à 1991, absent) et l'Irak (2006 à 2013, dans les États-Unis). Rien n'est dessiné à la main : l'État reprend le contour que Cliopatria lui donne juste avant ou après, et l'autre État est dessiné sans ces terres. La justification et sa source accompagnent chaque contour : la carte les affiche parmi ses sources. L'original reste dans la perspective `cliopatria`. Pour annuler une correction, mettez Cliopatria devant dans les règles de sources du territoire. Pour en ajouter une, ajoutez une `Correction` avec sa raison et une page qui la prouve.
- **Lacunes.** Une zone vide n'est pas documentée par la source. Les entités disparues avant l'an 1 sont listées dans les problèmes de l'import.
- **Voisins de sources différentes.** Leurs contours ne se touchent pas exactement : entre la France de l'IGN et ses voisins de Natural Earth, plus simplifiés, il reste de petits chevauchements et de petits vides. Les chevauchements vont de quelques centaines de km² avec Natural Earth à 2 000 km² autour de l'Allemagne et 14 000 km² entre les États-Unis et le Canada avec Cliopatria, plus grossier. Ils ne sont pas corrigés.
- **Rupture en 2025.** Au changement de source, les contours et le nombre de territoires changent (petits États et dépendances en plus) sans que le monde ait changé.
- **Allemagne.** Le BKG ne sépare la RFA et la RDA qu'à partir du 7 octobre 1949. Berlin-Ouest est dessiné avec la RFA et Berlin-Est avec la RDA. Les changements sont ceux du BKG : retour de la Sarre (1957), des zones administrées par la Belgique (1958), le Luxembourg (1959) et les Pays-Bas (1963), échanges entre la RFA et la RDA. Les réformes d'arrondissements ne comptent pas comme des changements.
- **États-Unis.** Le Census Bureau publie les mêmes États et territoires dans chaque édition depuis 1990 ; seul le dessin des côtes change. L'édition la plus récente sert donc pour toute la période. Aucune source officielle de contours n'a été trouvée avant 1990. La part américaine des Grands Lacs n'est pas dessinée.
- **Noms.** Avant 2025, les noms français viennent de Wikidata. Cliopatria relie parfois un État à une mauvaise fiche, comme le Danemark à celle du roi Christophe II. Un nom n'est donc repris que si deux sources donnent la même fiche, ou si Wikidata la connaît aussi sous le nom anglais du territoire. Les autres restent sans nom français et sont listés dans les problèmes de l'import.

### Régions, départements et leurs équivalents

Chaque niveau a sa perspective, commune à tous les pays : `reference-level-1` et `reference-level-2`. Ces imports passent après les frontières :

| Import | Source | Licence | Niveau 1 | Niveau 2 |
|---|---|---|---|---|
| `ign-france-divisions` | IGN, [ADMIN EXPRESS](https://www.data.gouv.fr/datasets/admin-express/) et Parcellaire Express ; changements datés par l'[API de l'Insee](https://api.insee.fr/metadonnees/geo/departements) | Licence Ouverte 2.0 | Régions depuis 1982 | Départements depuis 1943 |
| `bkg-germany-divisions` | [BKG, VG-Hist](https://sgx.geodatenzentrum.de/web_public/gdz/dokumentation/deu/vg-hist.pdf) 2026 | CC BY 4.0 | Länder, et Bezirke de RDA, depuis mai 1945 | Kreise depuis mai 1945 |
| `census-united-states-divisions` | [Census Bureau, Cartographic Boundary Files](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.2025.html) de 1990 à 2025, et sa [liste des changements](https://www.census.gov/programs-surveys/geography/technical-documentation/county-changes.html) | Libre, en citant la source | États et territoires depuis 1990 | Comtés et équivalents depuis 1990 |

Chaque lieu porte son code officiel, avec sa période de validité : `insee-region`, `insee-departement`, `de-ags` (depuis 1953, et depuis la réunification à l'Est) et `us-fips`. Il est relié par `part-of` à la région ou au Land qui le contient, sinon au pays. Une même terre à deux niveaux, comme Berlin ou la Martinique, fait deux territoires. Porto Rico et les autres territoires américains gardent leur fiche de pays. Les fusions et scissions sont calculées à chaque niveau.

- **France.** Les limites d'hier sont celles d'aujourd'hui, où chaque commune passée d'un département à l'autre est rendue au premier. L'ancienne Seine est refaite avec ses 81 communes. Quelques échanges de parties de communes ne sont pas dessinés. Les départements d'Algérie et Saint-Pierre-et-Miquelon (département de 1976 à 1985) manquent.
- **Allemagne.** Les limites sont simplifiées à 200 m près, ensemble : deux voisins gardent la même limite. Pour les mois qui suivent mai 1945, le BKG range déjà les Kreise dans les Länder créés ensuite.
- **États-Unis.** Chaque édition redessine les côtes et les limites. Un comté ne change donc que les jours donnés par le Census Bureau, et garde sinon l'édition la plus récente. Les annexions par les villes indépendantes de Virginie, invisibles à cette échelle, sont ignorées. Les comtés de Porto Rico commencent en 2000.

`ign-france-divisions` importe aussi les collectivités qui ne sont pas un département mais couvrent son sol : la Métropole de Lyon (depuis 2015) et la Collectivité européenne d'Alsace (depuis 2021), à laquelle le Bas-Rhin et le Haut-Rhin sont reliés. Elles ont leur propre perspective, `reference-authorities`, et leur code `insee-collectivite` (`69M`, `6AE`).

### Communes, Gemeinden et villes

Le niveau 3, `reference-level-3`, a trop de contours pour une seule carte : elle se demande pour un seul département, Kreis ou État à la fois (`Perspective.by_parent`). Ces imports passent après ceux du niveau 2 :

| Import | Source | Licence | Contenu | Durée |
|---|---|---|---|---|
| `ign-france-communes` | IGN, ADMIN EXPRESS et Parcellaire Express ; changements datés par l'[API de l'Insee](https://api.insee.fr/metadonnees/geo/communes) | Licence Ouverte 2.0 | 37 600 communes depuis 1943 | 4 min |
| `bkg-germany-gemeinden` | [BKG, VG250](https://gdz.bkg.bund.de/index.php/default/open-data/verwaltungsgebiete-1-250-000-ebenen-stand-01-01-vg250-ebenen-01-01.html) ; changements datés par [Destatis](https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/Namens-Grenz-Aenderung/namens-grenz-aenderung.html) | CC BY 4.0 et Datenlizenz Deutschland 2.0 | 15 000 Gemeinden depuis 1998 | 9 min |
| `census-united-states-places` | [Census Bureau, Cartographic Boundary Files](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html) de 1990, 2000, 2010, 2020 et 2025 | Libre, en citant la source | 34 000 villes et lieux statistiques depuis 1990 | 12 min |

Les codes sont `insee-commune` (5 caractères), `de-ags` (8 chiffres) et `us-fips` (7 chiffres). Une commune qui change de département ou de code reste le même territoire.

Personne ne publie les contours d'hier avec leurs dates. L'import part des contours d'aujourd'hui et défait les changements un par un, du plus récent au plus ancien :

- **France.** Une commune disparue retrouve son contour s'il existe encore, comme commune déléguée ou dans le cadastre. Sinon, son sol reste dans celle qui l'a absorbée : 603 communes sont ainsi listées dans les problèmes de l'import. Quand une commune est créée sans que l'Insee en modifie une autre ce jour-là, rien ne dit à qui était son sol : il manque avant cette date (environ 0,2 % du pays en 1985). Les échanges de parties de communes ne sont pas dessinés.
- **Allemagne.** Entre deux éditions du BKG, une Gemeinde agrandie prend le contour de celles qui la composent. Les échanges de moins de 5 % de la surface sont ignorés. La liste de Destatis commence en 1998.
- **États-Unis.** Les villes annexent souvent du sol, sans liste nationale des dates : un contour vaut du jour de son édition à celui de la suivante. En 2010, seul Porto Rico est publié parmi les territoires. Beaucoup de terres n'appartiennent à aucune ville : les vides sont normaux.

Pour ajouter un pays, écrivez un fournisseur qui produit ses `BorderRecord` avec `division_records`, puis un import `Divisions` (ou `Cities` pour les villes) dans `geography/borders/pipelines.py`. Le fournisseur désigne le pays par `KnownTerritory`, et choisit pour chaque lieu un niveau de `geography/borders/setup.py`.

### Noms et autres sources

`wikidata-names` passe après les sources mondiales dans un chargement complet, puis tous les 30 jours. Après un import de frontières lancé seul, relancez-le : il ne les suit pas tout seul, car Wikidata peut refuser de répondre. L'import respecte les attentes que demande Wikimedia. Pour un usage régulier, présentez-vous avec `DATA_BRIDGE_WIKIDATA_USER_AGENT`, par exemple `MonSite/1.0 (contact@example.org)` : les clients anonymes sont plus limités.

`wikidata-items` trouve l'identifiant Wikidata (QID) des régions, des départements et des communes, et de leurs équivalents en Allemagne et aux États-Unis, par leur code officiel (Insee, AGS, FIPS), jamais par leur nom. L'application en tire les liens vers Wikidata et Wikipédia. Un code que Wikidata donne à plusieurs fiches est listé dans les problèmes, sans choisir. Ces QID ont leurs propres systèmes de codes, un par niveau (`wikidata-region`, `wikidata-division` et `wikidata-place`), car une même fiche peut valoir pour deux niveaux : Paris est une commune et un département. Ils sont à part : les autres imports interrogent Wikidata sur chaque code `wikidata`, et il y a des dizaines de milliers de communes.

[CShapes 2.0](https://icr.ethz.ch/data/cshapes/), plus précis depuis 1886, interdit l'usage commercial : il n'est pas utilisé.

## Les drapeaux et les blasons

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `wikidata-emblems` | [Wikidata](https://www.wikidata.org/) | CC0 | Quel drapeau et quel blason, et quand |
| `commons-emblem-images` | [Wikimedia Commons](https://commons.wikimedia.org/) | Une par image | Une petite image, son auteur et sa licence |

Les drapeaux couvrent les pays et États disparus, les régions, les départements, les villes et leurs équivalents. Les blasons s'arrêtent aux départements : plus de 30 000 communes en ont un.

- **Licences.** Commons n'accepte que des images dont l'usage commercial est permis, mais la plupart demandent de citer l'auteur, et CC BY-SA de partager une image modifiée sous la même licence. L'API donne ce crédit avec chaque image. Une image sans licence libre connue n'est pas importée, et une image retirée de Commons est supprimée. Un symbole officiel peut aussi être protégé par d'autres lois (`restrictions`), surtout pour en faire une marque.
- **Officiel ou non.** Wikidata le dit rarement. Un drapeau est marqué non officiel quand le nom de son fichier le dit : « proposition », « non-officiel », « culturel »… C'est le cas de nombreux départements français. L'absence de cette marque ne prouve rien.
- **Dates.** Un drapeau sans dates reste possible toute la vie du territoire, et l'application le dit. Quand le régime d'un pays a sa propre fiche, comme le Zaïre, son drapeau s'arrête avec lui. Une date au siècle près n'est pas utilisée. Un drapeau daté suffit à ouvrir la fiche d'un territoire sans chiffre, comme la France de 1900 ; un drapeau sans dates, non.
- **Erreurs.** Wikidata est écrite par des bénévoles : un drapeau faux se retire dans l'administration, et l'import ne le remet pas.
- **Durée.** Wikimedia limite le débit. `commons-emblem-images` télécharge pendant 30 minutes au plus, les drapeaux d'abord, puis continue le lendemain. Pour tout avoir plus vite, présentez-vous avec `DATA_BRIDGE_WIKIDATA_USER_AGENT` et relancez l'import. Les images déjà là ne sont pas redemandées.

## La population

| Import | Source | Conditions | Contenu | Rôle |
|---|---|---|---|---|
| `insee-population` | [BDM de l'Insee](https://www.insee.fr/fr/information/2862759), séries 001641586 et 000067670 | Sans compte ni clé, 30 requêtes par minute ; [réutilisation libre](https://www.insee.fr/fr/information/2381855) en citant la source | France depuis 1982 et métropole depuis 1946, au 1er janvier | Officielle pour la France |
| `destatis-population` | [Rapport annuel de Destatis](https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Bevoelkerung/Bevoelkerungsstand/_inhalt.html), tableau 12411-01 | Sans compte, contrairement à son API ; [réutilisation libre](https://www.destatis.de/DE/Service/Impressum/copyright-allgemein.html) en citant la source | Allemagne depuis 1951 ; Allemagne de l'Ouest et de l'Est de 1951 à 1990, au 1er janvier | Officielle pour l'Allemagne et les deux États d'avant 1990 |
| `census-population` | [Census Bureau](https://www.census.gov/programs-surveys/popest.html), estimations | Sans clé, contrairement à son API ; domaine public | États-Unis depuis 1900, au 1er juillet | Officielle pour les États-Unis |
| `world-bank-population` | [Banque mondiale](https://data.worldbank.org/indicator/SP.POP.TOTL), SP.POP.TOTL | Sans compte ni clé ; CC BY 4.0 | Tous les pays depuis 1960, au milieu de l'année | Vérification ; référence là où aucune source officielle n'est importée |
| `un-population` | [ONU](https://population.un.org/wpp/), World Population Prospects 2024 | Sans compte ni clé ; CC BY 3.0 IGO | 237 pays et territoires depuis 1950, au 1er juillet ; projections pour 2024 et 2025 | Vérification ; référence là où aucune autre source n'a de chiffre, comme à Taïwan, ou avant 1960 dans la plupart des pays |

### Régions, départements, Länder, Kreise, États et comtés

| Import | Source | Conditions | Contenu |
|---|---|---|---|
| `insee-divisions-population` | [BDM de l'Insee](https://www.insee.fr/fr/information/2862759), estimations de population par région et département | Comme `insee-population` | Départements depuis 1975 (outre-mer depuis 1990, Mayotte depuis 2014), régions depuis 1983, au 1er janvier |
| `destatis-divisions-population` | [Répertoire des communes de Destatis](https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/_inhalt.html), une édition par an | Comme `destatis-population` | Länder et Kreise chaque année depuis 1975, et en 1953, 1956, 1961 et 1970 ; à l'Est depuis fin 1990 |
| `census-divisions-population` | [Census Bureau](https://www.census.gov/programs-surveys/popest.html), estimations | Comme `census-population` | États et comtés depuis 1990, Porto Rico et ses municipalités depuis 2000, au 1er juillet |

Chacune est la source officielle des territoires qu'elle décrit. Elle passe après l'import des contours de son pays, qui donne les codes.

- **Le code du jour.** Un code change parfois de titulaire : le 78 est la Seine-et-Oise jusqu'en 1967, puis les Yvelines. Le territoire est donc cherché par son code le jour du chiffre. Un chiffre pour un territoire qui n'existait pas encore, comme le Grand Est en 2010, est mis de côté et listé dans les problèmes de l'import.
- **Sommes.** Trois niveaux sont additionnés, toujours à l'intérieur d'une même source : les anciennes régions françaises (somme de leurs départements), les Länder et les Kreise (somme de leurs communes), les États américains de 1990 à 1999 et de 2010 à 2019 (somme de leurs comtés). Si une partie manque, la somme n'est pas faite : c'est le cas de la Rhénanie-du-Nord-Westphalie et de cinq de ses Kreise fin 2016.
- **Recensements allemands.** Le répertoire n'est jamais révisé, contrairement au rapport annuel. De fin 2011 à fin 2023, la somme des Länder dépasse donc parfois le chiffre du pays, de 1,9 % au plus. La fiche dit de quel recensement part chaque série.
- **Connecticut.** Le Census Bureau a remplacé ses comtés par neuf régions en 2022. Les chiffres de 2020 et 2021 des anciens comtés viennent de l'édition 2021.
- **Lacunes.** Aucun chiffre n'est importé pour les Kreise et les Bezirke de RDA, ni pour Berlin-Ouest et la Sarre avant 1961.

Pour ajouter un pays, écrivez un fournisseur qui produit des `FigureRecord` avec le code de chaque territoire, puis un import `DivisionPopulation` de quelques lignes. Si la source donne aux lieux leur code actuel même dans le passé, ajoutez `has_present_codes = True`.

### Communes, Gemeinden et villes

| Import | Source | Conditions | Contenu |
|---|---|---|---|
| `insee-communes-population` | [Insee, populations municipales](https://catalogue-donnees.insee.fr/fr/catalogue/recherche/DS_POPULATIONS_HISTORIQUES), par l'API Melodi | Sans compte ni clé ; Licence Ouverte 2.0 | Communes aux recensements de 1968, 1975, 1982, 1990 et 1999, puis chaque 1er janvier depuis 2006 |
| `destatis-gemeinden-population` | Le même répertoire que `destatis-divisions-population` | Comme `destatis-population` | Gemeinden chaque année depuis fin 1998 |
| `census-places-population` | [Census Bureau](https://www.census.gov/programs-surveys/popest.html), estimations | Comme `census-population` | Villes constituées depuis 1990, au 1er juillet |

Ces imports suivent les mêmes règles que ceux des régions, et passent après les contours des villes. Ils sont volumineux : 1,9 million de chiffres, un quart d'heure de chargement et environ 1,8 Go dans la base.

- **Limites d'aujourd'hui en France.** L'Insee compte tout le passé dans les limites actuelles : en 1968, le chiffre d'une commune nouvelle comprend celles qu'elle a réunies depuis. Il n'est donc enregistré que si la commune avait déjà ses limites actuelles ce jour-là. Environ 1 800 communes n'ont ainsi pas de chiffre avant leur dernière fusion ou séparation, ni celles qui ont disparu. Pour une autre source qui compte de cette façon, indiquez la carte avec `counted_within_present`.
- **Limites de la décennie aux États-Unis.** Le Census Bureau compte chaque décennie dans les limites de sa dernière année, et ne publie pas les dates des annexions. Le contour affiché peut donc être un peu plus petit que la ville comptée.
- **Années 1990 aux États-Unis.** Aucune estimation des villes n'a été corrigée après le recensement de 2000, contrairement à celles des comtés. La fiche le dit.
- **Sans chiffre.** Les lieux statistiques américains (CDP) n'ont pas d'estimation annuelle, et les villes de Porto Rico non plus.
- **Zéro habitant.** C'est un vrai chiffre pour les forêts allemandes hors de toute commune. L'Insee ne donne rien pour les six villages détruits en 1916, qui n'ont donc pas de chiffre.
- **Ce qui manque.** `missing-data` ne regarde pas les villes : la liste aurait des dizaines de milliers de lignes, presque toutes pour les raisons ci-dessus.

### Les pays

Un pays est retrouvé par son code ISO 3166-1 alpha-3, ou par sa fiche Wikidata s'il n'existe plus : importez d'abord les frontières. Pour ajouter la source officielle d'un autre pays, écrivez un fournisseur qui produit des `FigureRecord`, puis un import de quelques lignes avec `official_for` dans `society/population/pipelines.py`.

À savoir :

- **Pays d'aujourd'hui.** Les chiffres vont au pays actuel. Ceux d'avant son apparition sur la carte, comme l'Allemagne avant la réunification, sont enregistrés mais ne s'ouvrent pas.
- **Allemagne.** Destatis compte au 31 décembre à minuit : le chiffre est enregistré au 1er janvier suivant, comme le fait Eurostat. Avant la réunification, l'Ouest et l'Est ont chacun leur fiche, avec leur partie de Berlin. Les recensements de 2011 et 2022 ont corrigé les chiffres sans réviser les années précédentes, d'où deux baisses apparentes.
- **États-Unis.** Porto Rico et les autres territoires ne sont jamais comptés avec le pays. L'Alaska et Hawaï le sont depuis 1950. De 1940 à 1979, les chiffres comprennent les forces armées à l'étranger. Chaque périmètre a sa propre série, et la fiche l'indique.
- **Mise à jour.** Les imports allemand et américain cherchent eux-mêmes la dernière édition. Si un fichier change de forme, ils le signalent au lieu de deviner.
- **Trous avant 2025.** Quelques territoires de la carte historique ne sont pas rattachés à un pays actuel : leur fiche ne s'ouvre pas.
- **Année en cours.** L'Insee publie avant la Banque mondiale. L'application s'ouvre donc à la dernière date où la plupart des pays ont un chiffre ; après elle, la fiche d'un pays montre son dernier chiffre et dit qu'il est plus ancien.
- **Mis de côté.** Les groupes de pays de la Banque mondiale (« Monde », « Zone euro ») et les pays sans code ISO sur la carte, comme les départements d'outre-mer, que l'ONU compte à part, sont listés dans les problèmes de l'import.
- **Vérification.** Après chaque import, les chiffres officiels sont comparés à ceux de la Banque mondiale, et tout écart de plus de 1 % est signalé dans l'administration. Pour la France (depuis 2014) et l'Allemagne (depuis 1991), c'est la moyenne de deux 1er janvier qui est comparée, comme la Banque mondiale la calcule ; pour les États-Unis, le chiffre du 1er juillet (depuis 1980). Le reste est « non comparable » : la métropole seule, les années où la population comptée diffère ou n'est pas documentée. Les équivalences et leurs sources sont dans `society/population/comparable.py`.
- **Croisement des sources.** Pour chaque pays et chaque date, la première source qui a un chiffre est la référence : l'officielle, puis la Banque mondiale, puis l'ONU. Les autres restent visibles à côté, chacune avec son nom. Rien n'est additionné ni calculé à partir de plusieurs sources.
- **Toute l'année.** Un chiffre donné pour un seul jour, comme celui du 1er janvier, reste valable jusqu'au suivant, un an au plus. L'API le signale (`is_earlier`) et l'application affiche sa date.
- **Ce qui manque.** Après chaque import, `missing-data` liste dans l'administration (« Coverage gaps ») les territoires de la carte sans aucun chiffre depuis 1950, ou 1975 pour les parties d'un pays, pour les trous d'un an ou plus.
- **Une vérification, pas une preuve.** La Banque mondiale reprend souvent les chiffres officiels : un accord montre que l'import est juste, pas que deux comptages indépendants concordent.
- **Date de publication.** C'est celle de la dernière mise à jour de la source quand le chiffre a été importé. Le Census Bureau ne la donne pas.

## L'avancement

Après chaque import, `progress` compte ce qui est enregistré pour chaque pays, sujet par sujet, et jusqu'à quelle date. Tout le monde le voit dans l'application. Un nouveau domaine s'y ajoute avec un module `topics.py` : voir [`progress`](src/worldincontext/progress/README.md).

## La recherche

Après chaque import, `search` relève tous les noms que l'application peut trouver, dans une seule table. Un nouveau type de résultat s'y ajoute avec un module `search.py` : voir [`search`](src/worldincontext/search/README.md).

## Le climat

Température, pluie, humidité, vent, chaleur, gel et sécheresse depuis 1950, projections du climat et montée de la mer : voir [`climate`](src/worldincontext/nature/climate/README.md).

Territoire que couvrirait une crue ou une submersion rare, et ses projections : voir [`floods`](src/worldincontext/nature/floods/README.md).

## L'économie

| Import | Source | Conditions | Contenu |
|---|---|---|---|
| `world-bank-gdp` | [Banque mondiale](https://data.worldbank.org/indicator/NY.GDP.MKTP.CD), NY.GDP.MKTP.CD | Sans compte ni clé ; CC BY 4.0 | Produit intérieur brut de presque tous les pays depuis 1960, en dollars courants |

- **Dollars courants.** Chaque année est convertie au taux de change de l'année, sans retirer la hausse des prix. Un pays peut donc reculer parce que sa monnaie baisse, sans produire moins.
- **Un total, pas un niveau de vie.** Un pays très peuplé a un PIB élevé même si chacun y gagne peu.
- **Pays d'aujourd'hui.** Comme pour la population, la Banque mondiale suit les pays actuels. La Russie n'a de chiffre qu'à partir de 1988, et l'URSS n'en a pas.

Pour ajouter une série de la Banque mondiale, écrivez un fournisseur de quelques lignes dans `providers/world_bank.py` et un import dans `economy/gdp/pipelines.py`.

## Les liens entre pays

Alliances, sanctions, aide, commerce, armes, migrants et réfugiés : voir [`links`](src/worldincontext/links/README.md). Les propriétaires des médias en sont aussi : voir [`links/media`](src/worldincontext/links/media/README.md). Les propriétaires et les gestionnaires des monuments aussi : voir [`links/monuments`](src/worldincontext/links/monuments/README.md). Les plus grosses fortunes et leurs sociétés aussi : voir [`fortunes`](src/worldincontext/economy/fortunes/README.md).

## Les infrastructures

Routes, voies ferrées, gares, ports, aéroports, centrales électriques et câbles sous-marins : voir [`infrastructures`](src/worldincontext/networks/infrastructures/README.md).

## Les transports

Passagers et marchandises des aéroports et des ports d'Europe, voyageurs des gares et ponctualité des trains en France : voir [`transport`](src/worldincontext/networks/transport/README.md).

## La société, les ressources et l'environnement

Soixante-treize indicateurs par pays, dont l'espérance de vie, sont livrés sans code, dans [`configured/catalogue`](src/worldincontext/configured/catalogue/) :

| Thème | Indicateurs |
|---|---|
| Population | enfants par femme, population des villes, habitants de 65 ans ou plus |
| Économie et niveau de vie | développement humain (IDH), extrême pauvreté, inégalités de revenu (indice de Gini), part du revenu des 10 % les plus riches, utilisateurs d'Internet |
| Emploi | chômage, chômage des jeunes, personnes qui ont un emploi, femmes qui travaillent ou cherchent un emploi, emplois dans l'agriculture, l'industrie et les services, âge de sortie du travail des hommes et des femmes |
| Éducation | adultes qui savent lire et écrire, niveau des élèves en mathématiques (PISA), niveau des élèves en lecture (PISA), adultes ayant fini le lycée, inscrits dans le supérieur, enfants qui finissent l'école primaire |
| Santé | espérance de vie, mortalité des enfants, mortalité des mères, médecins, lits d'hôpital, dépenses de santé, sous-alimentation, adultes en surpoids, adultes qui fument, suicides |
| Sécurité | homicides, stabilité politique, morts sur la route |
| Libertés et institutions | démocratie électorale, liberté d'expression, libertés civiles, lutte contre la corruption, état de droit, libertés et participation des citoyens, femmes au parlement |
| Énergie et mines | énergie consommée par habitant, électricité consommée par habitant, accès à l'électricité, électricité renouvelable, électricité nucléaire, électricité du charbon, du gaz et du pétrole, dépendance énergétique, revenus des mines, revenus du pétrole |
| Agriculture et eau | terres agricoles, place de l'agriculture dans l'économie, rendement des céréales, production de céréales, eau douce disponible par habitant, pression sur l'eau douce, accès à l'eau potable, accès à des toilettes |
| Environnement | CO₂ émis par habitant, CO₂ émis par le pays, gaz à effet de serre par habitant, particules fines dans l'air, forêts, espaces protégés |
| Tourisme | touristes venus de l'étranger |
| Transports et réseaux | qualité des infrastructures de transport, longueur des voies ferrées, voyages en train, passagers aériens, trafic des ports de conteneurs, Internet fixe à haut débit |

`python manage.py add_catalogue` les ajoute à une base, prêts à importer avec les autres. Docker le fait à chaque démarrage. Une source déjà là n'est jamais modifiée ; `add_catalogue --replace world-bank-literacy` la reprend du catalogue, par exemple si son adresse a changé.

- **Sources.** La Banque mondiale (CC BY 4.0), qui reprend l'OIT, l'Unesco, l'OMS, la FAO, l'Agence internationale de l'énergie ou l'ONUDC. Our World in Data pour l'IDH (PNUD, CC BY 3.0 IGO), la démocratie et les libertés (V-Dem, CC BY-SA 4.0 : une copie modifiée se partage sous la même licence) et PISA (OCDE, à citer).
- **Âge de sortie du travail.** Il vient de l'OCDE (CC BY 4.0), pour une cinquantaine de pays, dont un seul en Afrique. C'est l'âge où l'on cesse de travailler et d'en chercher, pas celui de la première pension ni l'âge légal. Aucune source trouvée ne le donne par secteur.
- **Des avis, pas des mesures.** Les notes de démocratie, de libertés, de corruption et de stabilité viennent d'experts et d'enquêtes. L'application le dit.
- **Dates.** Beaucoup de séries s'arrêtent un à six ans avant aujourd'hui. Une enquête n'a pas lieu tous les ans : entre deux années d'enquête, la carte reste grise.
- **Criminalité.** Seuls les homicides sont comparés : pour les vols ou les agressions, tout dépend des plaintes et des lois de chaque pays.
- **Trous.** `missing-data` ne les cherche pas pour ces indicateurs : il y en aurait dix mille, que ces sources ne combleront pas (`is_expected_everywhere`).
- **Budgets, dette et impôts** ne sont pas ici. Les séismes, les médias et la culture non plus.

Pour en ajouter une à la même source, copiez une entrée de `indicators` : ses `words` remplacent les mots entre accolades de `source`. Pour une autre API simple, ajoutez un fichier. Une source qui demande plus que cela a son propre fournisseur en Python.

### La criminalité et le chômage dans les régions

| Import | Source | Conditions | Contenu |
|---|---|---|---|
| `ssmsi-*` | [Ministère de l'Intérieur (SSMSI)](https://www.data.gouv.fr/datasets/bases-statistiques-communale-departementale-et-regionale-de-la-delinquance-enregistree-par-la-police-et-la-gendarmerie-nationales) | Licence Ouverte 2.0 | Régions et départements de France depuis 2016 : homicides, vols avec violence, cambriolages, vols de véhicules, violences, escroqueries |
| `eurostat-robberies`, `-burglaries`, `-vehicle-thefts` | [Eurostat, crim_gen_reg](https://ec.europa.eu/eurostat/databrowser/view/crim_gen_reg/default/table) | CC BY 4.0 | Une trentaine de pays d'Europe depuis 2008 |
| `eurostat-*-germany` | La même, et [lfst_r_lfu3rt](https://ec.europa.eu/eurostat/databrowser/view/lfst_r_lfu3rt/default/table) | CC BY 4.0 | Länder et Kreise d'Allemagne depuis 2012, sans 2020 à 2022 ; chômage des Länder depuis 1999 |
| `insee-unemployment-divisions` | [Insee, BDM](https://bdm.insee.fr/series/sdmx/data/TAUX-CHOMAGE) | Réutilisation libre | Chômage des régions et départements de France, par trimestre depuis 1982 |
| `cdc-homicides` | [CDC](https://data.cdc.gov/d/psx4-wq38) | Domaine public | Homicides des États et comtés des États-Unis depuis 2019 |
| `bls-unemployment` | [BLS](https://www.bls.gov/lau/) | Domaine public ; 25 requêtes par jour et par adresse, l'import en fait 6 | Chômage des États des États-Unis, par mois depuis 2007 |

- **Ce que la police sait.** Ces chiffres comptent les faits enregistrés, pas tous les faits : une hausse peut venir de plaintes plus nombreuses.
- **Une région est la somme de ses départements**, rapportée à ses habitants. Les trafics et l'usage de stupéfiants ne sont pas importés : ils mesurent surtout l'activité de la police.
- **Pour 100 000 habitants**, cambriolages compris. Un lieu très visité, comme Paris, a donc un taux élevé.
- **Pas les mêmes définitions.** Les homicides et le chômage d'un pays viennent de l'ONU et de l'OIT ; ceux de ses régions, de son administration ou d'Eurostat. Ne comparez pas une région à un pays au dixième près.
- **Les violences et les escroqueries** n'existent que pour la France : les autres pays ne comptent pas pareil.
- **Comtés américains.** Quand il y a de 1 à 9 morts, le CDC ne donne qu'une estimation, ou rien. Leur chômage manque : le demander au BLS prendrait des centaines de requêtes.
- **Codes allemands.** `providers/german_nuts.csv` relie les codes européens aux codes officiels, d'après le BKG (VG250, 2026).

Pour ajouter une source, écrivez un fournisseur qui donne des `FigureRecord` avec un taux, puis un import dans `society/safety/pipelines.py`.

### Le tourisme

| Import | Source | Conditions | Contenu |
|---|---|---|---|
| `world-bank-tourist-arrivals` | [Banque mondiale](https://data.worldbank.org/indicator/ST.INT.ARVL), d'après l'ONU Tourisme | CC BY 4.0 | Touristes venus de l'étranger, par pays, de 1995 à 2020 |
| `world-bank-tourist-spending`, `-spending-gdp` | [Banque mondiale](https://data.worldbank.org/indicator/BX.GSR.TRVL.ZS), d'après la balance des paiements du FMI | CC BY 4.0 | Dépenses des visiteurs étrangers, en dollars et en part du PIB, jusqu'à 2025 |
| `insee-hotel-nights`, `-divisions`, `insee-campsite-nights-divisions` | [Insee](https://catalogue-donnees.insee.fr/fr/catalogue/recherche/DS_TOUR_FREQ), par l'API Melodi | Sans compte ni clé ; Licence Ouverte 2.0 | Nuits à l'hôtel depuis 2011 et au camping depuis 2019 : régions et départements de France |
| `eurostat-hotel-nights`, `eurostat-campsite-nights`, et `-germany` | [Eurostat, tour_occ_nin2](https://ec.europa.eu/eurostat/databrowser/view/tour_occ_nin2/default/table) | CC BY 4.0 | Une trentaine de pays d'Europe depuis 1990, Länder d'Allemagne |
| `ine-tourist-arrivals` | [INE](https://www.ine.es/jaxiT3/Tabla.htm?t=10822), par son API | Sans compte ni clé ; CC BY 4.0 | Touristes venus de l'étranger en Espagne, depuis 2016 |
| `statcan-tourist-arrivals` | [Statistique Canada, tableau 24-10-0053](https://www150.statcan.gc.ca/t1/tbl1/fr/tv.action?pid=2410005301), par son API | Sans compte ni clé ; [licence ouverte de Statistique Canada](https://www.statcan.gc.ca/en/terms-conditions/open-licence) | Touristes venus de l'étranger au Canada, depuis 1972 |
| `french-museum-visits`, `-each` | [Ministère de la Culture](https://www.data.gouv.fr/organizations/ministere-de-la-culture/) | Sans compte ni clé ; Licence Ouverte 2.0 | Visites des « musées de France » de 2014 à 2024 : chaque musée, départements, régions |
| `french-national-monument-visits` | [Ministère de la Culture](https://www.data.gouv.fr/datasets/frequentation-des-monuments-nationaux) | Sans compte ni clé ; Licence Ouverte 2.0 | Visites de 93 monuments nationaux, de 2019 à 2022 |
| `wikidata-monument-visits` | [Wikidata](https://www.wikidata.org/wiki/Property:P1174) | CC0 1.0 | Visites d'une soixantaine d'autres monuments de France, certaines années |
| `nps-park-visits-each` | [National Park Service](https://irma.nps.gov/DataStore/Reference/Profile/2317666) | Sans compte ni clé ; CC0 1.0 | Visites de chaque parc national des États-Unis, de 1979 à 2025 |

- **Le pays d'abord.** L'administration d'un pays passe avant une source neutre, comme Eurostat ou la Banque mondiale, qui complète le reste. Destatis demande un compte pour son API : les Länder viennent donc d'Eurostat.
- **Par habitant.** Les nuits sont divisées par les habitants du lieu, avec la population de la même source : un département se compare ainsi à un pays.
- **Arrivées arrêtées en 2020.** La Banque mondiale n'actualise plus cette série. L'Espagne et le Canada continuent avec leur institut. L'Australie a aussi une API, mais le site de son institut (ABS) était fermé fin 2026 : à reprendre. Les dépenses, elles, sont à jour.
- **Campings.** L'Insee ne les interroge que d'avril à septembre, et pas outre-mer. Eurostat compte toute l'année : le chiffre de la France vient de là.
- **Lieux visités.** Les musées, les monuments et les parcs sont importés avant leurs visites, par `french-museums`, `french-national-monuments`, `wikidata-monuments` et `nps-parks` : voir [les infrastructures](src/worldincontext/networks/infrastructures/README.md). Un musée fermé une année n'a pas de chiffre, et manque dans le total de sa région.
- **Monuments.** L'État ne publie que les visites de ses propres monuments, sans position : `providers/french_monuments.csv` relie chacun à Wikidata. Un nouveau monument est mis de côté tant qu'il n'y est pas. Wikidata complète avec les autres, comme la tour Eiffel ; une année qui a deux chiffres y est mise de côté. Notre-Dame apparaît deux fois : les tours (État) et toute la cathédrale (Wikidata).
- **Édition des parcs.** Le National Park Service publie un nouveau fichier chaque printemps : changez `_EDITION` et les numéros qui la suivent dans `providers/national_park_service.py`.
- **Ce qui manque.** Les logements loués entre particuliers ne sont pas comptés, ni les nuits chez des proches.

Pour ajouter un pays, voir `economy/tourism/pipelines.py`.

### Les langues

| Import | Source | Conditions | Contenu |
|---|---|---|---|
| `unicode-english`, `-french`, `-spanish`, `-portuguese`, `-arabic`, `-russian`, `-chinese` | [Unicode CLDR](https://cldr.unicode.org/) 49 | Sans compte ni clé ; [licence Unicode](https://www.unicode.org/license.txt) | Part des habitants qui parlent la langue, première langue ou non |

- **Un ordre de grandeur.** La source réunit des recensements et des estimations d'âges différents, sans les dater : ils sont enregistrés à l'année de l'édition, 2026.
- **Un pays absent n'est pas un zéro.** La source ne le cite pas pour cette langue.
- **Arabe.** C'est l'arabe standard : la source compte à part l'arabe parlé de chaque pays.

Pour ajouter une langue, ajoutez un import de quelques lignes dans `geography/languages/pipelines.py`.

## Les maladies

Des totaux par territoire, jamais des données sur des personnes. Chaque chiffre est rapporté à la population : un nombre de cas montrerait surtout où vivent les gens.

| Import | Source | Conditions | Contenu |
|---|---|---|---|
| `johns-hopkins-covid-cases`, `-deaths` | [Université Johns Hopkins](https://github.com/CSSEGISandData/COVID-19) | Sans compte ni clé ; CC BY 4.0 | Covid-19 par mois, de janvier 2020 à février 2023, dans presque tous les pays |
| `johns-hopkins-covid-cases-united-states`, `-deaths-…` | La même | La même | États et comtés des États-Unis |
| `spf-covid-cases`, `spf-covid-cases-divisions` | [Santé publique France](https://www.data.gouv.fr/datasets/627bb8f730b66f355009d069) | Sans compte ni clé ; Licence Ouverte 2.0 | Tests positifs par mois, de juin 2020 à mai 2023 : France, régions, départements |
| `spf-covid-deaths-divisions` | [Santé publique France](https://www.data.gouv.fr/datasets/60190d00a7273a8100dd4d38) | La même | Décès à l'hôpital par mois, de mars 2020 à juin 2023 : régions, départements |
| `rki-covid-cases`, `rki-covid-cases-divisions` | [Robert Koch-Institut](https://github.com/robert-koch-institut/COVID-19_7-Tage-Inzidenz_in_Deutschland) | Sans compte ni clé ; CC BY 4.0 | Cas par mois depuis janvier 2020, actualisés : Allemagne, Länder, Kreise |
| `rki-influenza`, `rki-influenza-divisions` | [Robert Koch-Institut](https://github.com/robert-koch-institut/Influenzafaelle_in_Deutschland) | La même | Grippe par semaine depuis 2020, actualisée : Allemagne, Länder |
| `world-bank-tuberculosis`, `-hiv`, `-malaria` | [Banque mondiale](https://data.worldbank.org/topic/health), qui reprend l'OMS et l'Onusida | Sans compte ni clé ; CC BY 4.0 | Nouveaux cas par an dans tous les pays : tuberculose et paludisme depuis 2000, VIH depuis 1990 |

- **Les cas déclarés ne sont pas tous les cas.** Ils dépendent du nombre de tests, très différent d'un pays à l'autre, et qui a chuté à partir de 2022. Les décès se comparent un peu mieux.
- **Mois entiers.** Un mois coupé par le début ou la fin d'un fichier n'est pas importé.
- **Un total figé n'est pas un zéro.** Johns Hopkins répète le dernier total d'un lieu qui ne déclare plus rien : ses derniers mois sans changement ne sont pas importés. Au milieu de la série, rien ne permet de le savoir.
- **Corrections.** Quand une source retire plus de cas qu'elle n'en ajoute dans un mois, le mois est mis de côté et listé dans les problèmes de l'import.
- **France.** Les décès par région et département sont ceux de l'hôpital seulement, sans les Ehpad. Ceux du pays viennent de Johns Hopkins, qui les compte.
- **Allemagne.** Les décès par Land ne sont publiés que par semaine : ils ne sont pas importés.
- **Une épidémie s'arrête.** La carte ne garde pas son dernier chiffre (`keeps_last`), et `missing-data` n'attend pas de chiffre partout (`is_expected_everywhere`).
- **Conditions de l'OMS.** Son propre site interdit d'associer ses données à la promotion d'une entreprise. Les mêmes chiffres viennent donc de la Banque mondiale, sous CC BY 4.0.

Pour ajouter une source, écrivez un fournisseur qui produit des `FigureRecord`, puis un import `CountryHealth` ou `DivisionHealth` dans `society/health/pipelines.py`. `society/health/months.py` ramène au mois des totaux de chaque jour.

## Les événements

Ce qui s'est passé, avec ses dates et ses lieux : épidémies, guerres, révolutions, traités, batailles, inventions, séismes, éruptions, et l'actualité de chaque jour.

| Import | Source | Conditions | Contenu |
|---|---|---|---|
| `marani-epidemics` | [Marani, Katul, Pan et Parolari, 2021](https://zenodo.org/records/4626111) | Sans compte ni clé ; CC BY 4.0 | 538 épidémies de 1500 à 2018 : maladie, années, lieu, nombre de morts quand il est connu, ouvrage cité |
| `wikidata-events` | [Wikidata](https://www.wikidata.org/) | Sans compte ni clé ; CC0 | Fin 2026 : 903 guerres, 71 révolutions, 460 traités, et 10 700 batailles et sièges situés sur la carte |
| `wikidata-inventions` | [Wikidata](https://www.wikidata.org/) | Sans compte ni clé ; CC0 | Fin 2026 : 621 inventions et découvertes, avec leurs auteurs |
| `ucdp-conflicts` | [UCDP, université d'Uppsala](https://ucdp.uu.se/downloads/) | Sans compte ni clé ; CC BY 4.0 | Combats de 1989 à la fin du mois dernier : conflits armés, puis morts et lieux mois par mois |
| `ucdp-cells` | Calculé | | Milieu des cases où ces combats sont comptés |
| `earthquakes` | [NOAA](https://www.ngdc.noaa.gov/hazel/view/hazards/earthquake/search) et [USGS](https://earthquake.usgs.gov/fdsnws/event/1/) | Sans compte ni clé ; CC0 et domaine public | Fin 2026 : 9 700 séismes depuis l'an 1, avec leurs morts |
| `earthquake-epicentres` | Calculé | | Point de chaque séisme |
| `volcanic-eruptions` | [Smithsonian Institution](https://volcano.si.edu/) et [NOAA](https://www.ngdc.noaa.gov/hazel/view/hazards/volcano/event-search/) | Sans compte ni clé ; CC0 | Fin 2026 : 7 000 éruptions depuis l'an 1, avec leurs morts, et 90 accidents sans éruption confirmée |
| `volcanoes` | [Smithsonian Institution](https://volcano.si.edu/) | Sans compte ni clé ; CC0 | Nom et point de ces volcans |
| `wikipedia-news` | [Wikipédia en français](https://fr.wikipedia.org/wiki/Portail:Actualité), pages des mois | Sans compte ni clé ; CC BY-SA 4.0 : citer, et partager une copie modifiée sous la même licence | Fin 2026 : 4 000 faits marquants depuis janvier 2020, dont les trois quarts ont un lieu |
| `news-places` | [Wikidata](https://www.wikidata.org/) | Sans compte ni clé ; CC0 | Nom, point et surface des lieux de l'actualité, chaque jour |
| `event-places` | [Wikidata](https://www.wikidata.org/) | Sans compte ni clé ; CC0 | Nom, point et surface des lieux des événements |

L'API les donne avec `/v1/events` et `/v1/territories/{id}/events`, et les zones de conflit avec `/v1/conflict-zones`.

### Les épidémies

- **Lieux.** La source les écrit en texte libre : « China, Hupeh, Shansi », « Siege of Metz ». [`epidemic_places.csv`](src/worldincontext/providers/epidemic_places.csv) dit à quelle fiche de Wikidata chaque texte correspond, et ce qui est laissé de côté. Un continent, une armée ou un nom ambigu comme « Congo » n'a pas de repère : l'épidémie reste dans la liste, avec les mots de la source.
- **Ce qui manque est listé** dans les problèmes de l'import : 44 textes sans lieu, ou dont un lieu manque, et une ligne écartée parce que sa date est fausse.
- **Morts.** Le nombre compte toute l'épidémie, jamais chaque lieu. La source écrit 0 pour « moins de 10 000 » et -999 pour « inconnu » : aucun des deux ne devient un zéro.
- **Années.** Les jours ne sont pas connus : une épidémie de 1720 est possible toute l'année 1720.
- **Fiche d'un territoire.** Elle liste les événements dont un lieu est dans ses frontières du jour. Le territoire doit faire au moins un tiers de la surface du lieu : « Italie » n'est donc pas dans la fiche des États pontificaux. Un lieu dont la surface est inconnue n'a qu'un repère sur la carte.
- **Pas exhaustif.** Le sida, le paludisme et la Covid-19 ne sont pas dans cette source.

### Les guerres, révolutions, traités et batailles

- **Choix.** Une guerre ou un traité est gardé s'il a une page dans au moins 20 Wikipédias, une révolution dans 15. Toutes les batailles et tous les sièges situés et datés sont gardés, ainsi que leurs guerres, même peu connues.
- **Guerre d'une bataille.** `part_of` donne les guerres les plus proches dont elle fait partie, en remontant ses campagnes. La plus connue vient en premier.
- **Zones de conflit.** Elles sont calculées par [`conflict_zones.sql`](../../contracts/worldincontext/v1/conflict_zones.sql) à partir des combats connus dans les 183 jours avant ou après : ce qui est à moins de 150 km d'une bataille, ou de 75 km d'une case de l'UCDP. Sur la période de l'UCDP, les batailles de Wikidata n'y servent pas. Ce ne sont pas des lignes de front : aucune source libre ne les donne pour toutes les guerres. Une guerre sans bataille connue autour de cette date n'a pas de zone.
- **Dates.** Elles sont dans le calendrier grégorien, comme partout. Quand la date d'usage est julienne, la remarque la donne : Azincourt, le 25 octobre 1415. Un traité a la date de sa signature. Une guerre commencée depuis 1945 et sans fin connue est montrée comme en cours.
- **Mis de côté**, avec la raison dans les problèmes de l'import : 584 événements avant l'an 1, et un millier sans date, sans fin ou sans nom.
- **Morts.** Quand Wikidata a plusieurs estimations, aucune n'est choisie : la remarque donne la plus basse et la plus haute.
- **Pas exhaustif.** L'Europe et l'Amérique du Nord sont mieux décrites que le reste du monde.

### Les conflits depuis 1989

- **Ce qui compte.** Les combats d'un État contre un groupe armé ou un autre État, et ceux entre groupes armés. Les violences contre des civils hors des combats, que l'UCDP compte à part, ne sont pas importées.
- **Mois.** Un `EventFact` par conflit et par mois, de catégorie `fighting`, avec ses morts et ses cases d'un demi-degré. Un combat dont on ne connaît qu'une période plus longue, comme ceux du Tigré en 2021, a la sienne : un quart des morts sont dans ce cas. Il est `part_of` son conflit. L'API ne le donne que dans les zones de conflit, avec environ les morts d'un an : ceux d'une période coupée comptent à proportion de ses jours.
- **Conflits.** Plus d'un an sans combat commence un autre épisode. Un conflit entre groupes n'a sa fiche qu'à partir de 1 000 morts ; en dessous, il n'est que dans les zones. Un conflit qui a eu un combat dans la dernière année connue est montré comme en cours.
- **Lieux.** Un combat dont seule la région ou le pays est connu n'est pas dans les zones, mais ses morts comptent. En Ukraine, c'est la plupart des morts de 2024 et 2025.
- **Provisoire.** L'année en cours vient des événements « candidats », et seulement de ceux que l'UCDP a validés.
- **Noms.** [`ucdp_names.csv`](src/worldincontext/providers/ucdp_names.csv) traduit les pays et les enjeux. Les groupes gardent leur nom.
- **Doublons.** Une même guerre peut venir de Wikidata et de l'UCDP, comme celle de Syrie : rien ne les rapproche.

### Les séismes

- **Choix.** La NOAA retient ceux qui ont tué, fait de gros dégâts, provoqué un tsunami ou dépassé une magnitude de 7,5. L'USGS y ajoute ceux de magnitude 6,5 ou plus depuis 1900, même au milieu de l'océan.
- **Doublons.** Un séisme des deux listes n'est gardé qu'une fois, celui de la NOAA : à moins de 10 minutes et de 1 000 km l'un de l'autre. Les répliques restent. Au début du XXe siècle, quelques séismes dont les deux sources ne donnent pas la même heure peuvent rester en double.
- **Sur la carte.** Un séisme ne dure qu'un instant : `/v1/events` donne ceux des 365 jours précédents, avec leur vraie date.
- **Fiche d'un territoire.** Un séisme sous la mer est dans celle des côtes à moins de 1 degré, environ 110 km : c'est le cas de celui de 2011 au Japon.
- **Morts.** Ils comptent aussi ceux du tsunami. Quand la source n'a qu'un ordre de grandeur, la remarque le donne.
- **Noms.** [`earthquake_countries.csv`](src/worldincontext/providers/earthquake_countries.csv) traduit les pays. Un pays absent de cette liste met le séisme de côté, dans les problèmes de l'import.

### Les volcans

- **Éruptions.** Seules celles que la Smithsonian Institution dit confirmées sont là. Celles d'avant l'an 1, ou dont l'année n'est pas connue à dix ans près, sont mises de côté.
- **Fin.** Une éruption en cours n'a pas de fin. Quand la source ne la connaît pas, l'éruption est possible jusqu'à la fin de l'année de son début, et la remarque le dit.
- **Morts.** Ils viennent de la NOAA, rapprochés par le volcan et la date. S'il y en a eu plusieurs fois pendant une même éruption, ils sont dans la remarque, sans total.
- **Accidents.** Des morts sur un volcan sans éruption confirmée ce jour-là, comme au lac Nyos en 1986, ont leur propre catégorie.

### L'actualité

- **Choix.** Les bénévoles de Wikipédia retiennent et résument un ou deux faits par jour. La France et l'Europe y sont plus présentes que le reste du monde. Les décès de personnes connues ne sont pas importés.
- **Citation.** Chaque fait cite sa page, puis les sites de presse sur lesquels elle s'appuie. Aucun article de presse n'est copié.
- **Lieux.** Ce sont les lieux que la phrase cite d'un lien, d'après Wikidata. Une organisation n'en est pas un, même si son siège est connu. Un pays n'est pas gardé quand un lieu à l'intérieur l'est.
- **Sur la carte et dans la « Une ».** `/v1/events` donne l'actualité des 7 jours précédents, avec sa vraie date.
- **Chaque jour.** L'import relit les deux derniers mois, qui changent encore, et garde les autres.
- **Premier chargement.** Wikipédia fait attendre les clients anonymes. L'import commence par le mois en cours, s'arrête au bout de 25 minutes et continue le lendemain avec les mois plus anciens. Pour tout avoir plus vite, présentez-vous avec `DATA_BRIDGE_WIKIDATA_USER_AGENT` et relancez-le.
- **Mis de côté.** Une phrase sans jour.

Pour ajouter une source ou un type d'événement, écrivez un fournisseur qui produit des `EventFact`, puis un `EventPipeline` avec ses catégories dans `history/events/pipelines.py`. Le modèle, l'API et l'application ne changent pas. Voir [`django-events`](../django-events/README.md).

## Les travaux, les achats et les subventions

| Import | Source | Conditions | Contenu |
|---|---|---|---|
| `dgcl-works` | [DGCL, projets aidés par l'État](https://www.data.gouv.fr/datasets/6176785207139a929a2776fe) | Sans compte ni clé ; Licence Ouverte 2.0 | 214 000 projets des collectivités françaises, de 2018 à 2025, du rond-point au groupe scolaire : intitulé, coût hors taxe, subvention, maître d'ouvrage |
| `decp-works` | [Données essentielles de la commande publique](https://www.data.gouv.fr/datasets/608c055b35eb4e6ee20eb325) | Sans compte ni clé ; Licence Ouverte 2.0 | 753 800 marchés publics de travaux signés en France, surtout depuis 2019 : intitulé, montant hors taxe, montant après modification, acheteur, entreprises, dates |
| `decp-purchases` | La même que `decp-works` | Sans compte ni clé ; Licence Ouverte 2.0 | Les autres marchés publics d'au moins 40 000 € : fournitures et services (832 516 contrats au 30 décembre 2026) |
| `french-state-grants` | [Direction du Budget, annexes « jaunes »](https://data.economie.gouv.fr/explore/?q=jaune+associations) | Sans compte ni clé ; Licence Ouverte 2.0 | 622 000 versements de l'État aux associations, de 2016 à 2023 sauf 2022 : association, montant, objet, programme du budget |
| `ign-places` | [IGN, ADMIN EXPRESS](https://www.data.gouv.fr/datasets/admin-express/) | Sans compte ni clé ; Licence Ouverte 2.0 | Nom des communes et des départements, et point de chaque mairie |
| `oeffentliche-vergabe-works` | [Datenservice Öffentlicher Einkauf](https://oeffentlichevergabe.de/) | Sans compte ni clé ; CC0 | 64 800 marchés publics de travaux attribués en Allemagne depuis décembre 2022 : intitulé, montant du marché, acheteur, dates prévues |
| `usaspending-highway-works` | [USAspending.gov](https://www.usaspending.gov/) | Sans compte ni clé ; domaine public | 293 800 travaux routiers aidés par l'État fédéral américain depuis octobre 2017 : intitulé, financement, aide fédérale, maître d'ouvrage |
| `bkg-places` | [BKG, VG250](https://gdz.bkg.bund.de/) | Sans compte ni clé ; dl-de/by-2-0 | Nom des communes et des arrondissements d'Allemagne, et un point par commune |
| `census-places` | [Census Bureau, Gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html) | Sans compte ni clé ; domaine public | Nom des comtés des États-Unis, et un point dans chacun |

Les travaux ne dépendent pas des frontières. L'API les donne avec `/v1/works` et `/v1/works/places/{id}` ; `search=rond-point,giratoire` cherche dans les intitulés, et `nature=purchases` ou `nature=grants` montre les achats ou les subventions au lieu des travaux. Les trois ne se mélangent jamais : une subvention peut payer un marché.

À savoir sur les subventions :

- **L'État seulement.** Celles des communes, des départements, des régions et de la Sécurité sociale n'y sont pas.
- **Lieu.** C'est le siège de l'association ou de l'établissement payé, pas l'endroit de l'action.
- **Personnes.** Un bénéficiaire dont la forme juridique n'est pas une association, une fondation ou un syndicat est compté dans les lignes mises de côté, sans son nom.
- **Programmes.** Les listes n'en donnent que le numéro. Le nom vient du budget 2025, ou à défaut de celui de 2014 : il a pu changer entre-temps.
- **Nouvelle année.** Chaque liste a sa forme et son adresse : ajoutez-la à `_LISTS` dans [`french_grants.py`](src/worldincontext/providers/french_grants.py).

À savoir pour la France :

- **Coût prévu.** C'est celui que la collectivité a déclaré pour obtenir l'aide, pas le coût final : la source ne le donne pas. Un coût vide ou à zéro est enregistré comme absent. Les montants issus d'une division sont arrondis au centime.
- **Pas toute la dépense publique.** Seuls les projets aidés par la DETR, la DSIL, la DPV ou la DSID y sont. Une route nationale ou un projet payé par la seule commune n'y est pas.
- **Lieu.** C'est la commune qui porte le projet, dessinée à sa mairie, jamais l'emplacement exact. Les projets d'une intercommunalité ou d'un département (15 %) n'ont que le département : ils n'ont pas de point. Environ 1 300 projets ont un code de commune inconnu de l'IGN, donc pas de point non plus.
- **Date.** C'est l'année de l'aide, pas celle des travaux.
- **Ne pas additionner.** Un même projet peut avoir plusieurs lignes : une par tranche, par année ou par aide.
- **Sans identifiant.** La source n'en donne pas. Un projet est reconnu d'une édition à l'autre par son année, son aide, son maître d'ouvrage et son intitulé : si l'intitulé change, c'est un autre projet.

À savoir pour les marchés français :

- **Trois sources croisées.** Le marché vient des acheteurs, la commune de l'IGN, et l'Insee dit si le titulaire est une entreprise. L'Insee donne aussi le nom qui manque au marché.
- **Fichier réuni par un tiers.** Les acheteurs publient sur des dizaines de plateformes. Ce fichier, tenu par Colmo, les réunit et retire les doublons . Celui du ministère de l'Économie n'a que des codes : ni le nom de l'acheteur, ni celui de l'entreprise.
- **Montant.** Celui de la signature, hors taxe, et celui de la dernière modification s'il est différent. Certains acheteurs n'écrivent dans une modification que la différence. Pour un accord-cadre, c'est un maximum, pas une dépense. Un montant que la source juge aberrant est enregistré comme absent.
- **Lieu.** La commune quand le code n'en désigne qu'une, ou quand une commune passe elle-même le marché dans la zone indiquée ; sinon le département, sans point. Beaucoup d'acheteurs donnent le code postal de leurs bureaux : pour un département, une région ou une intercommunalité, la commune de ses bureaux n'est pas retenue.
- **Personnes.** Une entreprise individuelle porte souvent le nom de son patron. Elle n'est pas gardée, même dans le fichier téléchargé, ni un titulaire absent du registre de l'Insee.
- **Ne pas additionner avec les projets aidés.** Un même chantier peut être dans `dgcl-works` et ici, en plusieurs lots.

À savoir pour l'Allemagne :

- **Montant du marché.** C'est celui de l'offre retenue, pas le coût final. Beaucoup d'acheteurs ne le publient pas, ou écrivent 0 ou 1 : il est alors enregistré comme absent. Un lot qui a plusieurs offres retenues n'a pas de montant non plus.
- **Un lot, une ligne.** Un chantier est souvent découpé par corps de métier : le toit, l'électricité, la peinture.
- **Lieu.** La source donne un arrondissement et un nom de ville écrit à la main. La commune n'est retenue que si ce nom est celui d'une seule commune de l'arrondissement ; sinon, seul l'arrondissement est enregistré, sans point.
- **Date.** Ce sont les dates prévues au marché. Quand elles manquent, c'est l'année du marché.
- **Personnes.** Les avis nomment des contacts et des entreprises, parfois des particuliers. Rien de cela n'est gardé, même dans le fichier téléchargé.

À savoir pour les États-Unis :

- **Financement prévu.** C'est le total que la source publie : l'aide fédérale et la part des autres financeurs. Ce n'est pas le coût final. Un total négatif, après une correction, est enregistré comme absent.
- **Seulement les routes aidées.** Une route payée par le seul État ou la seule ville n'y est pas. Le programme paie aussi des études et de l'entretien.
- **Lieu.** Le comté, ou seulement l'État, qui n'a pas de point. Le repère est un point du comté, pas l'emplacement des travaux.
- **Date.** L'année de l'aide, car la source donne rarement le début des travaux.
- **Peu de données récentes.** La source ne publie qu'un millier d'aides nouvelles pour octobre 2025 à septembre 2026, contre 35 000 l'année d'avant. Une carte presque vide en 2026 ne veut pas dire moins de travaux.

Pour ajouter un pays, écrivez un fournisseur qui produit des `WorkFact`, puis un import de quelques lignes dans `economy/works/pipelines.py`. Le modèle, l'API et la recherche ne changent pas. Voir [`django-public-works`](../django-public-works/README.md).

## Qui gouverne

```sh
python manage.py run_pipeline france-mayors france-local-executives france-governments united-states-executives
python manage.py run_pipeline wikidata-heads wikidata-ministers   # quelques minutes chacun
```

| Import | Source | Licence | Contenu | Rôle |
|---|---|---|---|---|
| `france-mayors` | [Répertoire national des élus](https://www.data.gouv.fr/datasets/repertoire-national-des-elus-1/), ministère de l'Intérieur | Licence Ouverte 2.0 | Les maires en exercice | Officielle |
| `france-local-executives` | La même | Licence Ouverte 2.0 | Les présidents de région et de département en exercice | Officielle |
| `france-governments` | [Gouvernements de la Ve République](https://www.data.gouv.fr/datasets/historique-des-gouvernements-de-la-veme-republique) | Licence Ouverte 2.0 | Présidents, Premiers ministres et ministres, de 1959 à 2024 | Communautaire |
| `united-states-executives` | [unitedstates/congress-legislators](https://github.com/unitedstates/congress-legislators) | CC0 | Présidents et vice-présidents depuis 1789 | Communautaire |
| `wikidata-heads` | [Wikidata](https://www.wikidata.org/) | CC0 | Chefs d'État et de gouvernement, gouverneurs, présidents de région et maires, de tous les territoires connus | Communautaire |
| `wikidata-ministers` | La même | CC0 | Les ministres de tous les pays et régions | Communautaire |

Importez d'abord les frontières. Un maire est rattaché à sa commune par le code Insee, l'Ags ou le Fips qu'elle avait pendant le mandat : les problèmes de l'import disent combien de lieux ont un code inconnu, avec des exemples. **Sans contours de communes, `france-mayors` n'enregistre rien et le dit dans ses problèmes.** Il les trouve à l'actualisation qui suit leur import.

Les sources se complètent. Si deux d'entre elles donnent la même personne pour la même fonction, elle n'apparaît qu'une fois, avec ses deux sources. Si elles se contredisent, les deux réponses restent visibles et la source officielle passe devant. L'API les donne avec `/v1/territories/{id}/government?at=`.

À savoir :

- **Vie publique seulement.** Le répertoire des élus et le fichier américain contiennent la date de naissance, le sexe ou la profession : ces colonnes sont retirées avant d'écrire le fichier sur le disque.
- **Maires d'hier.** Le répertoire ne donne que les élus d'aujourd'hui. L'historique se construit à chaque import : quelqu'un qui n'y est plus garde son mandat, avec une fin. Avant, seul Wikidata répond, et surtout pour les grandes villes.
- **Alsace et Lyon.** Le président de la Collectivité européenne d'Alsace et celui de la Métropole de Lyon sont sur ces collectivités, dans la perspective `reference-authorities`, et non sur les départements.
- **Allemagne et États-Unis.** Aucune liste officielle et réutilisable de tous les maires n'a été trouvée : ils viennent de Wikidata, avec des trous.
- **Gouvernements français.** Le fichier s'arrête en 2024. Les fonctions encore en cours à cette date sont mises de côté, faute de savoir quand elles ont fini ; Wikidata prend la suite.
- **Fins manquantes.** Quand une source oublie la fin d'un mandat, elle est placée entre son début et l'arrivée du suivant, et `certainly_valid` est faux. Un ancien mandat que rien ne borne est mis de côté.
- **Successeur officiel.** Wikidata laisse souvent un ancien maire « en exercice ». Si la source officielle en nomme un autre, arrivé après, l'ancien mandat finit à cette arrivée au plus tard.
- **Outre-mer.** Les 83 communes de Polynésie française, de Nouvelle-Calédonie et de Saint-Pierre-et-Miquelon n'ont pas de contours importés : leurs maires sont mis de côté.
- **Erreurs de Wikidata.** Tout le monde peut y écrire : quelques ministres d'un Land y sont rangés avec ceux de l'Allemagne, et environ 7 000 mandats sans date de début sont mis de côté. Chaque mandat garde le lien vers la page qui le dit.
- **Pays d'alors.** Un dirigeant va au territoire que Wikidata indique. Ceux d'un État disparu sont sur sa fiche, pas sur celle du pays actuel.

Pour ajouter une source ou un pays, écrivez un fournisseur qui produit des `OfficeRecord`, puis un import de quelques lignes dans `politics/government/pipelines.py`. Une nouvelle fonction s'ajoute dans `politics/government/setup.py`. Le modèle, l'API et l'application ne changent pas. Voir [`django-mandates`](../django-mandates/README.md).

## Les élections

| Import | Source | Conditions | Contenu |
|---|---|---|---|
| `french-referendums` | [Ministère de l'Intérieur](https://www.data.gouv.fr/datasets/referendum-de-2005-571473) | Sans compte ni clé ; Licence Ouverte 1.0 | Référendums de 1992, 2000 et 2005, et celui d'Alsace en 2013 : inscrits, votants, exprimés et réponses, du pays à la commune |
| `french-presidential-elections` | [Données des élections agrégées](https://www.data.gouv.fr/datasets/donnees-des-elections-agregees), ministère de l'Intérieur et data.gouv.fr | Sans compte ni clé ; Licence Ouverte 2.0 | Présidentielles depuis 2002, par candidat |
| `french-parliament-elections` | La même | Licence Ouverte 2.0 | Législatives depuis 2002, par nuance |
| `french-european-elections` | La même | Licence Ouverte 2.0 | Européennes depuis 1999, par liste, ou par nuance de 2004 à 2014 |
| `french-regional-elections` | La même | Licence Ouverte 2.0 | Régionales depuis 2004, par nuance |
| `french-department-elections` | La même | Licence Ouverte 2.0 | Cantonales et départementales depuis 2001, par nuance |
| `german-parliament-elections` | [Directrice fédérale des élections](https://www.bundeswahlleiterin.de/bundestagswahlen.html) | Sans compte ni clé ; Datenlizenz Deutschland 2.0, avec mention de la source | Bundestag depuis 1949, par parti |
| `german-european-elections` | [La même](https://www.bundeswahlleiterin.de/europawahlen.html) | La même | Européennes depuis 1979, par parti |
| `german-regional-elections` | [La même](https://www.bundeswahlleiterin.de/service/landtagswahlen.html), un PDF | Réutilisation permise avec la source | Parlements des Länder depuis 1946, par parti |
| `united-states-presidential-elections` | [MIT Election Data and Science Lab](https://electionlab.mit.edu/data) ([États](https://doi.org/10.7910/DVN/42MVDX), [comtés](https://doi.org/10.7910/DVN/VOQCHQ)) | CC0 1.0 ; fichier fourni avec le code | Présidentielles depuis 1976, par candidat |

En France, tous vont du pays à la commune : 1,6 million de résultats, environ 1,2 Go dans la base. Comptez une à trois minutes et jusqu'à 3 Go de mémoire par import.

En Allemagne : 40 000 résultats, environ 50 Mo, et moins d'une minute par import. Le Bundestag et les européennes vont du pays au Land, et jusqu'au Kreis et à la commune depuis 2013 et 2014. Les parlements des Länder n'ont que le résultat du Land entier.

Aux États-Unis : 22 000 résultats, par État depuis 1976 et par comté depuis 2000, en moins d'une minute.

L'API les donne avec `/v1/elections`. Importez d'abord les contours des régions, des départements et des communes : un résultat va au territoire qui portait ce code ce jour-là.

En France, à savoir :

- **Nuances.** Quand chaque circonscription a ses candidats, les voix sont réunies par nuance. C'est l'étiquette que le ministère donne, et le candidat peut la contester. Une nuance inconnue garde ses voix, avec son code pour nom : ajoutez-la dans `providers/french_parties.py`.
- **Couleurs.** Celles des partis sont celles d'usage dans la presse. Elles se changent dans l'administration, et un nouvel import n'y touche pas.
- **Pas de municipales.** Chaque commune a ses propres listes, et la source ne donne pas de nuance aux petites.
- **Une nouvelle élection** demande sa date dans `providers/french_elections.py`, car la source ne la donne pas. Avant, l'import la met de côté et le dit.
- **Avant 2012**, la source n'a pas toujours les collectivités d'outre-mer ni les Français de l'étranger : la note de l'élection le dit.
- **Second tour et cantonales.** Tout le monde ne vote pas : un siège gagné au premier tour n'a pas de second tour, et les cantonales ne renouvelaient que la moitié des cantons.
- **Résultats du ministère.** Ils peuvent différer un peu de ceux que le Conseil constitutionnel a proclamés.
- **Régions.** La source ne les donne pas : ce sont les sommes de leurs départements. Une région dont un département manque n'a pas de résultat.
- **Total du pays.** C'est la somme de toutes les lignes de la source, avec l'outre-mer et les Français de l'étranger, qui ne sont pas sur la carte. La somme des régions est donc plus petite.
- **Blancs et nuls.** Les fichiers ne les séparent que depuis 2017. Un champ vide n'est jamais un zéro.
- **Lignes mises de côté.** Les codes sans territoire à cette date, comme Mayotte, et une commune qui a plus de votants que d'inscrits. L'import les liste.

En Allemagne, à savoir :

- **Communes sans résultat.** Près de la moitié, souvent petites, comptent leurs votes par correspondance ou leur bureau avec d'autres. Leur donner un résultat serait faux : elles n'en ont pas. Le Kreis a toutes les voix.
- **Secondes voix.** Au Bundestag, ce sont celles des listes de partis. Elles décident du nombre de sièges.
- **CDU et CSU.** Elles sont comptées à part, comme dans la source : la CSU ne se présente qu'en Bavière.
- **Berlin-Ouest** ne votait ni au Bundestag ni aux européennes avant 1990. La République démocratique allemande n'est pas dans la source.
- **Plusieurs voix par électeur.** En Bavière, à Brême et à Hambourg, il peut y avoir plus de voix que de votants.
- **Blancs et nuls.** La source ne les sépare pas.
- **Une nouvelle élection** au Bundestag ou au Parlement européen demande sa date dans `providers/german_elections.py`. Celles des Länder ont la leur dans la source.
- **Un parti inconnu** garde ses voix, sans couleur : ajoutez-le dans `providers/german_parties.py`.
- **Lignes mises de côté.** Kruft en 2025, qui a plus de votants que d'inscrits, et Langelsheim en 2021, dont le code n'existait pas encore ce jour-là.

Aux États-Unis, à savoir :

- **Fichier fourni.** Le MIT demande de remplir un formulaire avant chaque téléchargement : l'import lit donc `providers/data/us_presidential_elections.zip`. Après une élection, téléchargez les deux tableaux, remplacez-les dans cette archive et changez `dataset_version` dans `providers/us_elections.py`.
- **Pas de participation.** La source ne donne ni les inscrits ni les votants. Les votes blancs et nuls, que seuls certains États publient, sont retirés des exprimés.
- **Petits candidats.** Moins d'un vote sur mille dans le pays, et le candidat rejoint « Autres candidats ». Quelques États ne nomment pas les petits candidats : le total national de ceux-ci est donc un peu trop bas, comme celui de Ross Perot en 1996.
- **Par comté**, seuls les principaux candidats sont séparés. La somme des comtés est proche du résultat de l'État, mais pas toujours égale : dans l'État de New York, il manque une partie des voix démocrates en 2004, 2008 et 2012, et 7 % des voix du Maine manquent en 2004.
- **Alaska.** Il compte par district électoral : ses comtés n'ont pas de résultat.
- **Connecticut en 2024.** La source garde les anciens comtés, remplacés par neuf régions en 2022 : ils sont mis de côté.
- **Kansas City** compte à part. Ses voix sont ajoutées au comté de Jackson, le seul que son bureau électoral couvre.
- **Avant 1990**, les contours des États manquent : leurs résultats sont dans l'API, mais pas sur la carte.
- **Un nouveau candidat** prend le nom de la source, sans couleur : ajoutez-le dans `providers/us_elections.py`.

Pour ajouter une source ou un pays, écrivez un fournisseur qui produit des `ElectionRecord` et des `ResultRecord`, puis un import de quelques lignes dans `politics/elections/pipelines.py`. Voir [`django-elections`](../django-elections/README.md).

## Les personnes

`france-people` et `france-people-past` enregistrent les députés, sénateurs et ministres depuis 1997, avec toutes leurs fonctions et leurs dates. L'application montre les fonctions et leurs dates, et le reste ne sort pas de l'administration. `world-leaders` et `world-leaders-past` ajoutent les chefs d'État et de gouvernement du monde : la fiche d'un pays mène alors à leur carrière. Voir [`people`](src/worldincontext/politics/people/README.md).

## Ajouter une source sans code

Dans l'administration, **Django ProviderKit › Providers** réunit les sources. **Add** y décrit une API web et ce que sont ses chiffres : indicateur, unité, période, code des pays, autorité, rôle et rythme. La source suit ensuite le même chemin qu'une source écrite en code : même historique, mêmes problèmes, mêmes règles de sources, même publication.

1. **Add from a description** accepte une description en JSON, ou remplissez la page à la main.
2. **Try** interroge l'API et montre, pour quelques lignes, le territoire et la période trouvés, ou ce qui manque. Rien n'est enregistré. **Paths** liste tous les chemins de la réponse, à copier dans les champs.
3. Cochez **active**, puis **Import** mène à la page de l'import.

Deux exemples sont dans [`configured/examples`](src/worldincontext/configured/examples/) : la population de la Banque mondiale et de l'Insee, qui existe aussi en code. Les deux façons donnent exactement les mêmes chiffres. En ligne de commande :

```sh
python manage.py configure_source src/worldincontext/configured/examples/*.json   # après les frontières
```

| Champ | Contenu |
|---|---|
| `country` | Obligatoire. Le code du pays, dans la liste de codes choisie |
| `period` | Obligatoire. `2026`, `2026-01` ou `2026-01-31`, selon la période choisie |
| `value` | Obligatoire. Le chiffre |
| `population` | Qui ou quoi est compté. Deux séries d'un même pays se distinguent par ce champ |
| `label`, `status`, `published_on` | Nom du pays ; `reported`, `provisional`, `estimated` ou `forecast` ; date de publication |

À savoir :

- **Ce qui demande encore du code.** Un classeur Excel, une archive, plusieurs fichiers à assembler ou un lien à trouver dans une page (Destatis, Census Bureau), des contours (IGN, BKG, Natural Earth, Cliopatria), et une requête qui dépend de la base (Wikidata).
- **Clé.** Elle se tape dans un compte (**Accounts**) ; l'import utilise le compte par défaut. Elle est chiffrée avec `SECRET_KEY`, qui est publique dans ces réglages de développement : n'y mettez pas une clé précieuse.
- **Affichage.** `figures.display` dit comment l'indicateur est montré la première fois : `is_published`, `theme`, `position`, `decimals`, `limits`, `color`… Il ne sert qu'à créer l'affichage : ce qu'un administrateur a choisi reste.
- **Changer une description** corrige les chiffres au prochain import. L'autorité et le rôle ne servent qu'à créer la règle de source : ensuite, changez-les dans « Source rules ».
- **Désactiver** arrête les imports et garde les chiffres déjà enregistrés.

Le fonctionnement et la sécurité sont décrits dans [ProviderKit](https://github.com/octolo/python-providerkit/tree/main/django-providerkit#configuring-an-api), version 1.1.8 ou plus récente. Une base créée avant garde ses sources et leurs clés : `migrate` les reprend.

## Afficher un indicateur sans code

Tout indicateur importé peut s'afficher sur la carte et dans la fiche des pays, sans toucher à Rust ni à Flutter.

1. Importez-le. S'il est nouveau, créez-le depuis la page de la source, avec son unité.
2. Le bouton **Display** de la source mène à la page de l'indicateur. Vérifiez la partie **Display**, puis cochez **Published**.
3. Rechargez l'application : l'indicateur est dans le choix en haut de la carte.

| Réglage | Effet |
|---|---|
| Published | Tant que la case est vide, l'API répond comme si l'indicateur n'existait pas. De même tant qu'il n'a aucun chiffre |
| Order | Le plus petit nombre est en premier, et s'affiche à l'ouverture |
| Theme | Les indicateurs d'un même thème sont montrés ensemble. Les thèmes suivent l'ordre de leur premier indicateur |
| Label, Definition | Nom et explication pour les lecteurs, dans la langue de l'application |
| Unit | Écrite après chaque chiffre : son symbole, sinon son nom. La carte ne compare que les chiffres dans cette unité |
| Decimals | Arrondi à l'affichage. La fiche donne aussi la valeur publiée |
| Scale, Number of colours, Limits | Où commence chaque couleur. Calculé d'après les chiffres de toutes les dates et après chaque import, ou saisi à la main |
| Keeps the last figure | Décoché, la carte laisse en gris un territoire dont les données sont finies, au lieu de garder son dernier chiffre. La fiche le donne toujours |
| Colour, Colour of the lowest figures | Vide pour la couleur du thème. Deux couleurs pour un indicateur qui va des deux côtés de zéro |

La population est publiée dès le départ, et se règle au même endroit. Un territoire sans chiffre reste gris : il n'est jamais montré comme un zéro. `missing-data` liste les trous de chaque indicateur.

## Traduire un nom

Les noms de la base sont en français : indicateurs, définitions, thèmes, unités, sujets, imports, notes des sources… **Translations of the names › Translations** donne, pour chaque texte français, ce que l'application montre en anglais.

- `python manage.py add_translations` met la base à jour avec [`translations/en.json`](src/worldincontext/wording/translations/en.json). Docker le fait à chaque démarrage. Une traduction écrite dans l'administration n'est jamais remplacée.
- **Nouveau texte dans le code.** Ajoutez sa traduction à `en.json`, même s'il s'écrit pareil : un test échoue sinon.
- **Texte écrit dans l'administration.** Ajoutez sa traduction au même endroit, avec le texte français exact. Sans elle, l'application le montre en français.
- **Une autre langue** demande un fichier de plus, comme `de.json`, et la langue dans `LANGUAGES`.
- **Une élection** s'écrit avec `{year}` à la place de son année : la traduction sert alors pour toutes. Une note de plusieurs phrases est traduite phrase par phrase.
- **Ce qui reste dans la langue de la source** : les titres des votes, des lois et des événements, le nom des partis français et les références des sources.

## Ajouter un import

Tout import défini dans le module `pipelines` d'un sous-package de `worldincontext`, comme `geography/borders/pipelines.py`, est déclaré automatiquement, et fait partie du chargement complet. Pour un nouveau domaine, créez `src/worldincontext/<ligne>/<domaine>/pipelines.py` : les réglages ne changent pas.

Les domaines sont rangés dans les huit grandes lignes de l'application :

| Ligne | Dossier | Domaines |
|---|---|---|
| Géographie | `geography` | `borders`, `emblems`, `languages` |
| Histoire | `history` | `events` |
| Politique | `politics` | `government`, `people`, `elections`, `parliament` |
| Économie | `economy` | `gdp`, `employment`, `finances`, `works`, `companies`, `fortunes` |
| Société | `society` | `population`, `health`, `safety` |
| Nature | `nature` | `climate`, `floods` |
| Réseaux | `networks` | `infrastructures`, `transport` |
| Culture et médias | `culture` | `heritage`, `people`, `creations` |

Ce qui sert à plusieurs lignes reste à côté : `figures`, `biographies`, `territories`, `links`, `configured`, `progress`, `search`, `gaps`, `validation` et `providers`.

**Un domaine n'importe pas un autre domaine**, sauf les frontières, qui portent toute la carte. Ce que plusieurs partagent va dans un module neutre :

- `biographies` : ce qu'ont en commun les imports de personnes et de leurs œuvres ;
- `figures` : un chiffre, son import (`FigurePipeline`, `DivisionFigures`, `CityFigures`) et un indicateur décrit dans le code (`Statistic`) ;
- `sources` : déclarer la source d'un import (`declare_source`), dans la table commune à tous les sujets ;
- `territories` : retrouver un territoire par son code ;
- `publication` : dire quels jours une source couvre (`publish` pour des chiffres, `cover` pour le reste).

`tests/test_boundaries.py` le vérifie, et liste les exceptions avec leur raison.

Donnez-lui son rythme (`refresh_every`) et ce qui doit passer avant lui (`needs`, `after`). Si vous modifiez plus tard les faits qu'il tire de la même source, augmentez sa `revision` : les bases existantes se mettront à jour. Voir [les attributs](../django-data-bridge/README.md#ordre-rythme-et-mise-à-jour).

Décrivez un nouveau domaine dans son propre `src/worldincontext/<domaine>/README.md` (sources, conditions, limites), pas ici : les pull requests ouvertes en même temps n'entrent alors pas en conflit.

## Publier des chiffres

```python
from worldincontext.publication import publish

publish(source, granularity="country")
```

`publish` recalcule la couverture d'une source à partir de ses chiffres actuels. Appelez-la après chaque import ou correction. Le domaine est le code de l'indicateur de chaque chiffre. Les chiffres qui se suivent ne font qu'une période.

Une base remplie avant cette règle a une période par chiffre. Chaque import la corrige pour sa source. Pour tout corriger d'un coup, sans import en cours :

```bash
python manage.py merge_coverage
```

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
