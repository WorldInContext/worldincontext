# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Les formats ont leur propre version.

## 0.1.0 (non publiée)

- Les requêtes tournent sans la compilation JIT de PostgreSQL, souvent plus longue que la requête.
- Le manifeste passe à la version 6, avec la table des préférences.
- Le manifeste passe à la version 5, avec les tables et les réglages de la double authentification.
- Le manifeste passe à la version 4, avec la table des liens envoyés par e-mail.
- La connexion est dans un crate à part, `django-rust-auth`. `Access::Restricted` reçoit la protection à appliquer. Le manifeste passe à la version 3.
- Première version : vérification du manifeste, route des requêtes exposées, erreurs structurées, ETag, CORS et droits PostgreSQL.
