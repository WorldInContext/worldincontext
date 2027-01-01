# Lancer toute la suite avec Docker

Une commande lance la base PostGIS, l'administration Django, l'API Rust et l'application Flutter web. Python, Rust et Flutter n'ont pas besoin d'être installés. Les images sont natives sur les Mac Apple Silicon et Intel.

> **Pour le développement et la vérification des données uniquement.** Les mots de passe sont publics. Tous les ports ne sont ouverts que sur votre machine : ne changez pas `127.0.0.1` dans `compose.yaml`.

## Premier démarrage sur un Mac

1. Installez [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/), en choisissant la version Apple Silicon ou Intel, puis ouvrez-le.
2. Dans le Terminal :

   ```sh
   git clone https://github.com/worldincontext/worldincontext.git
   cd worldincontext
   docker compose up --build --detach --wait
   ```

   La première fois, comptez plusieurs minutes : tout est téléchargé et compilé. Ensuite, seul ce qui a changé est refait.

3. Ouvrez http://localhost:8090 et connectez-vous avec `admin` / `admin`. La carte reste vide tant que les données ne sont pas chargées, voir ci-dessous.

| Adresse | Contenu |
|---|---|
| http://localhost:8090 | L'application, compte `admin` / `admin` |
| http://localhost:8000 | L'administration, compte `admin` / `admin` |
| http://localhost:8080/v1/openapi.json | L'API |
| `localhost:5433` | PostgreSQL, base `worldincontext`, compte `postgres` / `postgres` |

## Charger les données

1. Dans l'[administration](http://localhost:8000/admin/django_data_bridge/pipelinestate/), cliquez sur **Load everything**, puis confirmez.
2. La page d'avancement montre ce qui est fait, ce qui est en cours et le temps restant. Elle se recharge seule. Le service `worker` télécharge et enregistre les sources. Comptez plusieurs heures pour tout : environ huit et demie sur un Mac récent, fin 2026. Les données déjà chargées se consultent sans attendre la fin.
3. Rechargez l'application, reconnectez-vous et choisissez *Frontières de référence*, *Régions, Länder et États* ou *Départements, Kreise et comtés*. Les communes s'ouvrent depuis la fiche de leur département. Certains territoires anciens n'ont pas de nom français connu : l'application les affiche sans nom.

Si une source est indisponible, les autres sont chargées quand même, et elle est réessayée plus tard.

La même chose en ligne de commande : `docker compose exec admin python manage.py run_pipeline --all`.

### Ensuite, tout se met à jour seul

