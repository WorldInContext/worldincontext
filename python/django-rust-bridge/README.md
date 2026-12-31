# django-rust-bridge

Pour Django, avec toutes ses bases de données : décrire précisément ce qu'une API Rust a le droit de lire.

Une API Rust lit les tables de Django sans passer par Django. Ce package produit le **manifeste** qui rend cela sûr :

- **Rien n'est exposé par défaut.** Le manifeste ne contient que les colonnes que vos requêtes déclarent. Un nouveau modèle ou un nouveau champ reste privé.
- **Une incompatibilité se voit tôt.** Un champ renommé fait échouer l'export en CI, et une base qui ne correspond pas au manifeste empêche l'API de démarrer.

Django garde les migrations, l'administration et les écritures. Seule exception : les comptes. L'API écrit ses connexions et les préférences des utilisateurs dans les tables de ce package et, si vous l'y autorisez, crée des comptes et change des mots de passe. La partie Rust, qui lit le manifeste et sert l'API, est dans [`rust/rust-django-bridge`](../../rust/rust-django-bridge/). Elle ne lit que PostgreSQL.

## Installation

Il faut Python 3.12 et Django 6.0 ou 6.1. Le package n'est pas encore sur PyPI :

```sh
pip install "django-rust-bridge @ git+https://github.com/worldincontext/worldincontext#subdirectory=python/django-rust-bridge"
```

Ajoutez `"django_rust_bridge"` à `INSTALLED_APPS`, avec `django.contrib.auth`, puis lancez `python manage.py migrate`.

## Démarrage

Écrivez un catalogue de requêtes, au [format décrit ici](../../contracts/django-rust-bridge/README.md). Chaque requête déclare les tables et les colonnes qu'elle lit :

```toml
[query.reads]
stock_part = ["code", "quantity", "supplier_id"]
stock_supplier = ["id", "name"]
```

Puis exportez le manifeste, qui est écrit à côté du catalogue, et versionnez les deux :

```sh
python manage.py export_manifest chemin/catalog.toml
python manage.py export_manifest chemin/catalog.toml --check   # en CI : échoue si le manifeste n'est pas à jour
```

Le dossier [`example/`](example/) contient un stock de pièces où le téléphone du fournisseur reste privé.

## Requêtes écrites avec un manager

Une requête peut venir d'une méthode de manager : la même méthode sert alors au back-office et à l'API Rust. Dans le catalogue, donnez `manager` et n'écrivez pas `reads` :

```python
class PartQuerySet(models.QuerySet):
    def search(self, at_least, text=None):
        parts = self.filter(quantity__gte=at_least).annotate(supplier_name=F("supplier__name"))
        if text is not None:
            parts = parts.filter(code__icontains=text)
        return parts
```

```toml
[[query]]
id = "search_parts"
version = 1
manager = "stock.Part.objects.search"   # application.Modèle.manager.méthode
sql = "search_parts.sql"                # écrit par export_manifest, à versionner
parameters = [
    { name = "at_least", type = "integer" },
    { name = "text", type = "text", required = false },
]
order_by = ["quantity desc", "code"]
max_rows = 1000
timeout_ms = 1000
output = { code = "text", quantity = "integer", supplier_name = "text" }
```

`export_manifest` appelle la méthode une fois, écrit le SQL et trouve seul les colonnes lues. Rust l'exécute ensuite sans Django. Une méthode modifiée n'a d'effet dans l'API qu'après un nouvel export : `--check` le vérifie en CI.

| Dans la méthode | À l'export |
|---|---|
| `filter`, `exclude`, `Q`, `F`, jointures, `annotate`, agrégats, `Case`, `Subquery`, `Exists`, `union`, `[:10]` | Oui |
| Appeler d'autres méthodes du QuerySet | Oui |
| `if text is not None` sur un paramètre facultatif | Oui : les deux cas sont écrits, avec 3 paramètres facultatifs au plus |
| `Now()` de `django.db.models.functions` | Oui, calculé à chaque exécution |
| `if at_least > 5`, `int(at_least)`, `f"{text}"`, `[:limit]` | Refusé : la valeur n'est connue qu'à l'exécution. Utilisez `Case` et `When` |
| `timezone.now()`, `date.today()` et toute autre date fixe | Refusé : la date serait figée dans le SQL |
| `list()`, `count()`, `exists()`, `get()` | Refusé : la réponse serait figée dans le SQL |
| `RawSQL`, `extra()`, `raw()`, `select_for_update()` | Refusé : écrivez la requête en SQL |
| Champ calculé en Python (`from_db_value`), géométrie, durée, tableau | Refusé en sortie |

