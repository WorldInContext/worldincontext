# La recherche générale

Un seul champ trouve un pays, une région, une ville, une personne, une loi, une société, un lieu de pouvoir, une découverte ou une œuvre par son nom. L'API la donne avec `/v1/search`.

Rien n'est tenu à la main. Le pipeline `search` relève tous les noms à la fin de chaque import qui a changé quelque chose, dans une seule table, `search_entry`. Seules les lignes différentes sont réécrites.

- **Ce qui est tapé** est comparé au début de chaque mot, sans les accents ni la ponctuation, dans n'importe quel ordre : « saint eti » trouve Saint-Étienne.
- **L'ordre :** un nom entier, puis un début de nom, puis un mot à l'intérieur. À égalité, le poids décide : un pays passe avant une ville, et une grande ville avant un village.
- **Les anciens noms** ont leur propre résultat, avec leurs dates : « Zaïre » mène à la carte de son époque. Une société se trouve aussi par ses anciens noms, mais n'a qu'un résultat.
- **Une personne** qui a plusieurs codes n'apparaît qu'une fois, quand une fiche les relie. Seules celles que l'application sait ouvrir y sont : celles qui votent, qui dirigent, dont la carrière est connue, ou qui ont une biographie. Un dirigeant qui en a une est relié à elle par son code Wikidata, jamais par son nom.

## Ajouter un type de résultat

Écrire un module `search.py` dans son paquet, avec une fonction `collect(reference)` qui donne des `Found`. Il est trouvé tout seul : ni la table, ni la requête, ni l'API ne changent. [`politics/parliament/search.py`](../politics/parliament/search.py) est le plus court exemple.

Il reste à dire à l'application comment l'ouvrir. D'ici là, elle ignore ce type.

Après un changement dans un de ces modules, augmentez `revision` dans [`pipelines.py`](pipelines.py) : les bases existantes se mettent à jour.
