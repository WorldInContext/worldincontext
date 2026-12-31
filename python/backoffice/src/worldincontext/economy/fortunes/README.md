# Les plus grosses fortunes

Qui sont les personnes les plus riches d'un pays, et ce qu'elles possèdent, ont fondé ou dirigent. Ce sont des [liens](../../links/README.md), comme pour les [médias](../../culture/press/README.md) : un pays mène à une personne, qui mène à ses sociétés. Il n'y a pas de modèle à part.

```sh
python manage.py run_pipeline largest-fortunes wikidata-fortunes   # après les frontières
```

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `largest-fortunes` | [Wikipédia en anglais](https://en.wikipedia.org/wiki/The_World%27s_Billionaires), d'après Forbes | CC BY-SA 4.0 | Les dix premières fortunes du monde en 1987, puis chaque année depuis 1990 : 382 lignes |
| `wikidata-fortunes` | [Wikidata](https://www.wikidata.org/) | CC0 | Fin 2026 : 578 estimations d'au moins un milliard de dollars, dans une cinquantaine de pays, et 1 200 relations avec des sociétés |

Aucun compte, aucune clé, aucun coût. Les deux prennent environ deux minutes.

## Les liens

| Code | De | Vers | Valeur |
|---|---|---|---|
| `fortune` | un pays | une personne | L'estimation, en dollars. Chaque personne garde sa dernière année connue |
| `world-fortune-ranking` | une personne | « Dix premières fortunes du monde » | La même, pour comparer les dix d'une année |
| `owns-media` | une personne | ce qu'elle possède | Aucune : c'est le lien des médias |
| `founded`, `leads` | une personne | une organisation | Aucune |

Une personne a la même clé, sa fiche Wikidata, dans les deux sources et dans `wikidata-media` : sa page réunit donc sa fortune, ses sociétés et ses journaux.

## À savoir

- **Des estimations.** Une fortune suit surtout le cours des actions. Rien n'est officiel, et les deux sources se contredisent : chacune garde sa ligne.
- **Forbes et Bloomberg** ne permettent pas de republier leurs listes complètes. Seules les dix premières de Forbes, déjà recopiées par Wikipédia, sont reprises.
- **Hors des dix premières, la liste a des trous.** Wikidata connaît surtout les États-Unis, et beaucoup d'estimations y ont plusieurs années. Au-delà de cinq ans, elles ne sont plus montrées. Ce n'est donc pas un classement national.
- **Ce qui est gardé de Wikidata.** Une estimation datée, en dollars, avec une source, d'une personne décrite par au moins cinq Wikipédias. Celles d'après sa mort et celles sans nationalité actuelle sont mises de côté.
- **Plusieurs nationalités.** La personne apparaît dans chacun de ses pays, avec la même fortune : n'additionnez pas les pays.
- **Familles.** Forbes comptait parfois une famille ou des frères ensemble. Ils sont alors une seule partie.
- **Vie privée.** Seulement le nom, la fortune et les organisations. Les maisons, les bateaux et les avions que cite Wikidata ne sont pas repris, ni les liens de famille.
- **Une erreur** se corrige dans l'administration, et l'import ne la remet pas.

## Ajouter une source

Écrivez dans `providers/` un fournisseur qui produit des `LinkRecord` avec les codes de liens de [`links/records.py`](../../links/records.py), puis un `LinkPipeline` dans `pipelines.py`. L'API et l'application ne changent pas.
