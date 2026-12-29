# Les personnes et leur carrière

```sh
python manage.py run_pipeline france-people        # députés, sénateurs et ministres en fonction
python manage.py run_pipeline france-people-past   # les anciens, depuis 1997, une seule fois
```

**Load everything** les charge aussi. Ensuite, `france-people` est redemandé chaque jour, et seules les personnes qui ont changé sont relues.

Les fiches sont dans l'administration, sous **OrganizationAtlas**. Chacune donne l'identité, les identifiants, les coordonnées publiées et chaque fonction avec ses dates : mandats, groupes, commissions, partis, ministères.

| Import | Contenu mesuré en décembre 2026 | Durée |
|---|---|---|
| `france-people` | 963 personnes et 69 000 fonctions | 15 min la première fois, puis 30 s s'il n'y a rien de nouveau |
| `france-people-past` | 2 215 personnes et 107 000 fonctions | 20 min |

- **Fonctions données deux fois.** Pour une vingtaine de personnes, la source donne deux fois la même fonction sans date de fin. Une seule est gardée, et les problèmes de l'import le disent.
- **Une correction à la main reste** tant que la source répète la même chose. Une vraie nouveauté est enregistrée, et l'ancienne valeur reste dans l'historique.
- **Quitter ses fonctions** ne retire personne : le dernier jour est ajouté au mandat.
- **Rien n'oblige à passer par une source.** Une personne et ses fonctions se saisissent aussi à la main.
- **Le sens des fonctions** (maire, ministre, présidente…) vient des références de la catégorie « Party role ». La liste est chargée au premier import, puis elle est à vous : ajoutez-y vos variantes.

## Ajouter une autre personne

Dans l'administration, cherchez son nom dans **Persons of the sources**, puis importez-la. Ou en ligne de commande :

```sh
python manage.py import_person --search "Prénom Nom"
python manage.py import_person wikidata Q30339422
```

Wikidata connaît des personnes de tous les pays, avec leurs mandats locaux et leurs identifiants. Pour un député, sa fiche mène à celle de l'Assemblée, et les deux sont reliées. Présentez-vous avec `ORGANIZATIONATLAS_USER_AGENT` pour un usage régulier.

## Données personnelles

Ces fiches contiennent la date et le lieu de naissance, le genre, la profession et les coordonnées que publie l'Assemblée. **Elles restent dans l'administration** : aucune requête de l'API ne les lit. Ne les publiez pas sans y avoir réfléchi.

Les autres imports ne lisent toujours pas ces informations. Les personnes de [`django-mandates`](../../../../django-mandates/README.md) et de [`django-parliament`](../../../../django-parliament/), que montre l'application, sont pour l'instant des fiches séparées.

## Ajouter une source

Écrivez un fournisseur qui produit des `PersonRecord` pour une source de personnes d'OrganizationAtlas, puis un `PeoplePipeline` de quelques lignes dans [`pipelines.py`](pipelines.py).
