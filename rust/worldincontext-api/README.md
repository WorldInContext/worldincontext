# worldincontext-api

L'API que consomme le client Flutter : une carte à une date, et ce qu'on peut y ouvrir. Elle lit la base du [back-office Django](../../python/backoffice/) et n'y écrit que les comptes et leurs connexions.

## Lancer

Pour lancer tout le produit sans rien installer d'autre que Docker, voir [`docker`](../../docker/README.md). Sinon :

Préparez la base avec `migrate`, puis `demo` ou les vraies frontières (perspective `reference`), comme dans [`python/backoffice`](../../python/backoffice/). Puis, depuis la racine du dépôt :

```sh
export DATABASE_URL=postgres://postgres:postgres@localhost/worldincontext
AUTH=off cargo run --manifest-path rust/Cargo.toml -p worldincontext-api
curl "http://127.0.0.1:8080/v1/map?at=1980-06-01&perspective=demo&indicator=population&language=fr"
```

`AUTH=off` supprime la connexion : la carte s'ouvre sans jeton et les routes `/v1/auth` n'existent pas. L'API refuse alors d'écouter ailleurs que sur votre machine. Ne placez jamais de proxy devant une API lancée ainsi.

Dans un conteneur, l'API doit écouter sur `0.0.0.0`. Utilisez alors `AUTH=off-in-container`, et publiez le port sur votre machine seulement : `127.0.0.1:8080:8080`, pas `8080:8080`.

