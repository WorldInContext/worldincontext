# La vie politique

```sh
python manage.py run_pipeline assemblee-people assemblee-texts assemblee-sittings assemblee-ballots assemblee-reports   # législature actuelle, après les frontières
python manage.py run_pipeline assemblee-14 assemblee-15 assemblee-16 assemblee-reports-15 assemblee-reports-16          # les précédentes, une seule fois
python manage.py run_pipeline senat senat-reports     # Sénat, à charger avant l'Assemblée pour relier leurs textes
python manage.py run_pipeline legi     # dates d'application des lois, après le Sénat
python manage.py run_pipeline senat-reports-2023 senat-reports-2020 senat-reports-2017 senat-reports-2014 senat-reports-2011 senat-reports-2008 senat-reports-2004   # ses débats passés, une seule fois
python manage.py run_pipeline bundestag bundestag-20 bundestag-19 bundestag-18 bundestag-17   # Bundestag, les anciennes périodes une seule fois
python manage.py run_pipeline bundestag-texts bundestag-texts-20 bundestag-texts-19 bundestag-texts-18 bundestag-texts-17   # lois allemandes ; demande une clé, puis relance les votes
python manage.py run_pipeline bundestag-reports bundestag-reports-20 bundestag-reports-19    # ses débats, après ses votes
python manage.py run_pipeline us-bills-119 us-house-119 us-senate-119   # Congrès des États-Unis ; remplacez 119 par 116, 117 ou 118 pour les précédents
python manage.py run_pipeline uk-commons-sittings uk-lords-sittings uk-commons uk-lords    # Royaume-Uni, depuis juillet 2024
python manage.py run_pipeline uk-commons-58 uk-commons-57 uk-commons-56 uk-lords-58 uk-lords-57 uk-lords-56 uk-lords-55 uk-lords-54 uk-lords-53 uk-lords-52   # ses votes passés, une seule fois
python manage.py run_pipeline pl-sejm   # Diète de Pologne ; demande un nom et un contact, voir plus bas
```

