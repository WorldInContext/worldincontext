# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/).

## 0.1.0 (non publiée)

- Le crate s'appelle `rust-django-auth`, et non plus `django-rust-auth`.
- 4 requêtes à la fois par compte, et 20 sessions.
- Préférences de chaque compte : lire et enregistrer l'apparence de l'application.
- Double authentification au choix de chaque compte : codes d'une application et codes de secours, comme django-allauth. `login` peut maintenant répondre 202.
- Liens envoyés par e-mail : connexion, mot de passe oublié et ajout d'une adresse.
- Création de compte et changement de mot de passe, dans le format de Django.
- Connexion avec Google et les services OpenID Connect configurés dans django-allauth.
- Refus des comptes qui ont un second facteur.
- Connexion avec un mot de passe, sortie de `rust-django-bridge`.
- Refus des mots de passe courants, avec la liste de Django.
