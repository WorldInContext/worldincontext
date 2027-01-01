# Application WorldInContext

La carte du monde à une date. Seuls les territoires que l'API autorise s'ouvrent ; leur fiche donne chaque chiffre avec sa source. L'application ne parle qu'à [l'API Rust](../../rust/worldincontext-api/), jamais à Django.

## Lancer

Pour lancer tout le produit sans rien installer d'autre que Docker, voir [`docker`](../../docker/README.md). Sinon :

Préparez la base de démonstration comme dans [`python/backoffice`](../../python/backoffice/), puis, depuis la racine du dépôt :

```sh
export DATABASE_URL=postgres://postgres:postgres@localhost/worldincontext
export ALLOWED_ORIGINS=http://localhost:8090    # nécessaire pour la version web
cargo run --manifest-path rust/Cargo.toml -p worldincontext-api
```

Dans un autre terminal :

```sh
cd flutter/worldincontext
flutter run -d chrome --web-port 8090    # ou -d linux, -d macos, -d windows
```

Connectez-vous avec un compte du back-office, par exemple `admin` / `admin` en développement. Avec `AUTH=off` devant `cargo run`, l'API n'a pas de comptes et la carte s'ouvre directement.

`--dart-define=API_URL=https://…` choisit une autre adresse que `http://127.0.0.1:8080`. Sur l'émulateur Android, votre machine est `http://10.0.2.2:8080`.

Pour une version web qui ne télécharge rien chez Google, ajoutez `--no-web-resources-cdn` à `flutter build web`. La police Roboto est incluse ; un caractère qu'elle n'a pas serait encore cherché sur Google Fonts.

## Connexion

L'application demande un compte seulement si l'API l'exige. Le jeton d'accès est renouvelé tout seul ; si la session est fermée côté serveur, l'écran de connexion revient. Il propose de créer un compte si l'API le permet et, dans un navigateur, les services configurés dans l'administration, comme Google. Les versions de bureau et mobiles ne proposent pas encore ces services.

Si l'API envoie des e-mails, l'application propose aussi un lien de connexion, un mot de passe oublié et l'ajout d'une adresse au compte. Le lien ouvre la version web, qui attend un clic avant de s'en servir.

Le bouton en forme de bouclier active la double authentification du compte : un QR code à scanner, puis des codes de secours à garder. Un code est ensuite demandé à chaque connexion.

- **Windows, macOS, Linux, Android et iOS :** la session est gardée dans le trousseau du système. Sans trousseau, elle dure jusqu'à la fermeture de l'application.
- **Web :** la session reste en mémoire, donc recharger la page demande de se reconnecter. La vue revient après la connexion. Un navigateur n'a pas d'endroit à l'abri des scripts, et deux onglets qui partagent un jeton fermeraient la session.

En ligne, `API_URL` doit être une adresse HTTPS : le mot de passe y transite.

Pour compiler la version Linux, installez aussi `libsecret-1-dev`.

## Les grandes lignes

L'application s'ouvre par huit lignes, à gauche ou en haut d'un petit écran : Géographie, Histoire, Politique, Économie, Société, Nature, Réseaux, Culture et médias.

- **Le nom** d'une ligne la montre seule : les autres quittent la carte, et le panneau donne ses thèmes, puis leurs sujets.
- **Le plus** à côté du nom ajoute la ligne à ce qui est déjà sur la carte. La coche la retire.
- Un sujet se touche pour l'ajouter ou le retirer. Repères, tracés et zones se superposent, avec la couleur de leur ligne. Les territoires, eux, n'ont qu'une couleur à la fois : un indicateur ou une élection.
- Les étiquettes au-dessus de la carte disent ce qu'elle montre. Le nom ouvre la liste du sujet, la croix le retire.
- Tous les sujets suivent la même date.
- Certains sujets ouvrent une page, comme les votes au parlement, d'autres se lisent dans la fiche de chaque pays.

L'API donne les sujets, leurs thèmes et leur ligne avec `/v1/topics`, d'après [`themes.py`](../../python/backoffice/src/worldincontext/themes.py). Le nom, l'icône, la couleur et le premier sujet de chaque ligne sont dans [`lines.dart`](lib/src/lines.dart). Pour mettre un nouveau genre de sujet sur la carte, écrivez sa couche dans [`layers.dart`](lib/src/layers.dart).

## Adresses

Chaque vue a son adresse, après le `#` : la page, puis ce qu'elle montre. L'ouvrir, recharger la page ou revenir en arrière rend la même vue. Le format est dans [`address.dart`](lib/src/address.dart).

| Adresse | Vue |
|---|---|
| `#/map?day=1914-08-01&place=<territoire>` | La fiche d'un territoire à une date |
| `#/map?color=indicator:<code>&layers=event:war,companies` | Une carte, avec ses couleurs et ses sujets |
| `#/map?layers=companies&subject=companies&mark=<société>` | Un repère ouvert dans la liste de son sujet |
| `#/map?within=<territoire>:<point de vue>` | Les parties d'un territoire |
| `#/race?indicator=<code>&year=1990&country=<territoire>` | Une course |
| `#/progress?country=<territoire>` | L'avancement d'un pays |
| `#/hemicycle?day=2023-03-20&chamber=<code>&ballot=<scrutin>` | Un scrutin, siège par siège |
| `#/network?chamber=<code>&kind=<sorte>` | Le réseau des intérêts déclarés |
| `#/front?day=2023-03-20` | La une d'un jour |
| `…&window=search:<texte>` | La recherche générale, avec ce qui est tapé |
| `…&window=creation:<code>` | Une découverte ou une œuvre |
| `…&window=company:<société>` ou `…&window=institution:<lieu>` | Tout ce qui est connu d'une société ou d'un lieu de pouvoir |
| `…&window=ballot:<scrutin>` ou `…&window=text:<chambre>/<texte>` ou `…&window=person:<registre>/<code>` | Le détail d'un scrutin ou d'une loi, ou la fiche d'une personne, au-dessus de n'importe quelle page |

- Une adresse n'a que des codes de l'API et des mots jamais traduits : elle doit garder son sens dans une autre langue et dans les versions suivantes.
- Ce qu'une adresse ne dit pas reste comme c'est, ou comme au départ. Ce que personne ne connaît est ignoré.
- **Copier le lien** copie l'adresse de la vue. Une application de bureau ou mobile ne connaît pas celle du site : donnez-la avec `--dart-define=APP_URL=https://…`, sinon le bouton n'apparaît pas. Un lien s'ouvre toujours dans le navigateur.
- N'ont pas d'adresse : une séance, le lien choisi dans une fiche, et la place et le zoom de la carte.
- Les liens reçus par e-mail (`#sign_in=…`) n'ont pas de `/` : ils ne se confondent jamais avec une vue.

## Recherche

**Rechercher** trouve un pays, une ville, une personne, une loi ou une société par son nom, avec `/v1/search`. Un territoire s'ouvre sur sa carte, à la date choisie ou au dernier jour où il existait, et garde les couleurs et les sujets. Le reste s'ouvre au-dessus de la recherche.

Pour un nouveau type de résultat, complétez `_icons` et `_openResult` dans [`search_window.dart`](lib/src/search_window.dart), et ses deux noms dans les fichiers `.arb`. D'ici là, l'application l'ignore. Côté serveur, voir [La recherche générale](../../python/backoffice/src/worldincontext/search/README.md).

## Dates

Le curseur va du premier au dernier jour que couvrent les frontières du point de vue choisi, d'après l'API. L'année se tape aussi au clavier. Les raccourcis mènent aux années avec des fiches et à quelques repères, à changer dans la liste `landmarks` de [`config.dart`](lib/src/config.dart). La carte s'ouvre à la date la plus récente où la plupart des pays ont une fiche, calculée par l'API, sinon sur le dernier jour connu.

Quand tous les chiffres d'un pays sont plus anciens que la date choisie, sa fiche s'ouvre sur les derniers connus et le signale.

Le curseur s'arrête à aujourd'hui, sauf si l'indicateur choisi a des projections : il va alors jusqu'à leur fin. L'application dit que la date est dans le futur, garde les frontières d'aujourd'hui, et ne montre ni dirigeants ni votes. Les travaux et les sociétés restent à aujourd'hui.

## Du pays à la ville

La fiche d'un territoire découpé propose ses parties : un pays mène à ses régions, une région à ses départements, un département à ses communes. La carte et la liste ne montrent alors que celles-ci, à la date choisie, et la flèche du panneau revient à la carte précédente. L'application ne connaît aucun niveau : tout vient de l'API.

## Indicateurs

La carte colore les territoires selon un indicateur, et la fiche d'un pays les donne tous : celui de la carte en entier, les autres en une ligne qui y mène, rangés par thème, avec leur rang parmi les territoires de la carte. Un indicateur ajouté et publié dans l'administration apparaît tout seul, avec son nom, son unité, ses décimales, son ordre et ses couleurs. **Aucun code d'indicateur ne doit être écrit dans l'application.** Voir [Afficher un indicateur sans code](../../python/backoffice/README.md#afficher-un-indicateur-sans-code).

Le rang 1 est toujours le chiffre le plus élevé, que ce soit une bonne nouvelle ou non : l'application ne juge pas. Le panneau classe aussi tous les territoires de la carte et compte ceux qui n'ont pas de chiffre.

Les couleurs sont calculées d'après l'apparence choisie, en clair comme en sombre, avec la `ColorScale` de [`flutter-workspace-kit`](../flutter-workspace-kit/). Leurs limites viennent de l'API et ne changent pas avec la date.

## Travaux, achats et subventions

Dans **Économie**, les sujets **Travaux publics**, **Achats publics** et **Subventions** montrent ceux qui sont connus à la date choisie. Les repères proches se regroupent et s'écartent quand on zoome. Le panneau cherche dans les titres, liste les lieux, y compris ceux sans repère, et ouvre leurs travaux avec chaque montant donné par la source. Un coût absent est écrit « Coût non communiqué », et rien n'est additionné. Un lieu montre ses 1 000 montants les plus élevés.

Les recherches proposées sont dans la liste `workSearches` de [`config.dart`](lib/src/config.dart). Un nouveau pays ou une nouvelle source n'a rien à changer ici : l'API donne les sources, les niveaux de lieu et le sens des montants. Un niveau inconnu s'affiche tel quel, à ajouter dans [`format.dart`](lib/src/format.dart).

## Sociétés

Dans **Économie**, le sujet **Grandes sociétés** montre celles qui existaient à la date choisie, là où était leur siège, avec le nom qu'elles portaient alors. Un clic sur un territoire ne garde que les siennes. La fiche d'une société donne toute son histoire, et nomme la source de chaque ligne, car les sources peuvent se contredire.

Dans **Politique**, le sujet **Lieux de pouvoir** montre de la même façon les parlements, les ministères, les hautes cours et le siège des fonctions publiques. « Date non confirmée » veut dire que la source ne dit pas depuis quand l'institution est là.

## Patrimoine

La ligne **Culture et médias** montre les sites du patrimoine mondial inscrits à la date choisie, et les monuments aujourd'hui protégés qui étaient déjà construits. Le panneau cherche un nom, une ville ou un pays, et liste les plus connus d'abord. La fiche dit ce que veut dire la date : construction, inscription ou protection. « Date incertaine » veut dire que la source ne permet pas d'être sûr que le site était là, ou déjà inscrit, ce jour-là.

Un nouveau genre de sites n'a rien à changer ici : l'API donne son nom et son explication.

## Personnalités

La ligne **Culture et médias** a un sujet par domaine : scientifiques, artistes, musiciens, écrivains, cinéma et scène, et les autres. Le panneau liste les plus connus d'abord. Deux choix changent la carte :

- **Qui** : les personnes en vie à la date choisie, ou celles de toutes les époques ;
- **Où les placer** : là où elles vivaient à cette date, ou là où elles sont nées.

Un clic sur un territoire ne garde que les siennes, dans ses frontières de ce jour-là. La fiche donne le parcours, puis ce qui n'a pas de date, puis les prix, et la carte montre alors les lieux de cette vie. Le lieu ne dit jamais la nationalité.

Un nouveau domaine n'a rien à changer ici, sauf son icône dans `icons.dart`.

## Infrastructures

La ligne **Réseaux** a un sujet par sorte, à croiser entre elles : routes, voies ferrées, gares, ports, aéroports, centrales ou câbles sous-marins. La fiche d'un aéroport ou d'une gare montre aussi ses passagers, année après année, et la ponctualité des TGV qui en partent. Le monde entier n'a que les plus grands axes et les 10 000 éléments les plus importants ; un clic sur un territoire donne tous les siens.

- Beaucoup de sources ne disent pas depuis quand une chose existe. Elle n'est alors montrée qu'à partir du jour où la source l'a vue, et un bouton mène à ce jour.
- Une ligne en pointillés existait à la dernière édition de la source, mais rien ne dit qu'elle existe encore.
- Une nouvelle sorte ou une nouvelle source n'a rien à changer ici : l'API donne les noms, les catégories et leur ordre. Une sorte inconnue a un repère ordinaire, à remplacer dans [`icons.dart`](lib/src/icons.dart).

## Événements

Chaque genre d'événements est un sujet : guerres, batailles, révolutions, traités et inventions dans **Histoire**, épidémies dans **Société**, séismes et volcans dans **Nature**. Il montre ce qui se passait à la date choisie, avec un repère par lieu touché. Les zones de conflit sont en rouge, plus foncé là où l'on se battait ce jour-là. Elles remplacent les repères des batailles et de leurs guerres. Un clic sur un repère ne garde que les événements de ce lieu. Ceux qui n'ont pas de lieu précis, comme la grippe espagnole, sont dans la liste. Un nombre de morts absent est écrit « Nombre de morts inconnu ».

La fiche d'un territoire donne les événements de toute son histoire, avec l'actualité à part ; un clic mène à leur époque sur la carte.

## Élections

Dans **Politique**, le sujet **Élections** colore la carte selon le choix arrivé en tête à la dernière élection tenue avant la date choisie, et le panneau donne le résultat complet : participation, blancs et nuls, voix et part de chaque choix. On descend comme sur le reste de la carte, du pays à la commune. La liste mène aux autres élections : en choisir une change la date. La fiche d'un territoire rappelle ses trois dernières.

- Une couleur vaut pour toute l'élection. C'est celle que donne l'API ; à défaut, le bleu du « oui », l'orange du « non », ou une couleur selon le rang dans le résultat général.
- Le gris soutenu est une égalité, ou un choix absent du résultat général. Le gris clair veut dire « aucun résultat connu ».
- La couleur ne dit pas l'écart : une commune gagnée d'une voix a la même qu'une commune unanime.
- Une élection vient du territoire où l'on est entré, sinon du pays ouvert, sinon de ceux de la carte. Celle d'un pays passe avant celle d'une de ses parties.
- Une fois un pays ouvert, la liste n'a plus que ses élections. Celles d'une partie du pays, comme un Land, attendent qu'on l'ouvre.
- Quand chaque électeur a plusieurs voix, le panneau donne leur nombre, sans le comparer aux votants.

## Liens d'un pays

La fiche d'un pays montre ce qui le lie aux autres à la date choisie : ses alliances, l'aide qu'il donne ou reçoit… **Voir sur la carte** colore ses partenaires, à la place de l'indicateur. Un clic sur une organisation donne ses membres, un clic sur un pays ouvre sa fiche. Un clic sur un média montre à qui il appartient, puis à qui appartient son propriétaire, et la flèche revient en arrière. Un nouveau lien ou une nouvelle source n'a rien à changer ici : l'API donne les noms, les unités et l'ordre.

## Noms et sources

Un territoire sans nom dans la langue choisie garde son nom dans une autre langue, l'anglais de préférence, avec la mention « Nom en anglais ». La carte cite toujours les sources de ses frontières, car certaines licences l'exigent, comme CC BY 4.0 pour Cliopatria. Le bouton d'information donne la citation entière et son lien.

## Wikipédia et Wikidata

Une fiche dont l'identifiant Wikidata (QID) est connu a deux boutons : **Wikipédia** et **Wikidata**. C'est le cas des pays, des personnes, des élus, des découvertes, des œuvres, des monuments, des sociétés, des médias et des événements, quand une source donne ce numéro. Le nom seul ne suffit jamais.

- **Wikidata** ouvre `https://www.wikidata.org/wiki/QID`, la même adresse dans toutes les langues.
- **Wikipédia** passe par `Special:GoToLinkedPage` : Wikidata ouvre l'article dans la langue de l'application, sinon en anglais, puis dans d'autres langues. Aucune adresse d'article n'est enregistrée. S'il n'y a d'article dans aucune de ces langues, Wikidata le dit.
- Une région ou une ville n'a pas de QID dans la base : il vient de la page de son drapeau ou de son blason. Sans emblème, il n'y a pas de bouton.

Pour une nouvelle fiche, ajoutez `ItemLinks(qid)` : il n'affiche rien si ce n'est pas un QID.

## Drapeaux et blasons

La fiche d'un territoire commence par le drapeau et le blason de la date choisie, avec l'auteur et la licence de l'image. Un blason n'est jamais appelé drapeau. L'application dit quand un drapeau n'est pas officiel, et quand ses dates sont inconnues : il peut alors être d'une autre époque.

## Vie politique

La fiche d'un pays dont une chambre est importée montre ses derniers scrutins et ses séances à la date choisie. Un scrutin ouvre le vote de chaque groupe et de chaque membre ; un nom ouvre ses autres votes et ses intérêts déclarés ; une séance ouvre son compte rendu, quand il est publié. L'application ne connaît aucun parlement en particulier : tout vient de l'API.

La fiche montre aussi les dernières lois et les textes en cours d'examen. Un texte ouvre son résumé, son parcours et ses scrutins, et un scrutin mène au texte voté. Quand la source ne donne pas la date d'application d'une loi, l'application le dit.

## Réseau

Des pages prennent la place de la carte. Le réseau, sous **Intérêts déclarés par les élus**, et l'hémicycle, sous **Votes au parlement**, sont dans **Politique** ; la une, sous **Actualité**, est dans **Culture et médias**. Elles montrent la même date que la carte. En haut, **Course** a sa propre année, et **Avancement** dit ce que les données couvrent aujourd'hui. Le réseau relie les personnes qui déclarent la même organisation : une société dont elles ont des parts, un ancien employeur, un organisme qu'elles dirigent. On choisit la chambre et la sorte d'intérêt.

Le dessin montre les organisations les plus déclarées, et les personnes qui en relient au moins deux ; le nombre à côté d'un nom compte toutes ses personnes. Toucher une organisation, une personne ou un groupe la met au centre, avec ce qui l'entoure. Une personne montre aussi ses intérêts déclarés et ses derniers votes. Sur un téléphone, une liste puis un arbre remplacent le dessin.

Ce sont des faits déclarés : l'application rappelle toujours qu'un intérêt ne prouve pas qu'il a pesé sur un vote. Une organisation n'est reconnue que par son nom, voir [`network.rs`](../../rust/worldincontext-api/src/network.rs).

## Hémicycle

Un scrutin, siège par siège : les couleurs sont celles des votes ou des groupes. Toucher un siège donne le nom et le vote de la personne, et la suit d'un scrutin à l'autre. La liste donne les autres scrutins du jour, et mène aux jours d'avant et d'après.

La salle a la forme que l'API donne pour la chambre : demi-cercle, bancs face à face, fer à cheval, cercle ou rangées. Une forme inconnue est dessinée en demi-cercle, et la page le dit.

Les groupes sont rangés de gauche à droite quand la source publie les places, comme l'Assemblée nationale, sinon du plus grand au plus petit. Ce n'est pas la place exacte de chacun. Un siège vide est un membre sans vote enregistré : ce n'est ni une abstention, ni un vote contre.

## Course

Les dix premiers pays selon un indicateur, année après année : **Lire** fait défiler les années, le curseur en choisit une. Toucher un pays, ou le chercher dans le classement, suit son rang, même loin derrière les dix premiers. Sa courbe mène à une année, et un bouton ouvre la carte de cette année-là quand elle existe.

- Les pays sont ceux de la carte d'aujourd'hui, pour toutes les années. Chaque chiffre est celui que la carte montre au 1er juillet.
- Un pays sans chiffre une année ne court pas cette année-là : il n'est jamais montré dernier.
- Les épidémies n'ont pas de course, car un jour ne résume pas leur année : c'est le réglage `keeps_last` de l'indicateur. Tout autre indicateur publié peut être choisi, sans rien changer ici.

## Avancement

Ce qui est enregistré pour le monde ou pour un pays, par secteur et par sujet : à jour, ancien ou à faire, avec la dernière date des données et celle de la lecture des sources. **À compléter** ne garde que ce qui manque ou date. La page s'ouvre sur le pays dont la fiche est ouverte.

- L'application ne connaît aucun sujet en particulier : un nouveau sujet de l'API s'affiche seul.
- Les pourcentages ne comptent que ce que tout pays devrait avoir. Un pays sans volcan ne perd rien.
- « À faire » veut dire qu'aucune donnée n'est enregistrée, pas qu'elle n'existe pas. Voir [`progress`](../../python/backoffice/src/worldincontext/progress/README.md).

## Une

La première page d'un jour : le vote qui a compté, les votes précédents sur le même texte, qui a changé de vote, les autres votes de la semaine et ce qui se passait dans le monde. **L'actualité de la semaine** vient de Wikipédia, à partir de 2020, avec sa licence : le jour même n'est souvent pas encore raconté. Sans vote dans les sept jours, une actualité ou un autre événement ouvre la page.

- Personne n'écrit ni ne choisit ces nouvelles. Une règle prend une motion de censure, puis un scrutin solennel, puis le texte qui a réuni le plus de votants, voir [`front.rs`](../../rust/worldincontext-api/src/front.rs). Les phrases ne disent que ce que disent les chiffres.
- Les votes sur un même texte sont retrouvés par son titre, il peut donc en manquer. Seuls les titres français sont reconnus : pour un autre pays, il faut ajouter les siens à [`front_ballots.sql`](../../contracts/worldincontext/v1/front_ballots.sql).

## Apparence

Le bouton **Apparence** choisit clair, sombre ou système, un thème, les deux couleurs, l'arrondi et les bordures. Au départ, c'est le thème Atlas, en clair ou en sombre comme le système.

- **Sans compte :** le choix est gardé sur l'appareil (`localStorage` dans un navigateur), sans cookie.
- **Avec un compte :** il est aussi enregistré dans le compte et le suit sur les autres appareils, à la connexion ou au démarrage suivant. Le choix du compte remplace celui de l'appareil. Si le compte n'a encore rien choisi, il prend celui de l'appareil.
- **Après la déconnexion :** l'appareil garde la dernière apparence.
- **Sans réseau :** un changement reste sur l'appareil. Il n'est envoyé qu'avec le changement suivant ; d'ici là, le compte garde l'ancien choix, qui revient au prochain démarrage.

Pour ajouter un thème, complétez la liste `themes` de [`config.dart`](lib/src/config.dart) : aucun écran n'est à modifier. Voir [`flutter-workspace-kit`](../flutter-workspace-kit/#créer-un-thème).

## Langues

L'application existe en anglais et en français. L'anglais est la langue par défaut : l'application s'ouvre dans la langue du système si elle est proposée, sinon en anglais. Un bouton change de langue, et le choix est gardé sur l'appareil.

- **Un texte** a le même nom dans [`app_en.arb`](lib/src/l10n/app_en.arb), la référence, et dans [`app_fr.arb`](lib/src/l10n/app_fr.arb). Le code le lit avec `texts.signOut`. `flutter pub get` écrit les classes, qui ne sont pas dans le dépôt ; après un changement, `flutter gen-l10n` les récrit.
- **Un texte avec un nombre** s'écrit avec `counted(3, texts.deaths)`, et choisit le singulier ou le pluriel de la langue. Les dates, les nombres et les rangs passent par [`format.dart`](lib/src/format.dart).
- **Une constante** ne peut pas contenir un texte : il ne changerait pas de langue.
- **Une autre langue** demande un fichier `.arb` et une ligne dans [`languages.dart`](lib/src/languages.dart).
- **Les noms** des territoires sont demandés à l'API dans la langue choisie.
- **Les noms de la base** (indicateurs, thèmes, unités, sujets, élections…) sont en français dans les réponses de l'API. L'application charge leurs traductions à l'ouverture, et les classes qui lisent ces réponses les remplacent avec `named`. Un nom sans traduction reste en français. Voir [Traduire un nom](../../python/backoffice/README.md#traduire-un-nom).
- **Restent dans la langue de leur source** : les titres des votes, des lois, des travaux et des actualités, les parcours des personnes et leurs métiers.

## Icônes et logo

Les icônes propres à l'application sont dans [`icons.dart`](lib/src/icons.dart), avec les noms des thèmes et des repères. Elles suivent les couleurs du thème, comme celles de Material. Un thème d'indicateurs ou de liens reçoit la sienne d'après son nom français, quelle que soit la langue, dans `AppIcons.ofTheme` ; renommé dans l'administration, il s'affiche sans icône. Voir [`design`](../../design/) pour en ajouter une ou changer le logo.

## Tests

```sh
flutter test
```

`test/fixtures` contient de vraies réponses de l'API. `contract_test.dart` les compare à [`openapi.json`](../../contracts/worldincontext/v1/openapi.json) : si le contrat change, il échoue jusqu'à ce qu'elles soient enregistrées de nouveau.

## Limites de cette version

- Pas de date avant notre ère : l'API ne les enregistre pas encore.
- Les contours de démonstration sont dessinés à la main.
- Le curseur connaît le début et la fin des frontières, pas les trous éventuels entre les deux.
- Ce qui vient des sources n'est pas traduit, voir [Langues](#langues).
- La liste des indicateurs est lue à l'ouverture : rechargez l'application après une publication.
- Les paquets ne sont pas signés pour les magasins d'applications.

## Licence

Apache 2.0. La police Roboto est aussi sous licence Apache 2.0.
