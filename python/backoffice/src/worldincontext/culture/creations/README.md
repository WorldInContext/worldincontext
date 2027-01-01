# Les découvertes et les œuvres

Les découvertes, les inventions et les œuvres les plus connues, chacune avec ses auteurs, sa date et son lieu. Les domaines et le modèle sont ceux des [personnalités](../people/README.md) : la fiche d'une personne montre ce qu'elle a fait.

```sh
python manage.py run_pipeline wikidata-creations
```

| Import | Source | Licence | Rang |
|---|---|---|---|
| `wikidata-creations` | [Wikidata](https://www.wikidata.org/) | CC0 | Collaborative : passe après les autres |

Aucun compte, aucune clé, aucun coût. L'import repasse tous les 30 jours. L'ordre des sources est le même que pour les personnes.

## À savoir

- **Ce qui est là.** Les œuvres qui ont une page dans au moins 30 Wikipédias, et les découvertes dans au moins 20. L'Europe et l'Amérique du Nord sont mieux décrites que le reste du monde.
- **Auteurs.** Ceux qui comptent pour le domaine : le cinéaste d'un film, pas son compositeur. Une œuvre sans auteur connu dans Wikidata est absente, comme les pyramides.
- **Lieu.** Un bâtiment est là où il se trouve, et un tableau dans le musée qui le garde aujourd'hui. Une découverte est là où elle a eu lieu. Un film, un livre ou un disque n'a que son pays d'origine : son repère est au milieu de ce pays.
- **Avant l'an 1.** Une œuvre plus ancienne que la carte y est présente tous les jours, avec sa date en toutes lettres.
- **Ce qui existait déjà.** Un continent, une étoile, une espèce fossile ou un trésor ne sont pas des découvertes ici.
- **Inventions.** L'import `wikidata-inventions` les garde aussi comme événements de l'histoire, à leur date. Celles d'ici s'ajoutent à la fiche de leur auteur.