**Ce que l'export ne peut pas voir :** une valeur prise ailleurs que dans les paramètres, comme l'utilisateur courant, un réglage, la langue ou `date.today().year`, est figée le jour de l'export. Passez-la en paramètre. Pour une requête qui dépend de l'utilisateur, gardez aussi `exposed = false` et laissez le code Rust donner son identifiant. De même, `text is None` est toujours faux pour un paramètre obligatoire.

L'export du SQL demande PostgreSQL dans les réglages, sans serveur à joindre.

### Essayer les requêtes

Avec [django-boosted](https://pypi.org/project/django-boosted/) (`django-rust-bridge[boosted]`) dans `INSTALLED_APPS`, l'administration a une page **Try the queries of the API** : choisissez une requête, remplissez ses paramètres et voyez ses lignes. Elle est réservée aux superutilisateurs et n'apparaît qu'avec ce réglage :

```python
RUST_BRIDGE_CATALOGS = [BASE_DIR / "chemin/catalog.toml"]
```

La page exécute la méthode du manager avec Django, sans le délai maximal du catalogue. Elle montre donc le code actuel, même s'il n'est pas encore exporté. Un manager qui coupe ses lignes (`[:10]`) ne peut pas y être essayé.

## Connexions à l'API

L'administration liste les sessions ouvertes sur l'API Rust. Supprimer une session déconnecte aussitôt l'appareil. Désactiver un compte ou changer son mot de passe ferme aussi ses sessions.

Le manifeste indique où se trouvent les comptes, y compris avec un modèle d'utilisateur personnalisé. Les formats de mots de passe acceptés sont listés [côté Rust](../../rust/rust-django-auth/README.md#mots-de-passe).

Si [django-allauth](https://docs.allauth.org/) est installé, le manifeste décrit aussi ses tables : l'API peut alors connecter les utilisateurs avec les services saisis dans l'administration. Il ne contient que des noms de colonnes, jamais les secrets. `django.contrib.sites` n'est pas pris en charge avec `allauth.socialaccount`.

Avec `allauth.mfa`, chaque compte peut aussi activer la [double authentification](../../rust/rust-django-auth/README.md#double-authentification) dans l'API. Le manifeste reprend les réglages `MFA_TOTP_ISSUER`, `MFA_TOTP_DIGITS`, `MFA_TOTP_PERIOD`, `MFA_RECOVERY_CODE_COUNT` et `MFA_RECOVERY_CODE_DIGITS` : exportez-le de nouveau si vous les changez.

## Préférences

L'API enregistre l'apparence choisie par chaque utilisateur dans le modèle `Preferences`, relié à son compte (`user.preferences`). Le modèle d'utilisateur du projet ne change pas.

- L'administration la montre sur la fiche du compte, sans permettre de l'écrire. La supprimer remet les valeurs par défaut.
- Un compte sans préférences n'a pas de ligne : c'est l'application qui connaît les valeurs par défaut.
- Si votre projet a son propre modèle d'utilisateur, placez l'application qui l'enregistre dans l'administration avant `django_rust_bridge` dans `INSTALLED_APPS`.

## E-mails

L'API Rust peut demander un seul service à Django : envoyer un lien pour se connecter, remplacer un mot de passe ou confirmer une adresse. Il faut django-allauth et [Pymissive](https://pypi.org/project/django-pymissive/), installés avec `django-rust-bridge[emails]`.

```python
INSTALLED_APPS += ["django_geoaddress", "django_providerkit", "django_pymissive"]
RUST_BRIDGE_EMAILS = {
    "SECRET": os.environ["EMAIL_API_SECRET"],  # 32 caractères ou plus, le même que l'API
    "APP_URL": "https://app.example.org/",  # l'application qui reçoit le lien
    "APP_NAME": "Mon application",
    "QUEUE": "emails",  # file des tâches, "default" sinon
}
```

**Personne d'autre que l'API ne doit pouvoir l'appeler.** Deux protections se complètent :

1. Chaque appel doit porter le secret. Sinon la réponse est 403, même pour un administrateur connecté.
2. Servez `django_rust_bridge.urls` à part, avec un second processus sur un réseau privé, et ne l'ajoutez pas aux adresses du site. Le [back-office](../backoffice/internal_settings.py) montre comment.

Django répond aussitôt 202, puis une tâche envoie le message. Il faut donc un [worker](https://docs.djangoproject.com/en/6.0/topics/tasks/) : avec le réglage par défaut de Django, l'envoi se fait pendant la requête, et sa durée pourrait trahir qu'une adresse est connue.

- Pymissive 1.13 ne s'installe pas sur MySQL ni MariaDB : ses migrations y échouent. Le reste du package y fonctionne.
- Les adresses de `django_pymissive.urls` doivent faire partie du site qui envoie : Pymissive en a besoin.
- Le fournisseur (Brevo ou Scaleway) et l'expéditeur se règlent dans Pymissive, avec `PYMISSIVE_DEFAULT_PROVIDER` et `PYMISSIVE_DEFAULT_SENDER`. Pymissive ne propose pas de serveur SMTP ; le [back-office](../backoffice/src/worldincontext/mail/smtp.py) en ajoute un.
- Le texte du message est effacé après l'envoi, car il contient le lien. Il n'est gardé qu'avec `DEBUG = True` et le fournisseur simulé `fake` : on peut ainsi suivre un lien depuis l'administration, sans vraie messagerie.
- Pour changer les textes, en français, remplacez les modèles `django_rust_bridge/link_subject.txt`, `link.txt` et `link.html`.
- L'administration liste les liens envoyés, sans permettre de les ouvrir.

## API publique

| Élément | Rôle |
|---|---|
| `export_manifest` | La commande ci-dessus. `--database` choisit une autre connexion |
| `django_rust_bridge.manifest.build_manifest(catalog_path, using="default")` | Le même manifeste, sous forme de dictionnaire |
| `django_rust_bridge.manifest.ManifestError` | Une table ou une colonne déclarée n'existe pas dans les modèles, ou un manager ne peut pas être exporté |
| `RUST_BRIDGE_CATALOGS` | Les catalogues de [la page d'essai](#essayer-les-requêtes) |
| `django_rust_bridge.urls` | L'adresse que l'API appelle pour [les e-mails](#e-mails) |
| `django_rust_bridge.MANIFEST_VERSION` | La version du format |

## Limites de cette version

| Fonctionnalité de Django | Prise en charge |
|---|---|
| Modèles gérés ou non, tables de relations M2M, héritage multi-table | Oui, table par table |
| Types des colonnes et colonnes nullables | Oui |
| Clés, index et contraintes | Pas encore exportés |
| Valeurs par défaut, `clean()`, signaux, serializers | Non, et ils ne seront jamais traduits en Rust |
| Managers et QuerySets | [Les méthodes citées par le catalogue](#requêtes-écrites-avec-un-manager), en lecture |
| Comptes et mots de passe | Oui, pour se connecter, créer un compte et changer un mot de passe |
| django-allauth | Services OpenID Connect et adresses vérifiées |
| Groupes et permissions | Pas encore |

La commande n'a pas besoin des tables, mais avec MySQL le serveur doit être joignable. Les types dépendent de la base : exportez le manifeste avec la même sorte de base que la production.

## Compatibilité

Tant que le package est en version 0.x, l'API Python peut changer entre deux versions mineures ; le journal le signale. Le format du manifeste est versionné à part.

## Contribuer

```sh
pip install -e . --group dev
ruff check . && ruff format --check .
pytest
```

Les tests utilisent SQLite par défaut ; `DATABASE=postgres` ou `DATABASE=mysql` choisit [une autre base](../dev/README.md).

Le manifeste de l'exemple est aussi lu par les tests Rust. Si le catalogue ou les modèles de l'exemple changent, exportez-le depuis PostgreSQL : `DATABASE=postgres python manage.py export_manifest example/catalog/catalog.toml`.

## Licence

Apache 2.0.
