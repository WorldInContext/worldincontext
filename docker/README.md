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

3. Ouvrez http://localhost:8090 et connectez-vous avec `admin` / `admin`. La carte reste vide tant que les frontières ne sont pas importées, voir ci-dessous.

| Adresse | Contenu |
|---|---|
| http://localhost:8090 | L'application, compte `admin` / `admin` |
| http://localhost:8000 | L'administration, compte `admin` / `admin` |
| http://localhost:8080/v1/openapi.json | L'API |
| `localhost:5433` | PostgreSQL, base `worldincontext`, compte `postgres` / `postgres` |

## Importer les frontières

1. Dans l'[administration](http://localhost:8000/admin/django_data_bridge/pipelinestate/), cochez *Frontières actuelles* et *Frontières historiques*. Une fois ces imports finis, lancez de même les trois *Frontières officielles* (France, Allemagne, États-Unis) puis *Noms français*.
2. Choisissez l'action *Run the selected pipelines*, puis cliquez sur *Run*. Le service `worker` télécharge les sources et les enregistre en quelques minutes.
3. Suivez l'avancement dans [*Runs*](http://localhost:8000/admin/django_data_bridge/run/). Le choix de la meilleure source et le calcul des fusions et scissions démarrent seuls à la fin.
4. Rechargez l'application, reconnectez-vous et choisissez *Frontières de référence*. Certains territoires anciens n'ont pas de nom français connu : l'application les affiche sans nom.

La même chose en ligne de commande :

```sh
docker compose exec admin python manage.py run_pipeline natural-earth cliopatria ign-france wikidata-names
docker compose exec admin python manage.py run_pipeline insee-population destatis-population census-population world-bank-population
```

Puis les frontières officielles de l'Allemagne et des États-Unis :

```sh
docker compose exec admin python manage.py run_pipeline bkg-germany census-united-states
```

Enfin les régions, les départements et leurs équivalents, qui apparaissent comme deux autres points de vue dans l'application :

```sh
docker compose exec admin python manage.py run_pipeline ign-france-divisions bkg-germany-divisions census-united-states-divisions
```

Les sources, leurs licences et leurs limites sont décrites dans le [back-office](../python/backoffice/README.md#les-frontières).

## Vérifier les données

**Dans l'administration :** *Runs* donne le nombre de faits créés, modifiés et mis de côté. *Issues* explique pourquoi un fait a été mis de côté.

**Sur la carte :** l'application remonte jusqu'en 1950. Pour une date plus ancienne, interrogez l'API ou la base.

```sh
token=$(curl --silent --json '{"username": "admin", "password": "admin"}' http://localhost:8080/v1/auth/login \
  | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
curl --header "Authorization: Bearer $token" "http://localhost:8080/v1/map?at=1815-07-01&perspective=reference&domain=population&language=en"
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

Le code Python est partagé avec le conteneur : l'administration et le `worker` se rechargent dès qu'un fichier change. Pour Rust, Flutter ou une nouvelle migration, relancez la commande de démarrage.

`migrate` et `api-access` s'arrêtent une fois leur travail terminé : l'état `Exited (0)` est normal.

## Se passer de la connexion

Sur le web, recharger la page déconnecte. Pour l'éviter pendant vos vérifications, écrivez `AUTH=off-in-container` dans un fichier `.env` à la racine, puis relancez la commande de démarrage. Les appels à l'API n'ont alors plus besoin de jeton.

## En cas de problème

- **`port is already allocated`** : un autre programme utilise ce port. Créez un fichier `.env` à la racine avec un autre numéro, par exemple `ADMIN_PORT=8001`. Les autres variables sont `WEB_PORT`, `API_PORT` et `DB_PORT`.
- **La construction s'arrête sans erreur claire**, souvent pendant `flutter build web` : donnez plus de mémoire à Docker Desktop, dans *Settings > Resources*.
- **Un service ne démarre pas** : `docker compose logs <service>` donne la raison.

## Fonctionnement

`migrate` crée la base, ses tables et le compte `admin`. `api-access` crée ensuite deux comptes PostgreSQL pour l'API : `wic_api`, qui lit seulement les colonnes du [manifeste](../contracts/worldincontext/README.md), et `wic_auth`, qui sert à la connexion. L'application ne parle qu'à l'API.

`worker` exécute les imports demandés dans l'administration. Les fichiers téléchargés sont gardés dans `python/backoffice/media`.