| Variable | Rôle | Défaut |
|---|---|---|
| `DATABASE_URL` | Base à lire | obligatoire |
| `AUTH_DATABASE_URL` | La même base, avec le compte qui connecte les utilisateurs | `DATABASE_URL` |
| `AUTH` | `required`, ou `off` et `off-in-container` pour le développement local | `required` |
| `SIGN_UP` | `open` laisse chacun créer un compte ; `closed` réserve cela à l'administration | `closed` |
| `EMAIL_API_URL` | Adresse interne de Django qui [envoie les liens](../rust-django-auth/README.md#liens-par-e-mail) | aucune : pas de lien |
| `EMAIL_API_SECRET` | Le secret partagé avec Django, de 32 caractères ou plus | aucun |
| `LISTEN` | Adresse d'écoute | `127.0.0.1:8080` |
| `ALLOWED_ORIGINS` | Origines des clients web, séparées par des virgules | aucune |
| `CLIENT_IP_HEADER` | En-tête où votre proxy écrit l'adresse du client, par exemple `x-real-ip` | aucun |
| `CATALOG` | Chemin du catalogue | `contracts/worldincontext/v1/catalog.toml` |
| `RUST_LOG` | Filtre des journaux | `info` |

## Mettre en ligne

La [suite de production](../../docker/production/README.md) fait déjà tout ceci. Pour une autre installation :

1. Créez deux comptes PostgreSQL limités, pour qu'aucune requête de l'API ne puisse lire les mots de passe. Ces commandes affichent les droits à leur accorder :

   ```sh
   cargo run --manifest-path rust/Cargo.toml -p worldincontext-api -- grants wic_lecture          # DATABASE_URL
   cargo run --manifest-path rust/Cargo.toml -p worldincontext-api -- auth-grants wic_connexion   # AUTH_DATABASE_URL
   cargo run --manifest-path rust/Cargo.toml -p worldincontext-api -- sign-up-grants wic_connexion   # en plus, avec SIGN_UP=open
   cargo run --manifest-path rust/Cargo.toml -p worldincontext-api -- email-grants wic_connexion   # en plus, avec EMAIL_API_URL
   ```

2. Placez l'API derrière un proxy HTTPS : elle ne chiffre pas elle-même, et les mots de passe y transitent.
3. Faites écrire l'adresse du client par ce proxy, qui doit remplacer la valeur reçue, et indiquez l'en-tête dans `CLIENT_IP_HEADER`. Sinon tous les utilisateurs partagent la même limite d'essais.
4. Supprimez le compte de développement `admin` / `admin`.

## Ordre des chiffres

Dans une fiche, les chiffres de la source de référence viennent en premier (`role` vaut `reference`), puis ceux des autres sources (`enrichment` ou `validation`). `source.authority` dit si la source est officielle pour ce territoire. L'ordre vient de l'administration de Django et change sans redémarrer l'API.

## Connexion

```sh
curl -H "Content-Type: application/json" -d '{"username": "admin", "password": "admin"}' http://127.0.0.1:8080/v1/auth/login
curl -H "Authorization: Bearer <access_token>" "http://127.0.0.1:8080/v1/queries/perspectives"
```

Les comptes sont ceux du back-office. Tous les comptes actifs lisent les mêmes données. Le fonctionnement des jetons, l'ajout de Google et la création de compte sont décrits dans [`rust-django-auth`](../rust-django-auth/).

## Routes

| Route | Contenu |
|---|---|
| `POST /v1/auth/login` | Connexion, avec `username` et `password` |
| `GET /v1/auth/options` | Si l'on peut créer un compte, et les services proposés, comme Google |
| `POST /v1/auth/signup` | Création d'un compte, avec `username` et `password` |
| `POST /v1/auth/password` | Changement de mot de passe, avec `current_password` et `new_password` |
| `POST /v1/auth/providers/{id}/authorize` | L'adresse du service à ouvrir |
| `POST /v1/auth/providers/{id}/login` | Connexion au retour du service |
| `POST /v1/auth/refresh` | Nouveaux jetons, avec `refresh_token` |
| `POST /v1/auth/logout` | Déconnexion, avec `refresh_token` |
| `GET /v1/indicators` | Les indicateurs publiés qui ont des chiffres, dans l'ordre : nom, thème, unité, décimales et couleurs |
| `GET /v1/map?at&perspective&indicator&language&within` | Les territoires de ce jour, en GeoJSON, avec le chiffre de l'indicateur et ce qui s'ouvre. `within` ne garde que les parties d'un territoire |
| `GET /v1/timeline?perspective&indicator` | La période couverte par les frontières, celles où l'indicateur a des chiffres, et le jour à montrer en premier |
| `GET /v1/territories/{id}?at&language` | La fiche : noms, puis chiffres et sources de chaque indicateur |
| `GET /v1/territories/{id}/ranks?at&perspective&within` | Le rang du territoire pour chaque indicateur, 1 pour le chiffre le plus élevé, et le nombre de territoires classés. `within` compare les parties d'un territoire |
| `GET /v1/territories/{id}/government?at` | Qui gouverne ce jour-là : les fonctions, leurs titulaires, le code qui mène à leur carrière et les sources qui le disent |
| `GET /v1/territories/{id}/emblems?at` | Les drapeaux et blasons de ce jour, avec l'image, son auteur et sa licence |
| `GET /v1/territories/{id}/wikidata?at` | L'identifiant Wikidata du territoire ce jour-là, qui mène à ses articles dans toutes les langues |
| `GET /v1/territories/{id}/parliament?at` | Les assemblées du territoire : derniers scrutins et séances autour de ce jour |
| `GET /v1/ballots/{id}` | Un scrutin : résultat, position des groupes et vote de chacun |
| `GET /v1/territories/{id}/laws?at` | Les 50 dernières lois à cette date, et les textes en cours d'examen qui ont bougé depuis six mois |
| `GET /v1/chambers/{chamber}/texts/{code}` | Un texte : statut, résumé, étapes de son parcours et scrutins des deux chambres |
| `GET /v1/people/{scheme}/{code}` | Le nom d'une personne qui vote, déclare ses intérêts ou dirige, à partir de son code |
| `GET /v1/people/{scheme}/{code}/votes?until` | Les 100 derniers votes d'une personne |
| `GET /v1/people/{scheme}/{code}/career?at` | Les fonctions et les études d'une personne, avec leurs dates. Rien d'autre sur elle |
| `GET /v1/chambers/{chamber}/sittings/{sitting}/report?after` | Le compte rendu d'une séance, par pages |
| `GET /v1/companies?at&perspective&territory_id&limit` | Les sociétés de ce jour, là où était leur siège, les plus grandes d'abord |
| `GET /v1/companies/{id}` | Toute l'histoire d'une société, avec la source de chaque fait |
| `GET /v1/institutions?at&perspective&territory_id&limit` | Les lieux de pouvoir de ce jour, dans la même forme que les sociétés |
| `GET /v1/institutions/{id}` | Toute l'histoire d'une institution |
| `GET /v1/events?at` | Ce qui se passait dans le monde ce jour-là : épidémies, guerres, batailles, révolutions, traités, inventions et éruptions, avec leurs lieux et leurs sources ; et les séismes des 365 jours précédents |
| `GET /v1/conflict-zones?at` | Où l'on se battait autour de ce jour, guerre par guerre, en GeoJSON |
| `GET /v1/territories/{id}/events?at&perspective` | Les événements de toute l'histoire d'un territoire, dans ses frontières de ce jour |
| `GET /v1/heritage?at&kind` | Le patrimoine de ce jour, d'un genre : `world-heritage` ou `monument`, les plus connus d'abord |
| `GET /v1/heritage/{id}?at` | La fiche d'un site : dates, protections et source |
| `GET /v1/biographies?at&perspective&domain&place&period&territory_id` | Les personnalités d'un domaine, en vie ce jour-là ou de tout temps (`period=all`), là où elles vivaient ou sont nées (`place=birth`) |
| `GET /v1/biographies/{code}` | La fiche d'une personne : études, travail, prix, avec leurs lieux et leurs dates, puis ses découvertes et ses œuvres |
| `GET /v1/creations?at&perspective&domain&period&territory_id` | Les découvertes ou les œuvres d'un domaine, avec leurs auteurs : toutes celles faites avant ce jour, celles des dix dernières années (`period=decade`) ou de tout temps (`period=all`) |
| `GET /v1/creations/{code}` | Une découverte ou une œuvre, par son code |
| `GET /v1/infrastructure-kinds` | Les types d'infrastructures : routes, voies ferrées, gares, ports, aéroports, centrales |
| `GET /v1/infrastructures?at&kind&perspective&territory_id&limit` | Celles d'un type, un jour donné, dans le monde ou dans un territoire : des points, les plus grands d'abord, ou des tracés simplifiés, avec leurs sources |
| `GET /v1/infrastructures/{record}/figures?at` | Ce qui est compté dans un aéroport ou une gare ce jour-là, avec sa source, et un total par an |
| `GET /v1/elections` | Les élections et les référendums connus, avec leur résultat général et leurs sources |
| `GET /v1/elections/{code}/map?at&perspective&within` | Qui est arrivé en tête dans chaque territoire d'une carte |
| `GET /v1/elections/{code}/territories/{id}` | Le résultat complet dans un territoire |
| `GET /v1/territories/{id}/elections?at` | Les élections d'un territoire jusqu'à ce jour |
| `GET /v1/topics` | Le menu de l'application : chaque sujet, avec son secteur et sa ligne |
| `GET /v1/freshness` | La fraîcheur de chaque source : quand elle a été lue, jusqu'à quel jour elle va pour chaque sujet, et la date de la copie si elle ne répondait pas |
| `GET /v1/search?text&at&language&perspective&kind` | Ce qui porte ce nom : pays, régions, villes, personnes, lois, sociétés et lieux de pouvoir, le meilleur d'abord, et où le montrer sur la carte |
| `GET /v1/progress?perspective&language` | Ce qui est connu de chaque pays d'aujourd'hui, sujet par sujet : combien de pays, combien à jour, et quand chaque source a été lue |
| `GET /v1/territories/{id}/progress` | Les sujets connus d'un pays, avec leurs dates, leurs niveaux et leurs sources. Un sujet absent n'a pas de donnée |
| `GET /v1/links/{kind}/{key}?at&language` | Ce qui lie un pays (`territory` et son identifiant) ou une organisation (`organization`) aux autres : alliances, sanctions, aide, commerce, réfugiés… avec leurs sources. Avec `monument` et une `links_key`, qui le possède, le gère ou l'a construit |
| `GET /v1/queries/perspectives` | Les perspectives proposées pour la carte |
| `GET /v1/queries/translations?language=en` | Ce qu'il faut afficher dans une autre langue à la place des textes français des autres réponses |
| `GET /v1/openapi.json` | Le [contrat complet](../../contracts/worldincontext/v1/openapi.json) |
| `GET /healthz` | L'état du service |

Toutes les autres routes demandent un jeton, sauf `openapi.json`, `healthz` et celles de `/v1/auth`. Changer de mot de passe en demande un aussi.

Pour le client :

- N'écrivez aucun code d'indicateur dans le client : un administrateur en ajoute, en retire et change leur affichage. Un indicateur retiré répond 404 `unknown_indicator`.
- Les noms, les définitions et les notes des réponses sont en français. Pour une autre langue, chargez `queries/translations` une fois, puis cherchez-y chaque texte au moment de l'afficher. Un texte absent se montre tel quel.
- `divisions` dit en quoi un territoire est découpé ce jour-là : ses régions, ses communes… Redemandez la carte avec la perspective donnée et `within` égal à son `territory_id`. Une perspective `by_parent` a trop de contours pour une seule carte : sans `within`, elle répond 400 `within_required`, donc ne la proposez pas au départ.
- Un territoire est cliquable si `opens_profile` est vrai : au moins un indicateur a un chiffre, même plus ancien. Il l'est aussi si `open_domains` contient `government` : ses dirigeants sont connus, avec ou sans chiffre, ou `emblems` : son drapeau de ce jour est connu. `coverage` ne concerne que l'indicateur de la carte et sert à l'affichage.
- `figure` est le premier chiffre de la fiche, s'il est un total dans l'unité de l'indicateur. S'il est nul, dites qu'il n'y a pas de chiffre.
- `last_day` est rempli quand tous les chiffres d'un indicateur s'arrêtent avant la date demandée. Ceux donnés sont alors de ce jour-là : dites qu'ils sont plus anciens. Un trou entre deux périodes reste vide.
- `start_day` est le jour le plus récent où plus de la moitié du meilleur nombre de territoires a un chiffre. Il se calcule à partir des données.
- Dans `government`, plusieurs personnes pour une fonction qui n'est pas partagée (`is_shared` faux) veulent dire que les sources se contredisent, ou que la date du changement est mal connue : montrez-les toutes. Une liste vide veut dire « non documenté », pas « personne ».
- Dans `emblems`, montrez l'auteur et la licence de chaque image : la plupart l'exigent. Un blason (`coat-of-arms`) n'est pas un drapeau. Quand une borne de `period` est `unknown`, dites que l'emblème peut être d'une autre époque. Quand `is_unofficial` est vrai, dites-le aussi.
- Dans `links`, `name` dit le lien dans le sens du groupe. Avec une unité, `period` est la période des valeurs : montrez-la, elle peut être plus ancienne que la date demandée. Une liste vide veut dire « non documenté ». La `page` d'un partenaire mène à sa fiche de société, ou au monument sur la carte. Montrez la `note` de chaque source : elle dit ce qui manque.
- L'API vérifie de nouveau à l'ouverture. Une fiche refusée répond 404 `profile_unavailable`, sans dire si des données existent. Cela peut arriver entre l'affichage et le clic.
- `names` est vide si le nom n'existe pas dans la langue demandée. `other_names` donne alors ceux des autres langues : affichez-les avec leur langue.
- Dans `elections`, `leading` a plusieurs choix s'ils sont à égalité, et arriver en tête ne veut pas dire être élu. Les parts se calculent sur `expressed`. Si `blank` et `spoiled` sont nuls, la source les compte ensemble : leur somme est `voters - expressed`. Là où chacun a plusieurs voix, comme en Bavière, `expressed` dépasse `voters` et n'en est pas une part. Une réponse 404 `result_not_found` veut dire que rien n'est connu, pas que personne n'a voté.
- Affichez `context.sources` et `context.figure_sources` sur la carte : certaines licences l'exigent.
- La perspective est obligatoire et doit être indiquée à l'utilisateur.
- Une fiche peut avoir plusieurs chiffres pour le même indicateur, un par source. Ils ne mesurent pas toujours la même chose : ne les additionnez pas.
- `value` est une chaîne, pour rester exacte. Si elle est nulle, `status` dit pourquoi : n'affichez jamais zéro à la place.

## Limites de cette version

- Pas de tuiles vectorielles ni de simplification : la carte renvoie les contours complets.
- La carte cite les sources de ses contours, mais n'indique pas celle de chacun.
- L'API montre toujours les meilleures connaissances actuelles : pas encore de paramètre `known_at`.
- Les noms des indicateurs et des unités sont dans une seule langue, celle de l'administration. `language` ne change que les noms des territoires.
- Seules les données publiques sont servies.

## Licence

Apache 2.0.
