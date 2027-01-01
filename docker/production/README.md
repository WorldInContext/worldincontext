# Mettre en ligne

Toute l'application sur votre serveur, avec HTTPS et des mots de passe générés. Pour essayer sur votre ordinateur, prenez plutôt la [suite de développement](../README.md).

| Adresse | Qui y a accès |
|---|---|
| `https://app.mon-domaine.org` : l'application, et l'API sous `/v1/` | tout le monde |
| `http://localhost:8000/admin/` : l'administration | vous, par SSH |
| La base, le service d'e-mails et le serveur Postfix | personne depuis Internet |

## Ce qu'il faut

- Un serveur Linux avec une adresse IPv4 fixe, [Docker](https://docs.docker.com/engine/install/) et Git. La construction des images demande de la mémoire : prévoyez au moins 4 Go (estimation, à ajuster).
- Les ports 80 et 443 ouverts en entrée, et le port 25 en sortie pour les e-mails.
- Un nom de domaine. Dans son DNS, un enregistrement `A` mène de `app.mon-domaine.org` à l'adresse du serveur. N'ajoutez pas d'enregistrement `AAAA` : l'application n'est ouverte qu'en IPv4.

## Installer

```sh
git clone https://github.com/worldincontext/worldincontext && cd worldincontext/docker/production
sh setup.sh app.mon-domaine.org mon-domaine.org   # l'application, puis le domaine des e-mails
docker compose up --build --detach --wait
docker compose exec admin python manage.py createsuperuser
```

`setup.sh` écrit les secrets dans `.env`. **Gardez-en une copie en lieu sûr**, et ne le publiez jamais. Il n'existe aucun compte par défaut : la dernière commande crée le vôtre.

Le certificat HTTPS est demandé au premier démarrage, puis renouvelé tout seul. Si le navigateur affiche une erreur, `docker compose logs caddy` dit pourquoi : c'est souvent le DNS, ou le port 80 fermé.

Toutes les commandes de cette page se lancent dans `docker/production`.

## Ouvrir l'administration

Depuis votre ordinateur, laissez cette commande tourner, puis ouvrez http://localhost:8000/admin/ :

```sh
ssh -L 8000:localhost:8000 vous@app.mon-domaine.org
```

1. **Load everything**, dans [*Pipeline states*](http://localhost:8000/admin/django_data_bridge/pipelinestate/), charge les données. Cela peut prendre des heures, et l'application est vide en attendant.
2. Activez la double authentification de votre compte dans l'application : elle protège aussi l'administration.

## Envoyer les e-mails

`docker compose logs mail` affiche les enregistrements DNS à publier. Suivez ensuite [les étapes du serveur Postfix](../README.md#avec-notre-serveur-postfix) : DNS inverse, puis message d'essai.

Pour passer par [un autre service](../README.md#avec-un-autre-service), retirez `COMPOSE_PROFILES` de `.env`, ajoutez-y ses réglages, puis relancez la commande de démarrage.

## Régler

Ajoutez ces lignes à `.env`, puis relancez la commande de démarrage :

| Ligne | Effet |
|---|---|
| `SIGN_UP=closed` | Seule l'administration crée des comptes |
| `ALERT_EMAIL=moi@exemple.org` | Qui est prévenu quand une source reste en panne. Sinon, les superutilisateurs |
| `DATA_BRIDGE_DIP_API_KEY=…` | Clé des documents du Bundestag |
| `DATA_BRIDGE_SEJM_USER_AGENT=…` | Nom et contact demandés par la Diète de Pologne, comme `MonSite/1.0 (https://example.org; admin@example.org)` |
| `DATA_BRIDGE_DOWNLOADS_AHEAD=4` | Nombre de sources téléchargées pendant qu'une autre s'enregistre ; `0` pour une seule à la fois |
| `ADMIN_PORT=8001` | Autre port pour l'administration sur le serveur |

Pour [Google](../README.md#se-connecter-avec-google), l'URI de redirection est `https://app.mon-domaine.org/`.

Ne changez pas `POSTGRES_PASSWORD` après le premier démarrage : la base garde l'ancien.

## Mettre à jour

Faites d'abord une sauvegarde.

```sh
git pull
docker compose up --build --detach --wait
```

## Sauvegarder

```sh
docker compose exec -T db pg_dump -U postgres --format=custom worldincontext > "sauvegarde-$(date +%F).dump"
```

Copiez ce fichier et `.env` **ailleurs que sur le serveur**. La sauvegarde contient les adresses des comptes. Pour ne pas republier la clé DKIM dans le DNS sur un nouveau serveur, copiez aussi le volume `mail-keys`.

Pour restaurer, ici ou sur un nouveau serveur avec le même `.env`. **La base actuelle est effacée** :

```sh
docker compose down
docker compose up --build --detach --wait db
docker compose exec db dropdb -U postgres --if-exists worldincontext
docker compose exec db createdb -U postgres worldincontext
docker compose exec -T db pg_restore -U postgres --dbname=worldincontext --no-privileges --exit-on-error < sauvegarde-2027-01-31.dump
docker compose up --build --detach --wait
```

`docker compose down --volumes` efface tout, y compris la base et la clé DKIM.
