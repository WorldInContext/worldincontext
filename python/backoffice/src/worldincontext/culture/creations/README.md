# Les découvertes et les œuvres

Les découvertes, les inventions et les œuvres les plus connues, chacune avec ses auteurs, sa date et son lieu. Les domaines et le modèle sont ceux des [personnalités](../people/README.md) : la fiche d'une personne montre ce qu'elle a fait.

```sh
python manage.py run_pipeline wikidata-creations
python manage.py run_pipeline joconde-works
python manage.py run_pipeline met-highlights
python manage.py run_pipeline artic-essentials
```

| Import | Source | Licence | Rang |
|---|---|---|---|
| `joconde-works` | [Base Joconde](https://www.data.gouv.fr/datasets/collections-des-musees-de-france-base-joconde), ministère de la Culture | Licence Ouverte 2.0 | Officielle |
| `met-highlights` | [Metropolitan Museum of Art](https://metmuseum.github.io/) | CC0 | Officielle |
| `artic-essentials` | [Art Institute of Chicago](https://api.artic.edu/docs/#data-dumps), fichier complet | CC0 | Officielle |
| `wikidata-creations` | [Wikidata](https://www.wikidata.org/) | CC0 | Collaborative : passe après les autres |

Aucun compte, aucune clé, aucun coût. Chaque import repasse tous les 30 jours. L'ordre des sources est le même que pour les personnes.

## À savoir

- **Ce qui est là.** Les œuvres qui ont une page dans au moins 30 Wikipédias, et les découvertes dans au moins 20. L'Europe et l'Amérique du Nord sont mieux décrites que le reste du monde.
- **Auteurs.** Ceux qui comptent pour le domaine : le cinéaste d'un film, pas son compositeur. Une œuvre sans auteur connu dans Wikidata est absente, comme les pyramides.
- **Lieu.** Un bâtiment est là où il se trouve, et un tableau dans le musée qui le garde aujourd'hui. Une découverte est là où elle a eu lieu. Un film, un livre ou un disque n'a que son pays d'origine : son repère est au milieu de ce pays.
- **Avant l'an 1.** Une œuvre plus ancienne que la carte y est présente tous les jours, avec sa date en toutes lettres.
- **Ce qui existait déjà.** Un continent, une étoile, une espèce fossile ou un trésor ne sont pas des découvertes ici.
- **Inventions.** L'import `wikidata-inventions` les garde aussi comme événements de l'histoire, à leur date. Celles d'ici s'ajoutent à la fiche de leur auteur.
- **Musées.** Le Met et l'Art Institute de Chicago disent eux-mêmes quelles œuvres ils mettent en avant. La base Joconde ne le dit pas : seules les œuvres qui ont une page dans au moins 5 Wikipédias sont gardées. Son fichier de plus d'un gigaoctet est lu au passage et n'est pas gardé.
- **Même œuvre, plusieurs sources.** Une œuvre d'un musée qui a une fiche Wikidata en porte le code : elle n'apparaît qu'une fois, avec la date et la salle données par le musée. Les autres ont le numéro du musée, avec le titre et la description en anglais.
- **Œuvres sans auteur connu.** Les musées en gardent beaucoup, surtout hors d'Europe. Un auteur sans fiche Wikidata est cité dans la description.
- **Droits.** Le texte `description` de l'Art Institute est sous CC-BY, et n'est pas utilisé.
- **Chicago.** L'import lit le fichier complet que l'Art Institute refait chaque semaine pour ceux qui veulent beaucoup d'œuvres. Son API est prévue pour les pages d'un site et peut exiger un navigateur. Le fichier, de 125 Mo, est lu au passage et n'est pas gardé.
