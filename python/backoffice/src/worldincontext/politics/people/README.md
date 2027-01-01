# Les personnes et leur carrière

```sh
python manage.py run_pipeline france-people        # députés, sénateurs et ministres en fonction
python manage.py run_pipeline france-people-past   # les anciens, depuis 1997, une seule fois
python manage.py run_pipeline france-senators      # le code des sénateurs, pour relier leurs votes
python manage.py run_pipeline people-studies       # les études connues de Wikidata
python manage.py run_pipeline world-leaders        # chefs d'État et de gouvernement en fonction
python manage.py run_pipeline world-leaders-past   # les anciens, depuis 1945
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

Ces fiches contiennent la date et le lieu de naissance, le genre, la profession, les coordonnées et les comptes sur les réseaux sociaux que publie l'Assemblée. **Elles restent dans l'administration** : l'API n'en lit que les fonctions, les études et leurs dates, avec [`person_career.sql`](../../../../../../contracts/worldincontext/v1/person_career.sql).

Les autres imports ne lisent toujours pas ces informations.

## Les études

Une étude est une fonction de la personne dans une école, avec la référence `student`. Le titre donne le diplôme et la matière. Elle se saisit aussi à la main.

- **La source** est Wikidata. Ni l'Assemblée ni le Sénat ne publient les études dans leurs données ouvertes.
- **Qui est lu.** Seulement les personnes déjà ici dont Wikidata connaît une étude. Toute leur fiche Wikidata est alors importée et reliée à la leur.
- **Ce qui manque.** En décembre 2026, Wikidata connaît une étude pour 305 des 963 personnes en fonction : 526 études, dont 115 ont une date et 79 un diplôme ou une matière. L'import a duré 23 minutes. Une date de fin absente ne veut pas dire que les études continuent.
- **Une école peut en dire long**, par exemple sur une religion. Pour ne pas montrer une étude, supprimez cette fonction de la fiche. Elle ne revient que si Wikidata change les études de cette personne.

## Dans l'application

La fiche d'une personne qui vote montre ses fonctions du jour, puis **Toute la carrière** : les fonctions principales d'abord, les commissions et les groupes ensuite. Ses études y sont aussi.

- **Comment la fiche est retrouvée.** Chaque import donne à la personne le code qu'elle a dans les votes, comme `assemblee-nationale` et `PA123`. Vous pouvez l'ajouter à la main : c'est une donnée de la catégorie Identifier.
- **Les sénateurs** ont un code à l'Assemblée et un autre au Sénat. `france-senators` les relie quand les deux listes officielles donnent le même nom complet et la même date de naissance exacte, et une seule personne de chaque côté. Un nom seul ne suffit jamais.
- **Plusieurs sources.** Si deux fiches de la même personne sont reliées, une fonction donnée deux fois n'apparaît qu'une fois. Une autre source que celle du lien ajoute les études, et les fonctions décrites en entier : un titre, une organisation et une fin. Sans fin, Wikidata a souvent oublié que la fonction est terminée. Le reste est dans l'administration.

## Les dirigeants d'un pays

Sur la fiche d'un pays, d'une région ou d'une ville, un dirigeant dont la carrière est connue s'ouvre sur la même page. Les autres mènent à la source de leur mandat, comme avant.

- **Le lien est un code**, jamais un nom. L'API cherche les codes de la personne qui gouverne ([`django-mandates`](../../../../../django-mandates/README.md)) parmi ceux des fiches d'OrganizationAtlas, avec [`leader_careers.sql`](../../../../../../contracts/worldincontext/v1/leader_careers.sql).
- **En France**, Wikidata donne le numéro d'un ministre ou d'un maire à l'Assemblée. `wikidata-heads` et `wikidata-ministers` l'enregistrent, et il mène à la carrière, aux votes et aux intérêts déclarés.
- **Ailleurs**, `world-leaders` lit dans Wikidata les chefs d'État et de gouvernement déjà connus de `wikidata-heads`. En décembre 2026, l'import a lu 336 personnes en 31 minutes, car Wikidata demande une pause entre deux questions. Depuis, les personnes sont demandées et enregistrées 25 par 25 : c'est plus rapide, et si l'import s'arrête, le suivant continue. Ensuite, seuls ceux dont la carrière a changé sont relus.
- **Ministres et maires des autres pays** : ils n'ont pas de carrière, sauf si vous importez leur fiche avec `import_person wikidata Q…`. Le lien apparaît alors tout seul.
- **Wikidata oublie des fins.** Une ancienne fonction peut y paraître encore en cours.

## Ajouter une source

Écrivez un fournisseur qui produit des `PersonRecord` pour une source de personnes d'OrganizationAtlas, puis un `PeoplePipeline` de quelques lignes dans [`pipelines.py`](pipelines.py).
