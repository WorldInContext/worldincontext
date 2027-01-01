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

Une société est la même dans deux sources si elles partagent un identifiant : SIREN, LEI, CIK ou Wikidata. Chaque source garde ce qu'elle dit dans sa propre fiche, et l'ordre des sources se change dans l'administration. Les fiches d'une même société sont reliées. Quand un registre leur donne des codes différents, le lien attend votre avis dans **Organization matches**.

**Une correction à la main reste** tant que la source répète la même chose. Si la source dit ensuite autre chose, c'est cette nouveauté qui est enregistrée. L'ancienne valeur reste dans l'historique.

**Toutes les sociétés ne sont pas chargées.** Le registre Sirene compte environ 30 millions d'entrées. Pour en ajouter une, créez l'organisation dans l'administration, ajoutez-lui une donnée `siren`, `lei` ou `wikidata` de la catégorie Identifier, puis relancez l'import. Une société demandée reste suivie à chaque actualisation. Celles qui possèdent ou gèrent un [monument](../../links/monuments/README.md) sont ajoutées toutes seules.

**Aucune personne n'est enregistrée.** Les entrepreneurs individuels sont écartés, même demandés. Il n'y a jamais de rue ni de nom de dirigeant, et la position d'une petite société est arrondie à un kilomètre environ, car c'est souvent un domicile.

L'Allemagne n'a pas de registre officiel ouvert, et celui des sociétés cotées américaines (SEC) demande une adresse de contact à chaque visiteur : ces deux pays viennent pour l'instant de Wikidata et du GLEIF.

Pour ajouter le registre d'un autre pays, écrivez un fournisseur qui donne des `CompanyRecord` et un import de quelques lignes dans [`economy/companies/pipelines.py`](pipelines.py). S'il a ses propres identifiants, ajoutez-les à `CODE_SCHEMES`. Rien d'autre ne change, ni l'API ni l'application.

## Venir de l'ancienne version

Les organisations étaient enregistrées par `django-organizations`. Elles le sont maintenant par [`django-organizationatlas`](https://github.com/octolo/python-organizationatlas). Sauvegardez la base, puis lancez une fois :

```sh
python manage.py migrate
python manage.py move_organizations
```

Tout est repris : identifiants publics, corrections, liens, demandes d'import et suivi des sources. Sans cela, les imports des sociétés s'arrêtent en le disant. Docker le fait au démarrage.

Les anciennes tables, dont le nom commence par `organizations_`, sont gardées mais ne servent plus. Supprimez-les vous-même après vérification.
