# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Les formats ont leur propre version.

## 0.1.0 (non publiée)

- La connexion est dans un crate à part, `django-rust-auth`. `Access::Restricted` reçoit la protection à appliquer. Le manifeste passe à la version 3.
- Première version : vérification du manifeste, route des requêtes exposées, erreurs structurées, ETag, CORS et droits PostgreSQL.
