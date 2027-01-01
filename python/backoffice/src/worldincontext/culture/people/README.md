# Les personnalités et leur parcours

Les personnes les plus connues de tous les domaines, avec leurs études, leur travail, leurs prix et les lieux de leur vie. Le modèle est dans [`django-biographies`](../../../../../django-biographies/README.md).

```sh
python manage.py run_pipeline wikidata-people   # une vingtaine de minutes
python manage.py run_pipeline bnf-people        # près d'une heure
python manage.py run_pipeline nobel-laureates   # moins d'une minute
```

| Import | Source | Licence | Rang |
|---|---|---|---|
| `wikidata-people` | [Wikidata](https://www.wikidata.org/) | CC0 | Collaborative : passe après les autres |
| `bnf-people` | [BnF](https://data.bnf.fr/) | Licence Ouverte | Officielle : sa notice est affichée à part, sous la description |
| `nobel-laureates` | [Fondation Nobel](https://www.nobelprize.org/about/developer-zone-2/) | CC0 | Internationale : passe avant Wikidata pour les étapes, après pour le nom et la description |

Aucun compte, aucune clé, aucun coût. Les imports repassent tous les 30 jours.

## Quelle source passe en premier

La source d'un pays d'abord, comme sa bibliothèque nationale, puis une source neutre, puis les autres. Chaque import dit son rang avec `authority` (`official`, `international` ou `community`), et l'ordre se change dans l'administration, dans les règles de sources du domaine `biographies`. Les personnes (`person`), leurs étapes (`step`) et leurs œuvres (`creation`) ont chacune leur règle : la Fondation Nobel fait foi sur ses prix, mais n'écrit pas les noms en français.

Une étape que racontent deux sources n'est affichée qu'une fois, par la mieux placée : une seule naissance, une seule mort, et un même prix à un an près, car un prix Nobel est parfois remis l'année suivante.

Toutes les sources donnent à une personne le même `code`, celui de sa fiche Wikidata. Il sert de clé commune : les grandes bibliothèques et les institutions le publient, ou Wikidata publie le leur. Deux sources n'ajoutent donc jamais deux fois la même personne, et un nom seul ne suffit jamais à les rapprocher.

## À savoir

- **Qui est là.** Les personnes qui ont une page dans au moins 50 Wikipédias : 11 164 début 2027, avec 66 539 étapes. L'Europe et l'Amérique du Nord sont mieux décrites que le reste du monde.
- **Domaine.** Wikidata liste tout ce qu'une personne a fait : Hitler y est aussi peintre. Le domaine ne garde que les métiers que cite sa courte description en anglais. Sans description, il les garde tous. Une personne peut avoir plusieurs domaines ; celles qui n'en ont aucun sont dans « Autres personnalités ».
- **Lieu et pays.** Naître, étudier et travailler quelque part sont trois choses. Un territoire montre les personnes dont le lieu est dans ses frontières du jour choisi : Kant est né dans la Russie d'aujourd'hui, et dans la Prusse de son temps. La nationalité n'est pas enregistrée.
- **Dates.** Beaucoup d'étapes n'en ont pas : elles sont dans la fiche, à part, et ne placent personne sur la carte. Une fin absente ne veut pas dire que l'étape dure encore.
- **Mort non datée.** La personne n'est plus certaine sur la carte, et disparaît 115 ans après sa naissance.
- **Avant l'an 1.** La carte commence en l'an 1 : Aristote et Archimède, morts avant, sont listés dans les problèmes de l'import.
- **Prix Nobel.** La date, le motif (en anglais) et l'établissement du moment viennent de la Fondation Nobel. Les 28 organisations lauréates n'y sont pas : elles n'ont pas de vie.
- **Notices de la BnF.** Seulement pour les personnes qu'elle rattache à la France. Elles ne remplacent ni le nom, ni les dates, ni les domaines : le catalogue nomme Louis XIV « Louis », et n'a pas de coordonnées. Son service ne répond qu'à une demande toutes les 30 secondes environ.
- **Autres prix.** Seuls ceux qui ont une page dans au moins 20 Wikipédias.

## Données personnelles

Ne sont lus que les dates et lieux de naissance et de mort, les études, le travail, les prix et les lieux de vie. Le lieu où habite une personne en vie n'est pas enregistré. La religion, la santé, la famille et les opinions ne sont jamais lues.

## Ajouter une source

1. Écrivez dans `providers/` un fournisseur qui produit des `Fact` avec un `PersonFact` ou un `StepFact`. Une source peut n'ajouter que des étapes, comme des prix.
2. Ajoutez un import de quelques lignes dans `pipelines.py`, avec son rang.

Le modèle, l'API et l'application ne changent pas.