Les sources sont [l'Assemblée nationale](https://data.assemblee-nationale.fr/) et [le Sénat](https://data.senat.fr/), sous Licence Ouverte, [le Bundestag](https://www.bundestag.de/services/opendata) et le Congrès des États-Unis ([Chambre](https://clerk.house.gov/Votes), [Sénat](https://www.senate.gov/legislative/votes_new.htm)) et [le Parlement britannique](https://developer.parliament.uk/), sans compte ni clé. Seules les lois allemandes, lues dans [DIP](https://dip.bundestag.de/), demandent une clé gratuite. [La Diète de Pologne](https://api.sejm.gov.pl/sejm.html) demande seulement un nom et un contact.

**Load everything** les charge aussi. Ensuite, l'agenda et les scrutins sont redemandés toutes les 6 heures, et le reste chaque jour.

| Import | Contenu | Délai de publication mesuré en décembre 2026 |
|---|---|---|
| `assemblee-people` | Noms des députés, groupes et législatures. Commencez par lui | Fichier refait chaque jour |
| `assemblee-texts` | Dossiers législatifs de la 17e législature, avec leur parcours | Fichier refait par moments ; deux semaines sans changement pendant les vacances |
| `assemblee-sittings` | Séances publiques et réunions de commission, passées et à venir | Le jour même |
| `assemblee-ballots` | Scrutins publics, avec le vote de chaque député | Fichier refait au moins chaque jour |
| `assemblee-reports` | Compte rendu intégral des séances | 7 à 10 jours après la séance, en général |
| `hatvp-declarations` | Intérêts déclarés par les députés et les sénateurs | Redemandé tous les 7 jours |
| `assemblee-14`, `assemblee-15`, `assemblee-16` | Dossiers, agenda et scrutins depuis 2012 | Ne changent plus |
| `assemblee-reports-15`, `assemblee-reports-16` | Comptes rendus depuis 2017 | Ne changent plus |
| `senat` | Sénat : groupes, textes et lois depuis 1977 avec leur parcours, séances passées et à venir, scrutins depuis 2006 avec le vote de chaque sénateur | Fichiers refaits chaque nuit |
| `legi` | Dates d'application des lois françaises depuis 2008 | Un fichier par jour |
| `senat-reports` | Débats du Sénat depuis octobre 2026 | Un jour environ après la séance |
| `senat-reports-2004` à `senat-reports-2023` | Débats du Sénat depuis mars 2004, par période de trois ans environ | Ne changent plus |
| `bundestag` | Bundestag : députés, groupes et votes nominatifs depuis mars 2025 | Redemandé chaque jour ; délai réel pas encore mesuré |
| `bundestag-17` à `bundestag-20` | Votes nominatifs du Bundestag depuis octobre 2012, par période électorale | Ne changent plus |
| `bundestag-texts` | Textes et lois du Bundestag et du Bundesrat depuis mars 2025, avec leur parcours et leurs dates d'application | Redemandé chaque jour ; délai réel pas encore mesuré |
| `bundestag-texts-17` à `bundestag-texts-20` | Les mêmes depuis octobre 2009, par période électorale | Ne changent plus ; la 20e est redemandée tous les 30 jours |
| `bundestag-reports` | Débats du Bundestag depuis mars 2025 | Redemandé chaque jour ; délai réel pas encore mesuré |
| `bundestag-reports-19`, `bundestag-reports-20` | Débats du Bundestag d'octobre 2017 à mars 2025 | Ne changent plus |
| `us-bills-116` à `us-bills-120` | Textes et lois du Congrès, avec leur résumé et leur parcours | Redemandé chaque jour pour les deux derniers ; délai réel pas encore mesuré |
| `us-house-116` à `us-house-120` | Votes nominatifs de la Chambre des représentants depuis 2019, par Congrès de deux ans | Redemandé chaque jour pour les deux derniers ; délai réel pas encore mesuré |
| `us-senate-116` à `us-senate-120` | Votes nominatifs du Sénat des États-Unis, de même | De même |
| `uk-commons`, `uk-lords` | Votes des deux chambres britanniques depuis juillet 2024, avec le choix de chaque membre | Redemandé toutes les 6 heures ; délai réel pas encore mesuré |
| `uk-commons-56` à `uk-commons-58` | Les mêmes, aux Communes, de mars 2016 à mai 2024 | Ne changent plus |
| `uk-lords-52` à `uk-lords-58` | Les mêmes, chez les Lords, de novembre 1999 à mai 2024 | Ne changent plus |
| `pl-sejm` | Votes de chaque député polonais et séances, depuis novembre 2023 | Redemandé chaque jour ; délai réel pas encore mesuré |
| `uk-commons-sittings`, `uk-lords-sittings` | Séances britanniques depuis juillet 2024 et à venir, avec leur ordre du jour | Redemandé toutes les 6 heures |

À savoir :

- **Ce n'est pas du direct.** Pendant une séance, l'agenda dit ce qui est prévu, pas ce qui se passe.
- **Seuls les scrutins publics existent.** La plupart des votes se font à main levée : personne ne publie qui a voté quoi.
- **Motions de censure.** Seules les voix pour sont comptées, comme le veut la Constitution. La source écrit « 0 contre » ; l'import laisse ce nombre vide.
- **14e législature.** Pour la moitié des scrutins, la source ne nomme que les députés qui n'ont pas suivi leur groupe : le scrutin porte alors `detail = dissenters`. Son agenda et ses débats ne sont pas publiés.
- **Absents.** Un député absent n'est dans aucune liste. S'il a dit ensuite ce qu'il voulait voter, il est noté « non-votant », avec cette intention. Le résultat officiel ne change pas.
- **Listes incomplètes.** Les votes nominatifs redonnent le total officiel pour tous les scrutins de la 17e et de la 14e, mais pas pour 4 de la 16e ni pour une trentaine de la 15e, où des noms manquent à la source.
- **Groupe inconnu.** En décembre 2024, un groupe des scrutins n'est décrit nulle part. Les votes de ses membres sont gardés, sans groupe.
- **Autres chambres.** Le scrutin du Congrès du 4 mars 2024 et les séances du Sénat sont laissés de côté. Les réservations de salle aussi.
- **Vie privée.** Les fichiers donnent aussi la date de naissance et l'adresse des députés : ces imports ne les lisent pas. Seul `france-people` les enregistre, pour l'administration : voir [`people`](../people/README.md).
- **Site fermé.** Si le site de l'Assemblée ne répond pas, l'import lit la copie que [Tricoteuses](https://git.tricoteuses.fr/assemblee-opendata) fait de ces fichiers, avec `git`. Elle a tout depuis 2012, sauf les débats des législatures passées : `assemblee-reports-15` et `assemblee-reports-16` attendent le retour du site. L'application affiche « Copie du… », et une copie ne remplace jamais des données plus récentes. Le site officiel est redemandé chaque jour. En janvier 2027, après une attaque informatique, cette copie a servi pour tous les autres imports. `france-people` et `france-people-past` l'utilisent aussi.
- **Gros fichiers.** Leur serveur coupe parfois l'envoi. Le téléchargement reprend où il s'est arrêté. Si le serveur refuse aussi la reprise, l'import échoue sans rien changer : relancez-le plus tard. En décembre 2026, c'est le cas de `assemblee-reports-15` (149 Mo).

## Les lois

Un texte porte son statut, son numéro de loi, le résumé de la source, un lien vers le texte complet et chaque étape de son parcours. Ses scrutins y sont reliés, dans les deux chambres.

- **Dates d'application, en France.** `legi` les lit dans LEGI, la base officielle de la DILA : le premier jour de la loi, puis les articles qui s'appliquent plus tard. Un article qui ne fait que modifier un autre texte n'y a pas de date : l'étape le dit. Seules les lois publiées depuis 2008 sont lues : pour la plupart des précédentes, la source répète le jour de la publication. Beaucoup de lois qui autorisent un traité n'y sont pas.
- **Dates d'application, aux États-Unis.** La source ne les publie pas. L'application le dit, et l'étape de signature rappelle la règle générale. Rien n'est calculé.
- **Dates d'application, en Allemagne.** La source les donne pour presque toutes les lois, avec la partie du texte concernée. Pour 11 lois sur 2 193 depuis 2009, elle n'en donne pas, et l'application le dit.
- **Premier import de `legi`.** La base entière pèse plus de 1,2 Go et son serveur est lent : comptez jusqu'à une heure. Ensuite, seuls les changements de chaque jour sont lus. Seules les dates sont gardées.
- **Un texte, deux fiches.** En France, le Sénat tient le parcours complet. Le dossier de l'Assemblée y est relié par l'adresse qu'il donne. Pour les 160 lois de la 17e législature, en décembre 2026, 159 sont reliées, et leur numéro est le même des deux côtés ; l'Assemblée ne donne pas de lien pour la loi 2025-273.
- **Scrutins de l'Assemblée.** La source ne dit sur quel texte porte un scrutin que depuis octobre 2025. Pour les autres, l'import compare leur titre à ceux des textes à l'ordre du jour de la séance. En janvier 2027, 9 424 des 14 348 scrutins sans texte depuis 2017 sont ainsi reliés. Là où la source donne aussi le texte, le résultat est le même pour 3 727 scrutins sur 3 746, et elle se trompe dans les écarts relus. En cas de doute, rien n'est relié. Les scrutins de 2012 à 2017 ne le sont pas : leur ordre du jour n'est pas publié.
- **D'une législature à l'autre.** Un dossier de l'Assemblée qui continue est dans les fichiers des deux législatures. Celui qui a le plus d'étapes est gardé, quel que soit l'ordre des imports.
- **Résumés.** Ce sont ceux du Sénat ou du Congrès, dans leur langue, sans réécriture. Le Sénat en publie peu depuis 2023 : sur 4 361 lois depuis 1977, 1 024 en ont un.
- **Dates étonnantes.** Pour 14 lois, le Sénat donne une signature antérieure à la dernière adoption. Elles sont gardées comme la source les écrit.
- **États-Unis.** Seuls les textes qui ont avancé après leur dépôt sont lus : la plupart des autres ne sont jamais examinés. Les textes sont rangés dans la chambre où ils sont nés.

## Le Sénat

- **Votes vérifiés.** En décembre 2026, les votes nominatifs redonnent le total officiel pour 5 035 scrutins sur 5 050. Pour les 15 autres, la source se contredit d'une ou deux voix. Pour 29 scrutins de plus, elle donne les votes sans le résultat : ils sont mis de côté.
- **Résultat et groupes calculés.** Les fichiers ne disent pas si le texte est adopté, ni comment chaque groupe a voté. L'import le déduit des voix. Le calcul est identique à 40 pages officielles prises au hasard.
- **Pas de législature.** Le Sénat est renouvelé par parties tous les trois ans : chaque période entre deux renouvellements en tient lieu.
- **Nom des groupes.** Les fichiers donnent à chaque groupe son nom d'aujourd'hui. Les anciens noms viennent des pages des scrutins : voir `_NAMES` dans `providers/senat.py`, à compléter quand un groupe change de nom.
- **Pas d'heure.** Le Sénat ne publie dans ces fichiers que le jour des séances, une seule fois par jour. L'application n'affiche donc pas d'heure.
- **Débats.** Tous les comptes rendus sont dans une archive de 560 Mo. Seule la période demandée est téléchargée. Avant mars 2004, ils ne disent pas qui parle : ils ne sont pas lus.
- **Nouvelle période.** Après le renouvellement de 2029, ajoutez un import dans `politics/parliament/pipelines.py`.
- **Rectifications de vote.** Le Sénat les publie en texte libre, sans identifiant : elles ne sont pas lues.

## Le Bundestag

La source est [le Bundestag](https://www.bundestag.de/services/opendata), qui range ces listes de vote et le fichier de ses membres parmi ses données ouvertes, prêtes au traitement automatique. Il ne nomme aucune licence type, et le reste de son site est réservé à l'usage privé : citez la source, et demandez-lui avant un usage commercial.

- **Débats depuis octobre 2017.** Avant, le compte rendu est un seul texte, sans dire qui parle : il n'est pas lu. Les interruptions et les applaudissements sont gardés, entre parenthèses, comme dans la source.
- **Séances.** Depuis 2017, elles viennent de la liste des comptes rendus, qui donne le jour. Avant, seules celles qui ont un vote nominatif sont connues.
- **Votes nominatifs seulement.** La plupart des votes se font à main levée, sans liste de noms. Avant octobre 2012, les listes n'existent qu'en PDF et ne sont pas lues.
- **Deux fichiers par vote.** Le tableur donne le vote de chaque membre. La première page du PDF donne l'objet, le jour et les totaux. Un vote sans l'un des deux est mis de côté.
- **Résultat.** Il vient des totaux. S'il faut une majorité plus forte, comme pour changer la Constitution ou refuser la confiance, il n'est donné que s'il est certain.
- **Avis de commission.** Le vote porte souvent sur l'avis (« Beschlussempfehlung ») d'une commission, qui peut proposer de rejeter une demande. « Adopté » veut alors dire que l'avis est suivi, pas que la demande est acceptée. Ces scrutins portent l'étiquette « Avis de commission ».
- **Membres reconnus par leur nom.** Les listes n'ont pas d'identifiant commun avec le fichier des membres. Un nom absent ou porté par deux personnes compte dans le groupe, sans être rattaché à quelqu'un.
- **Ce qui n'est pas lu.** La naissance, la religion, la famille, la profession, et ce qui dit pourquoi quelqu'un est absent, dans les listes de vote comme dans les comptes rendus. Les annexes des comptes rendus non plus.
- **Une requête par seconde.** Au-delà, le site rend des fichiers vides, puis bloque. Une période prend jusqu'à vingt minutes. N'en lancez pas deux à la fois. Chaque jour, seules les listes des dix derniers votes sont redemandées.

### Les lois allemandes

`bundestag-texts` lit [DIP](https://dip.bundestag.de/), la base commune du Bundestag et du Bundesrat : chaque texte de loi, son résumé en allemand, ses étapes dans les deux chambres, sa publication et ses dates d'application.

- **Une clé est nécessaire.** Elle est gratuite. [La page d'aide de DIP](https://dip.bundestag.de/%C3%BCber-dip/hilfe/api) publie une clé commune, qui change de temps en temps, et dit comment en demander une. Donnez-la dans la variable d'environnement `DATA_BRIDGE_DIP_API_KEY`, ou dans le fichier `.env` à la racine avec Docker. Elle ne doit jamais être dans le code. Sans elle, cet import est passé, avec l'état « not configured ».
- **Pas de numéro de loi.** L'Allemagne ne numérote pas ses lois : on les cite par leur place au journal officiel, comme « BGBl I 2026, 423 ».
- **Votes reliés par leur document.** Le titre d'un vote nominatif cite des numéros de documents. Le projet de loi et chaque amendement ont le leur : le vote est relié au seul texte cité. Les motions votées à côté d'une loi ne sont pas reliées. Ni les votes du budget qui ne citent que l'avis de la commission.
- **Bundesrat.** Ses décisions sont dans le parcours du texte. « Pas d'opposition à la loi » veut dire qu'il n'a pas demandé de conciliation, sans vote d'approbation.
- **Statut vide.** Un texte réglé autrement, par exemple par une autre loi, n'a pas de statut.

## Le Congrès des États-Unis

La Chambre des représentants et le Sénat publient chacun leurs votes, un fichier par vote, dans le domaine public.

- **Un Congrès dure deux ans.** Le 120e commence le 3 janvier 2027 : son import existe déjà et reste vide jusque-là. Pour le suivant, ajoutez une classe dans `pipelines.py`.
- **Plus loin en arrière.** Les fichiers de la Chambre donnent un identifiant à chaque membre depuis 2003, et ceux du Sénat depuis 1989. Une classe de plus par Congrès suffit.
- **Lenteur voulue.** Le site du Sénat refuse parfois toutes les demandes pendant une minute ou deux. Son import en fait une par seconde, et attend de plus en plus longtemps après un refus. Chargez un seul Congrès à la fois. Ensuite, une vingtaine de demandes par jour et par session suffit.
- **Sénat qui refuse.** Le site du Sénat refuse parfois toutes les demandes d'un ordinateur. L'import lit alors la copie de [Yeas & Nays](https://github.com/rachelsprague/yeas-and-nays), un projet indépendant qui relit les mêmes fichiers chaque heure et les place dans le domaine public (CC0). En janvier 2027, elle a les 999 votes de 2025 et 2026, et 30 votes pris au hasard sont identiques aux pages officielles, au prénom usuel de quelques sénateurs près. Le premier chargement prend six minutes ; ensuite, seuls les votes nouveaux et les 20 derniers sont redemandés. Cette copie n'a que le Congrès en cours : pour les précédents, l'import lit [Voteview](https://voteview.com/data), de l'université de Californie. Ses titres sont un peu différents, et il ne nomme aucune licence : citez-le. Sur 45 votes comparés, le choix de chaque sénateur est identique.
- **Deux identifiants.** Le Sénat a les siens. Une personne passée d'une chambre à l'autre apparaît donc deux fois.
- **Noms.** La Chambre ne donne le nom complet que de ses membres actuels. Les anciens apparaissent avec leur nom de famille et leur État, comme « Cummings (MD) ».
- **« Present ».** Un membre qui répond « présent » sans prendre parti est compté comme une abstention.
- **Ce qui est laissé de côté.** L'appel des présents, et l'élection du président de la Chambre, où l'on vote pour un nom.
- **Procédure.** Beaucoup de votes portent sur la procédure, comme la fin d'un débat (« cloture »). Le titre dit la question posée, dans les mots de la source. Une étiquette signale les votes qui demandent deux tiers ou trois cinquièmes des voix : ils peuvent être rejetés avec plus de « pour » que de « contre ».

## Le Parlement britannique

La source est [le Parlement](https://developer.parliament.uk/), sous Open Parliament Licence : un service pour les votes de chaque chambre, et un pour leur agenda. Aucun ne demande de clé.

- **Totaux officiels et noms.** Aux Communes, le total est compté à la main par des députés, les « tellers », et les noms viennent d'un autre système. Ils diffèrent souvent de quelques voix. L'import garde les deux, comme la source : les noms redonnent le total exact pour 975 scrutins sur 2 475, et à cinq voix près pour 2 366. Chez les Lords, c'est exact pour 3 249 sur 3 320. L'application le signale sur le scrutin.
- **Tellers.** Aux Communes, les quatre députés qui comptent ne sont pas dans le total : ils sont notés « non-votants ». Chez les Lords, ils y sont, et leur vote est compté.
- **Abstention.** Elle n'existe pas dans ces chambres. Un membre qui vote des deux côtés est noté « abstention », car c'est ainsi qu'on s'abstient en étant présent.
- **Qui n'a pas voté.** Les Communes nomment tous ceux qui n'ont pas voté, sans dire pourquoi. Les Lords ne les nomment pas.
- **Résultat calculé.** La source ne l'écrit pas. Il est déduit des voix, avec les règles des Communes pour clore un débat (100 voix) et pour avancer les élections avant 2022 (434 voix). Il reste inconnu en cas d'égalité, ou quand le quorum n'est pas atteint.
- **Double majorité.** De 2015 à 2021, certains votes demandaient aussi la majorité des députés anglais. L'étiquette le dit.
- **Partis.** Chaque vote donne le parti de la personne ce jour-là, avec sa couleur. La place des partis dans la salle n'est pas publiée.
- **Heures.** L'agenda donne l'heure de début, pas celle de fin. Son service est lent pour les années passées : il n'est lu que depuis juillet 2024.
- **Durée.** Un fichier par vote aux Communes : jusqu'à vingt minutes par législature. Ensuite, seuls les votes nouveaux ou corrigés sont redemandés. Une période des Lords prend une minute environ.
- **Après des élections.** Ajoutez la nouvelle législature à `_PARLIAMENTS` dans `providers/uk_parliament.py`, avec la date de fin de l'ancienne, puis ses imports dans `pipelines.py`.

## La Diète de Pologne

`pl-sejm` lit [l'API de la Diète](https://api.sejm.gov.pl/sejm.html), la chambre basse : le vote de chaque député, les clubs et les séances, depuis novembre 2023. Le Sénat polonais n'y est pas.

- **Un nom et un contact sont obligatoires.** La Diète veut savoir qui lit ses données. Donnez-les dans la variable `DATA_BRIDGE_SEJM_USER_AGENT`, par exemple `MonSite/1.0 (https://example.org; admin@example.org)`. Avec Docker, écrivez-la dans le fichier `.env` à la racine. Sans elle, cet import est passé, avec l'état « not configured ».
- **Premier import long.** La Diète permet 60 demandes par minute, avec un fichier par vote, et répond lentement : comptez environ cinq heures pour 5 800 votes. Ensuite, seuls les nouveaux et les 20 derniers sont redemandés.
- **Résultat.** La source donne le nombre de voix nécessaires : le résultat en vient. L'étiquette signale les votes à la majorité absolue.
- **Ce qui est laissé de côté.** Les votes entre plusieurs noms, comme l'élection du président de la Diète, et le compte des présents.
- **Numéro des députés.** Il change à chaque législature. Une personne élue deux fois y aurait deux fiches.
- **Clubs.** Chaque vote donne le club de ce jour-là. Un club disparu n'a plus que son sigle. Les couleurs et les places dans la salle ne sont pas publiées.
- **Séances.** La source donne les jours, sans heure, et un ordre du jour commun à tous les jours d'une même séance.
- **Vie privée.** La fiche des députés donne aussi leur naissance, leur profession et leur e-mail : elle n'est pas lue.
- **Licence.** La documentation n'en nomme aucune : citez la source, et demandez à la Diète avant un usage commercial.
- **Plus loin en arrière.** L'API a aussi les législatures 7 à 9, depuis 2011, soit 23 900 votes. Ajoutez leurs dates à `_TERMS` et une classe par législature.

## Les lieux de pouvoir

`wikidata-institutions` place sur la carte les parlements, les ministères, les hautes cours et le siège des fonctions publiques (présidence, gouvernement, régions), dans le monde entier. Les données viennent de Wikidata, sous licence CC0. Un déménagement daté est suivi : le Bundestag est à Bonn jusqu'en 1999, puis à Berlin.

- **Même base que les sociétés** : une institution est une organisation avec des noms, une existence et des sièges, dans le domaine `institutions`. Un annuaire officiel s'ajoute de la même façon, avec un import de quelques lignes.
- **Beaucoup de dates manquent.** Sans date d'emménagement, un lieu n'est sûr qu'à partir du jour où il a été lu. Avant, il est noté « date non confirmée », ou absent si la création n'est pas datée non plus. C'est le cas du palais de l'Élysée.
- **Personne n'est nommé.** L'import ne lit pas les titulaires. Il écarte les conjoints de dirigeants, les ambassadeurs et les fonctions religieuses.
- **Durée** : environ 20 minutes, car Wikidata limite les demandes. Renseignez `DATA_BRIDGE_WIKIDATA_USER_AGENT` pour aller plus vite.

## Ajouter une chambre

Pour ajouter une chambre, d'un autre pays ou d'une autre assemblée, écrivez un fournisseur qui produit les faits de [`django-parliament`](../../../../../django-parliament/), puis des imports de quelques lignes dans `politics/parliament/pipelines.py`, avec leur `House`. L'API et l'application n'ont pas à changer.

## Les intérêts déclarés

`hatvp-declarations` lit les déclarations d'intérêts des députés et des sénateurs, publiées par la [Haute Autorité pour la transparence de la vie publique](https://www.hatvp.fr/open-data/) sous Licence Ouverte. La fiche d'une personne les montre à côté de ses votes, avec leur date et un lien vers le document.

- **Des faits, pas un jugement.** Aucune note, aucune étiquette, aucun rapprochement automatique entre un intérêt et un vote.
- **Seul le rôle public est lu :** activités, conseil, organes dirigeants, participations, bénévolat et mandats. L'activité du conjoint, les collaborateurs, les commentaires libres, l'identité et le patrimoine sont laissés de côté.
- **Mots du déclarant.** Une société est écrite comme il l'a déclarée. Elle n'est pas rattachée à une entreprise connue.
- **La dernière déclaration remplace les précédentes**, à partir du jour où elle est publiée.
- **À qui est la déclaration ?** Le fichier ne le dit pas : elle est rapprochée de la liste de la HATVP par le nom et le jour du dépôt. En cas de doute, elle est mise de côté. C'est le cas de 38 déclarations sur 1 587 en décembre 2026.

Pour suivre d'autres élus, complétez `_OFFICES` dans `providers/hatvp.py`. Pour un autre pays, écrivez un fournisseur qui produit des `DeclarationFact`.
