# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Le format du manifeste a sa propre version.

## 0.1.0 (non publiée)

- Administration traduite en français. L’anglais reste la langue par défaut.
- Une requête du catalogue peut venir d'une méthode de manager : `export_manifest` en écrit le SQL. Avec django-boosted, l'administration permet de l'essayer.
- Modèle `Preferences` : l'apparence choisie par chaque utilisateur, montrée sur la fiche de son compte. Le manifeste passe à la version 6.
- Modèle `SignInChallenge` et réglages de la double authentification d'allauth. Le manifeste passe à la version 5.
- E-mails demandés par l'API : modèle `EmailLink`, adresse interne et envoi avec Pymissive. Le manifeste passe à la version 4.
- Le manifeste passe à la version 3 : tables de django-allauth, s'il est installé, et ce qu'il faut pour créer un compte.
- Modèle `Session` et son administration, pour voir et fermer les connexions à l'API. Le manifeste passe à la version 2, avec les tables nécessaires à la connexion.
- Première version : la commande `export_manifest`.
