# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/). Le contrat SQL a sa propre version.

## 0.1.0 (non publiée)

- Administration traduite en français. L’anglais reste la langue par défaut.
- Première version : assemblées, législatures, groupes, textes, séances et ordre du jour, débats, scrutins versionnés et vote de chaque membre, avec leur administration.
- `ParliamentLoader` : enregistre et révise ce que publie une source ; utilisable comme destination de `django-data-bridge`.
- Déclarations d'intérêts (`Declaration`, `Interest`).
- Lois : statut, numéro, résumé, lien vers le texte et étapes (`TextStep`), et le même texte suivi par deux chambres (`Text.same_as`).
- Place des groupes dans la salle, de gauche à droite (`Group.place`).
- Forme de la salle de chaque assemblée (`Chamber.layout`).
- Contrat SQL version 1, avec de quoi relier les personnes par ce qu'elles déclarent (`network_people`, `network_interests`).
