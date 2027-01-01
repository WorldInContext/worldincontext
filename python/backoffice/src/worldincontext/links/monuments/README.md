# Les monuments et leurs sociétés

Quelle société, quelle ville ou quel organisme possède un monument, le gère, l'a construit ou le parraine. Ce sont des [liens](../README.md), d'une organisation vers un monument. Il n'y a pas de modèle à part.

```sh
python manage.py run_pipeline french-national-monument-manager wikidata-monument-owners   # après les monuments
python manage.py run_pipeline wikidata-companies   # ajoute les sociétés trouvées
```

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `french-national-monument-manager` | [Ministère de la Culture](https://www.data.gouv.fr/datasets/frequentation-des-monuments-nationaux) | Licence Ouverte 2.0 | Les 93 monuments que gère le Centre des monuments nationaux |
| `wikidata-monument-owners` | [Wikidata](https://www.wikidata.org/) | CC0 | Début 2027 : 3 427 liens entre 2 480 monuments ou musées et 1 450 organisations |

Aucun compte, aucune clé, aucun coût. Le second import repasse tous les 30 jours.

## À savoir

- **Identifiants.** Rien n'est rapproché par le nom. Une organisation a le code de sa fiche Wikidata. Il mène à sa fiche de société, qui porte aussi son SIREN ou son LEI quand ils sont connus. Un monument a le code de sa fiche Wikidata, et un « musée de France » son numéro Muséofile.
- **Sociétés.** `wikidata-companies` charge celles qui ont un lien avec un monument, même petites. Une ville, un État ou une association n'a pas de fiche de société : l'application montre seulement ses liens.
- **Personnes.** Un propriétaire qui est une personne ou une famille n'est jamais enregistré : c'est souvent son domicile.
- **Lacunes.** Quatre monuments sur cinq n'ont aucun lien dans la source. Cela ne dit rien de leur propriétaire.
- **Dates.** Elles manquent souvent. L'application dit alors que le début n'est pas connu. Un constructeur reste lié au monument, même s'il a fermé depuis.
- **Deux sources.** Pour les monuments du Centre des monuments nationaux, c'est le ministère qui dit qui les gère. Wikidata n'ajoute que le reste.

## Ajouter une source

Écrivez dans `providers/` un fournisseur qui produit des `LinkRecord` avec les sortes de `links/records.py`, puis un `LinkPipeline` dans `pipelines.py`. L'API et l'application ne changent pas.
