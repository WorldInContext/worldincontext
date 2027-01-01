# Mettre en ligne

Toute l'application sur votre serveur, avec HTTPS et des mots de passe générés. Pour essayer sur votre ordinateur, prenez plutôt la [suite de développement](../README.md).

| Adresse | Qui y a accès |
|---|---|
| `https://app.mon-domaine.org` : l'application, et l'API sous `/v1/` | tout le monde |
| `http://localhost:8000/admin/` : l'administration | vous, par SSH |
| La base, le service d'e-mails et le serveur Postfix | personne depuis Internet |

## Ce qu'il faut

- Un serveur Linux avec une adresse IPv4 fixe, [Docker](https://docs.docker.com/engine/install/) et Git. Prévoyez 8 Go de mémoire au moins et 100 Go de disque : la base fait environ 14 Go, et il faut la place d'une deuxième pendant une restauration.
- Les ports 80 et 443 ouverts en entrée, et le port 25 en sortie pour les e-mails.
- Un stockage compatible S3 **chez un autre hébergeur**, pour les sauvegardes.
- Un nom de domaine. Dans son DNS, un enregistrement `A` mène de `app.mon-domaine.org` à l'adresse du serveur. N'ajoutez pas d'enregistrement `AAAA` : l'application n'est ouverte qu'en IPv4.

## Installer

```sh
git clone https://github.com/worldincontext/worldincontext && cd worldincontext/docker/production
sh setup.sh app.mon-domaine.org mon-domaine.org   # l'application, puis le domaine des e-mails
docker compose up --build --detach --wait
docker compose exec admin python manage.py createsuperuser
```

`setup.sh` écrit les secrets dans `.env`, et règle PostgreSQL pour la mémoire du serveur. **Gardez-en une copie en lieu sûr**, et ne le publiez jamais. Il n'existe aucun compte par défaut : la dernière commande crée le vôtre.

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
| `TIME_ZONE=America/Montreal` | Fuseau horaire de l'administration. Sinon, celui de Paris |
| `DATA_BRIDGE_DIP_API_KEY=…` | Clé des documents du Bundestag |
| `DATA_BRIDGE_SEJM_USER_AGENT=…` | Nom et contact demandés par la Diète de Pologne, comme `MonSite/1.0 (https://example.org; admin@example.org)` |
| `DATA_BRIDGE_DOWNLOADS_AHEAD=4` | Nombre de sources téléchargées pendant qu'une autre s'enregistre ; `0` pour une seule à la fois |
| `DB_SHARED_BUFFERS=…`, `DB_CACHE_SIZE=…` | Mémoire de PostgreSQL : un quart et la moitié de celle du serveur. À changer si vous changez de serveur |
| `ADMIN_PORT=8001` | Autre port pour l'administration sur le serveur |

Pour [Google](../README.md#se-connecter-avec-google), l'URI de redirection est `https://app.mon-domaine.org/`.

Ne changez ni `POSTGRES_PASSWORD` ni `BACKUP_PASSWORD` après le premier démarrage : la base et les sauvegardes gardent l'ancien.

## Mettre à jour

```sh
docker compose exec backup database.sh now   # une sauvegarde d'abord
git pull
docker compose up --build --detach --wait
```

## Sauvegarder

`backup` sauvegarde chaque nuit, à 3 h UTC, la base, les fichiers des sources, la clé DKIM et `.env`. Tout est chiffré par [restic](https://restic.net). Il garde 7 jours, 4 semaines et 6 mois. Le premier du mois, il essaie aussi une restauration dans une base à part.

Sans réglage, les sauvegardes restent **sur le serveur, et disparaissent avec lui**. Créez un espace de stockage (*bucket*) compatible S3 chez un autre hébergeur, puis ajoutez-le à `.env` et relancez la commande de démarrage :

| Ligne | Effet |
|---|---|
| `BACKUP_REPOSITORY=s3:https://s3.fr-par.scw.cloud/mon-bucket` | Où écrire. L'adresse est celle donnée par l'hébergeur |
| `BACKUP_ACCESS_KEY=…`, `BACKUP_SECRET_KEY=…` | Les clés de ce stockage |
| `BACKUP_TIME=03:00` | L'heure, en UTC |
| `BACKUP_PING_URL=https://…` | Adresse appelée après chaque réussite. Un service de surveillance, comme [Healthchecks](https://healthchecks.io), vous écrit quand l'appel n'arrive pas |

**Gardez `BACKUP_PASSWORD` et ces trois lignes ailleurs que sur le serveur** : sans elles, aucune sauvegarde ne s'ouvre.

```sh
docker compose exec backup database.sh now    # sauvegarder maintenant
docker compose exec backup database.sh list   # voir les sauvegardes
docker compose exec backup database.sh try    # essayer une restauration, sans toucher à la base
docker compose exec backup database.sh env    # afficher le .env sauvegardé
docker compose logs backup                    # voir ce qui a échoué
```

Après 26 heures sans sauvegarde réussie, `docker compose ps` montre `backup` comme `unhealthy`. Sans `BACKUP_PING_URL`, personne n'est prévenu.

## Restaurer

Ici, ou sur un nouveau serveur avec le même `.env`. **La base actuelle est remplacée** une fois la restauration terminée, et les fichiers de la même sauvegarde sont remis avec elle. Une sauvegarde interrompue n'est jamais restaurée :

```sh
docker compose down
docker compose up --build --detach --wait db
docker compose run --rm --build --no-deps backup restore   # ou restore <date de la liste>
docker compose up --build --detach --wait
```

## Apporter la base de votre ordinateur

Pour éviter un chargement complet sur le serveur. Les deux doivent avoir la même version du code. Sur l'ordinateur, à la racine du dépôt :

```sh
docker compose exec -T db pg_dump -U postgres --format=custom --exclude-extension=postgis worldincontext > base.dump
scp base.dump vous@app.mon-domaine.org:
```

Sur le serveur. **La base actuelle est remplacée** :

```sh
docker compose down
docker compose up --build --detach --wait db
docker compose run --rm --build --no-deps -T backup import < ~/base.dump
docker compose up --build --detach --wait
docker compose exec admin python manage.py createsuperuser --username <un nouveau nom>
rm ~/base.dump
```

Les comptes apportés sont désactivés, car le mot de passe de `admin` est public. Réactivez les vôtres dans l'administration, avec un nouveau mot de passe. Les fichiers des sources ne sont pas apportés.

`docker compose down --volumes` efface tout, y compris la base, la clé DKIM et les sauvegardes gardées sur le serveur.