Le service `scheduler` vérifie toutes les cinq minutes ce qui est dû : chaque source a [son rythme](../python/backoffice/README.md#garder-les-données-à-jour). Seul ce qui a changé est enregistré, et l'ancienne version est gardée. La [liste des sources](http://localhost:8000/admin/django_data_bridge/pipelinestate/) montre la dernière mise à jour, la prochaine, et signale les échecs et les retards.

**Vous avez déjà une base ?** Ne l'effacez pas. Relancez `docker compose up --build --detach --wait` : les sources déjà chargées se mettent à jour toutes seules. Cliquez une fois sur **Load everything** pour ajouter celles qui manquent, y compris les futures.

Les sources, leurs licences et leurs limites sont décrites dans le [back-office](../python/backoffice/README.md#les-frontières).

## Vérifier les données

**Dans l'administration :** *Runs* donne le nombre de faits créés, modifiés et mis de côté. *Issues* explique pourquoi un fait a été mis de côté.

**Sur la carte :** l'application remonte jusqu'en 1950. Pour une date plus ancienne, interrogez l'API ou la base.

```sh
token=$(curl --silent --json '{"username": "admin", "password": "admin"}' http://localhost:8080/v1/auth/login \
  | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
curl --header "Authorization: Bearer $token" "http://localhost:8080/v1/map?at=1815-07-01&perspective=reference&indicator=population&language=en"
```

**En SQL :** ouvrez la base avec `docker compose exec db psql -U postgres worldincontext`.

```sql
-- Le nombre de contours, par perspective et par source
SELECT perspective.key, geometry.source, count(*)
FROM geography_geometryversion AS geometry
JOIN geography_perspective AS perspective ON perspective.id = geometry.perspective_id
WHERE geometry.known_to IS NULL
GROUP BY 1, 2;
```

`docker compose exec admin python manage.py demo` ajoute un petit jeu d'essai dans une perspective à part, `demo` : des contours dessinés à la main et la population de la France en 1980 et 2020.

## Au quotidien

Lancez ces commandes à la racine du dépôt.

| Besoin | Commande |
|---|---|
| Démarrer, ou appliquer une mise à jour du code | `docker compose up --build --detach --wait` |
| Voir l'état des services | `docker compose ps --all` |
| Lire les journaux, par exemple ceux de l'API | `docker compose logs --follow api` |
| Lancer une commande Django | `docker compose exec admin python manage.py <commande>` |
| Arrêter, en gardant les données | `docker compose down` |
| **Effacer toute la base** | `docker compose down --volumes` |

Le code Python est partagé avec le conteneur : l'administration, le `worker` et le `scheduler` se rechargent dès qu'un fichier change. Pour Rust, Flutter ou une nouvelle migration, relancez la commande de démarrage.

`migrate` et `api-access` s'arrêtent une fois leur travail terminé : l'état `Exited (0)` est normal.

## Se connecter avec Google

1. Dans la [console Google Cloud](https://console.cloud.google.com/auth/clients), créez un client OAuth de type *Application Web*. Dans *URI de redirection autorisés*, mettez `http://localhost:8090/`, avec la barre finale.
2. Dans l'administration, ajoutez une [Social application](http://localhost:8000/admin/socialaccount/socialapp/add/) : *Provider* Google, *Name* `Google`, puis l'identifiant et le secret du client. Laissez *Provider ID* vide et *Settings* à `{}`.
3. Rechargez http://localhost:8090 : le bouton **Continuer avec Google** apparaît. Utilisez bien `localhost`, pas `127.0.0.1`.

La première connexion crée un compte sans droits d'administration. Pour ouvrir plutôt un compte qui existe déjà, voir [les comptes reliés](../rust/rust-django-auth/README.md#services-externes).

Tout le monde peut créer un compte. Pour l'interdire, écrivez `SIGN_UP=closed` dans `.env`, puis relancez la commande de démarrage.

## Envoyer de vrais e-mails

L'application propose un lien de connexion et un mot de passe oublié. Au départ, aucun message ne part : ouvrez-le dans l'administration, dans les [*missives*](http://localhost:8000/admin/django_pymissive/missive/), et copiez son lien.

Pour de vrais envois, il y a deux possibilités. Dans les deux cas, écrivez les réglages dans un fichier `.env` à la racine, à ne jamais versionner, puis relancez la commande de démarrage. Le texte des messages n'est alors plus gardé dans l'administration.

> **Cette suite n'est pas prête à être mise en ligne.** Le compte `admin` / `admin`, les mots de passe de la base et les secrets par défaut, dont `EMAIL_API_SECRET`, sont publics. Ces réglages servent à essayer les envois. Pour un serveur, voir [Mettre en ligne](production/README.md).

### Avec notre serveur Postfix

Le service `mail` livre lui-même les messages, signés avec DKIM. Il n'en reçoit aucun et n'a pas de port sur votre machine.

```sh
COMPOSE_PROFILES=smtp
EMAIL_PROVIDER=smtp
MAIL_DOMAIN=mon-domaine.org
EMAIL_SENDER=bonjour@mon-domaine.org  # une adresse de ce domaine
APP_URL=https://app.mon-domaine.org/  # l'adresse de l'application, où mènent les liens
```

**Il faut un serveur avec une adresse IP fixe et un nom de domaine.** Depuis un ordinateur personnel, les messages ne partent en général pas : la plupart des box bloquent le port 25, et Gmail ou Outlook refusent les adresses des particuliers.

1. Vérifiez que l'hébergeur autorise les connexions sortantes vers le port 25. Beaucoup le ferment par défaut et l'ouvrent sur demande.
2. `docker compose logs mail` affiche les enregistrements à publier dans le DNS du domaine : adresse du serveur, SPF, DKIM et DMARC. Gardez les enregistrements SPF et DMARC existants, s'il y en a, et complétez-les.
3. Chez l'hébergeur, réglez le DNS inverse de l'adresse IP sur `mail.mon-domaine.org`, ou sur la valeur de `MAIL_HOST` si vous l'avez choisie.
4. Envoyez-vous un message d'essai avec `docker compose exec mail send-test moi@exemple.org`, puis regardez dans les détails du message reçu que SPF, DKIM et DMARC sont acceptés. S'il n'arrive pas, `docker compose logs mail` dit pourquoi.

Le service `mail` peut tourner seul, par exemple pour cet essai : `docker compose up --build --detach mail`, avec seulement `MAIL_DOMAIN` dans `.env`.

La clé DKIM est dans le volume `mail-keys` : si vous l'effacez, il faut publier la nouvelle. Dans l'administration, un message « envoyé » a été remis à Postfix ; la suite est dans `docker compose logs mail`. Un message qui ne peut pas être livré est abandonné après une heure.

### Avec un autre service

N'importe quel serveur SMTP convient :

```sh
EMAIL_PROVIDER=smtp
EMAIL_SENDER=bonjour@mon-domaine.org  # une adresse acceptée par ce serveur
SMTP_HOST=smtp.example.org
SMTP_PORT=587
SMTP_SECURITY=starttls  # ou tls, souvent avec le port 465
SMTP_USER=…
SMTP_PASSWORD=…
```

Pymissive connaît aussi Brevo (`EMAIL_PROVIDER=brevo` et `BREVO_EMAIL_API_KEY`) et Scaleway (`EMAIL_PROVIDER=scaleway`, `SCALEWAY_SECRET_ACCESS_KEY` et `SCALEWAY_PROJECT_ID`).

### Être prévenu des pannes de sources

Ajoutez votre adresse à `.env` : `ALERT_EMAIL=moi@exemple.org`. Un e-mail part quand une source reste en panne 3 jours. Sans cette ligne, il va aux superutilisateurs, ici `admin@example.com`, qui n'existe pas.

## Se passer de la connexion

Sur le web, recharger la page déconnecte. Pour l'éviter pendant vos vérifications, écrivez `AUTH=off-in-container` dans un fichier `.env` à la racine, puis relancez la commande de démarrage. Les appels à l'API n'ont alors plus besoin de jeton.

## En cas de problème

- **`port is already allocated`** : un autre programme utilise ce port. Créez un fichier `.env` à la racine avec un autre numéro, par exemple `ADMIN_PORT=8001`. Les autres variables sont `WEB_PORT`, `API_PORT` et `DB_PORT`.
- **La construction s'arrête sans erreur claire**, souvent pendant `flutter build web` : donnez plus de mémoire à Docker Desktop, dans *Settings > Resources*.
- **Un service ne démarre pas** : `docker compose logs <service>` donne la raison.

## Fonctionnement

`migrate` crée la base, ses tables et le compte `admin`. `api-access` crée ensuite deux comptes PostgreSQL pour l'API : `wic_api`, qui lit seulement les colonnes du [manifeste](../contracts/worldincontext/README.md), et `wic_auth`, qui sert à la connexion et à la création de compte. L'application ne parle qu'à l'API. `wic_api` a aussi ses propres réglages PostgreSQL, adaptés à ses lectures sur un disque SSD : ils passent avant ceux du serveur, et ne changent rien pour les imports.

`emails` reçoit les demandes d'e-mails de l'API. Il n'a pas de port sur votre machine, et refuse tout appel sans le secret `EMAIL_API_SECRET`. `mailer` envoie ensuite les messages.

`worker` exécute les imports, demandés dans l'administration ou par `scheduler`. Les fichiers téléchargés sont gardés dans `python/backoffice/media`.
