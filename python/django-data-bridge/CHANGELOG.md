# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/).

## 0.1.0 (non publiée)

- Les faits enregistrés prennent un quart de place en moins : ni identifiant propre, ni champs d'audit, que l'exécution donne déjà. La migration recopie la table : elle demande cette place en plus le temps de la conversion.
- Administration traduite en français. L’anglais reste la langue par défaut.
- `DATA_BRIDGE_ALERTS` : prévient quand une source échoue, vient d'une copie ou n'est plus actualisée depuis plusieurs jours, puis quand elle remarche.
- Une page web, un fichier vide ou d'un autre type que prévu n'est plus gardé : l'import passe directement à une copie. Chaque provider peut adapter la vérification.
- Une copie ne sert que si elle se lit jusqu'au bout. Les mauvais fichiers déjà gardés sont ignorés, et la copie précédente est essayée.
- Un bouton relance les imports en échec, ceux qu'ils bloquaient et ceux qui ont réussi à vide, sans refaire les autres.
- Un provider peut avoir ses propres moyens de repli, avec `find_fallback()` de ProviderKit 1.1.9.
- Copies déposées à la main dans l'administration, utilisées quand la source ne répond pas. L'import dit alors de quel jour elles sont, et redemande la source chaque jour.
- `"monprojet.**.pipelines"` : trouve aussi les imports des packages rangés dans d’autres.
- `DATA_BRIDGE_PIPELINE_SOURCES` : des imports qui ne sont pas des classes, par exemple décrits dans la base.
- Première version : imports déclarés, exécutés en tâche de fond, depuis l’administration ou en ligne de commande, avec fichiers d’origine, historique des exécutions et faits mis de côté.
- Chargement complet en une demande, dans l’ordre des dépendances, et actualisation automatique de chaque source à son rythme.
- `keep_files` : ne garde que les derniers fichiers d'une source volumineuse qui change souvent.
- `follows_everything` : un import qui passe à la fin de chaque lot, pour faire le bilan de tous les autres.
- Les champs d'audit viennent de `django-temporal-core`. Une écriture sans utilisateur connu, comme celle d'un import, n'est plus attribuée au dernier utilisateur.
