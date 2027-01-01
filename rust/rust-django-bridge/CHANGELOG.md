# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Les formats ont leur propre version.

## 0.1.0 (non publiée)

- `Memory` et `remembered` gardent en mémoire les réponses longues à calculer, tant que rien n'est écrit dans la base.
- Une requête attend son tour 12 secondes au lieu de 5 quand toutes les connexions sont prises.
- Le crate s'appelle `rust-django-bridge`, et non plus `django-rust-bridge` : ce nom reste celui du package Python.
- Les requêtes tournent sans la compilation JIT de PostgreSQL, souvent plus longue que la requête.
- Le manifeste passe à la version 6, avec la table des préférences.
- Le manifeste passe à la version 5, avec les tables et les réglages de la double authentification.
- Le manifeste passe à la version 4, avec la table des liens envoyés par e-mail.
- La connexion est dans un crate à part, `rust-django-auth`. `Access::Restricted` reçoit la protection à appliquer. Le manifeste passe à la version 3.
- Première version : vérification du manifeste, route des requêtes exposées, erreurs structurées, ETag, CORS et droits PostgreSQL.
