# L'avancement

Ce que le projet sait de chaque pays d'aujourd'hui, sujet par sujet, et jusqu'à quelle date. La page « Avancement » de l'application le montre à tous. L'équipe y voit ce qui manque.

Rien n'est tenu à la main. Le pipeline `progress` compte ce qui est vraiment enregistré, à la fin de chaque import qui a changé quelque chose, et le remplace en une fois.

| Mot | Sens |
|---|---|
| Secteur | Un groupe de sujets, comme « Vie politique » |
| Sujet | Un sous-secteur, comme « Élections » |
| À jour | Il y a des données, et la dernière est assez récente |
| Ancien | Il y a des données, mais la dernière dépasse l'âge permis pour ce sujet |
| À faire | Aucune donnée n'est enregistrée. L'information peut exister ailleurs |

Une source est « en retard » quand sa lecture prévue est passée depuis plus de deux jours.

## Sans code

Dans l'administration, sous « Progress by country » :

- changer l'âge permis d'un sujet, ou dire s'il compte dans les pourcentages. Un volcan ne compte pas, parce que beaucoup de pays n'en ont jamais ;
- cacher un sujet ;
- annoncer un sujet sans aucune donnée. Il apparaît « à faire » pour tous les pays.

Ces choix ne sont jamais écrasés par un import.

Le secteur d'un indicateur est son thème, et se change avec lui. Le nom d'un nouveau thème suffit : il se range après les autres.

Une nouvelle nature d'événement, d'infrastructure, de lien, de site ou un nouvel indicateur apparaît d'elle-même.

## Les lignes et les secteurs

L'application s'ouvre sur huit grandes lignes : Géographie, Histoire, Politique, Économie, Société, Nature, Réseaux, Culture et médias. Chacune réunit un ou plusieurs secteurs, et chaque secteur ses sujets. L'API donne ce menu avec `/v1/topics`.

La liste, ses noms et son ordre sont à un seul endroit : [`themes.py`](../themes.py). Un nouveau secteur s'y ajoute dans une ligne, avec son icône dans `icons.dart` de l'application. Le thème inconnu d'un indicateur va dans Société.

Tout ce que le code sait importer y a un sujet, même avant son premier import : il est alors « à faire ». Pour le savoir, `progress` prépare chaque pipeline comme avant un import, puis annule tout. Les indicateurs du catalogue, eux, apparaissent quand un administrateur les ajoute.

## Ajouter un domaine

Écrire un module `topics.py` dans son paquet, avec une fonction `collect(world)`. Il est trouvé tout seul. Elle donne :

1. un `TopicInfo` par sujet, avec son secteur, pris dans `themes.py`, et sa place parmi les sujets de ce secteur ;
2. un `SourceInfo` par source, seulement si elle n'est pas dans la table commune `Source` : celles-ci sont ajoutées toutes seules. Son code est celui de son pipeline : c'est ainsi que sa date de lecture est connue ;
3. un `EntryInfo` par sujet, source et pays. `world.entries` les additionne à partir de lignes `(sujet, source, territoire, premier jour, dernier jour, nombre)`, même pour une commune.

[`culture/heritage/topics.py`](../culture/heritage/topics.py) est un exemple avec des points sur la carte, [`politics/elections/topics.py`](../politics/elections/topics.py) avec des territoires.

Un test échoue si un paquet a une source mais pas de `topics.py`.
