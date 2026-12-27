# Les sociétés

```sh
python manage.py run_pipeline wikidata-companies gleif-companies sirene-companies
```

`run_pipeline --all` et le bouton **Load everything** les lancent dans cet ordre : chaque source apporte des identifiants que la suivante va chercher.

| Import | Contenu | Rang |
|---|---|---|
| `sirene-companies` | Les sociétés françaises d'au moins 250 salariés, avec l'histoire de leurs noms, sièges, activités et formes juridiques | Officielle |
| `gleif-companies` | L'identité mondiale (LEI) des sociétés dont le LEI est déjà connu | Internationale |
| `wikidata-companies` | Environ 1 000 sociétés connues par pays, en France, en Allemagne et aux États-Unis, y compris disparues | Collaborative |

Une société est la même dans deux sources si elles partagent un identifiant : SIREN, LEI, CIK ou Wikidata. Chaque source garde ce qu'elle dit, et l'ordre des sources se change dans l'administration.

**Toutes les sociétés ne sont pas chargées.** Le registre Sirene compte environ 30 millions d'entrées. Pour en ajouter une, enregistrez son SIREN ou son LEI dans **Organizations > Wanted organizations**, puis relancez l'import. Une société demandée reste suivie à chaque actualisation.

**Aucune personne n'est enregistrée.** Les entrepreneurs individuels sont écartés, même demandés. Il n'y a jamais de rue ni de nom de dirigeant, et la position d'une petite société est arrondie à un kilomètre environ, car c'est souvent un domicile.

L'Allemagne n'a pas de registre officiel ouvert, et celui des sociétés cotées américaines (SEC) demande une adresse de contact à chaque visiteur : ces deux pays viennent pour l'instant de Wikidata et du GLEIF.

Pour ajouter le registre d'un autre pays, écrivez un fournisseur qui donne des `CompanyRecord` et un import de quelques lignes dans [`companies/pipelines.py`](pipelines.py). S'il a ses propres identifiants, ajoutez-les à `CODE_SCHEMES`. Rien d'autre ne change, ni l'API ni l'application.
