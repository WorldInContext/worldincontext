# Les personnalités et leur parcours

Les personnes les plus connues de tous les domaines, avec leurs études, leur travail, leurs prix et les lieux de leur vie. Le modèle est dans [`django-biographies`](../../../../../django-biographies/README.md).

```sh
python manage.py run_pipeline wikidata-people   # une vingtaine de minutes
```

| Import | Source | Licence | Rang |
|---|---|---|---|
| `wikidata-people` | [Wikidata](https://www.wikidata.org/) | CC0 | Collaborative : passe après les autres |

Aucun compte, aucune clé, aucun coût. L'import repasse tous les 30 jours.

## Quelle source passe en premier

La source d'un pays d'abord, comme sa bibliothèque nationale, puis une source neutre, puis les autres. Chaque import dit son rang avec `authority` (`official`, `international` ou `community`), et l'ordre se change dans l'administration, dans les règles de sources du domaine `biographies`.

Toutes les sources donnent à une personne le même `code`, celui de sa fiche Wikidata. Il sert de clé commune : les grandes bibliothèques et les institutions le publient, ou Wikidata publie le leur. Deux sources n'ajoutent donc jamais deux fois la même personne, et un nom seul ne suffit jamais à les rapprocher.

## À savoir

- **Qui est là.** Les personnes qui ont une page dans au moins 50 Wikipédias : 11 164 début 2027, avec 66 539 étapes. L'Europe et l'Amérique du Nord sont mieux décrites que le reste du monde.
- **Domaine.** Wikidata liste tout ce qu'une personne a fait : Hitler y est aussi peintre. Le domaine ne garde que les métiers que cite sa courte description en anglais. Sans description, il les garde tous. Une personne peut avoir plusieurs domaines ; celles qui n'en ont aucun sont dans « Autres personnalités ».
- **Lieu et pays.** Naître, étudier et travailler quelque part sont trois choses. Un territoire montre les personnes dont le lieu est dans ses frontières du jour choisi : Kant est né dans la Russie d'aujourd'hui, et dans la Prusse de son temps. La nationalité n'est pas enregistrée.
- **Dates.** Beaucoup d'étapes n'en ont pas : elles sont dans la fiche, à part, et ne placent personne sur la carte. Une fin absente ne veut pas dire que l'étape dure encore.
- **Mort non datée.** La personne n'est plus certaine sur la carte, et disparaît 115 ans après sa naissance.
- **Avant l'an 1.** La carte commence en l'an 1 : Aristote et Archimède, morts avant, sont listés dans les problèmes de l'import.
- **Prix.** Seuls ceux qui ont une page dans au moins 20 Wikipédias.

## Données personnelles

Ne sont lus que les dates et lieux de naissance et de mort, les études, le travail, les prix et les lieux de vie. Le lieu où habite une personne en vie n'est pas enregistré. La religion, la santé, la famille et les opinions ne sont jamais lues.

## Ajouter une source

1. Écrivez dans `providers/` un fournisseur qui produit des `Fact` avec un `PersonFact` ou un `StepFact`. Une source peut n'ajouter que des étapes, comme des prix.
2. Ajoutez un import de quelques lignes dans `pipelines.py`, avec son rang.

Le modèle, l'API et l'application ne changent pas.
