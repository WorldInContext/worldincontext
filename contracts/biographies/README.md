# Contrat SQL de `biographies`

Ce contrat décrit les tables de `django-biographies` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée un dossier `v2`. Les tests Python exécutent les requêtes de `v1` sur PostgreSQL.

| Fichier | Rôle |
|---|---|
| [`domains.sql`](v1/domains.sql) | Les domaines qui ont des personnes : sciences, arts… |
| [`person.sql`](v1/person.sql) | La fiche d'une personne |
| [`steps.sql`](v1/steps.sql) | Les étapes de sa vie |
| [`sources.sql`](v1/sources.sql) | Les sources à citer |
| [`creation_domains.sql`](v1/creation_domains.sql) | Les domaines qui ont des découvertes ou des œuvres |
| [`creations.sql`](v1/creations.sql) | Les découvertes et les œuvres d'une personne |
| [`creation_sources.sql`](v1/creation_sources.sql) | Les sources à citer avec elles |

Les personnes d'un jour ou d'un territoire se cherchent avec la géographie du produit : voir [`people.sql`](../worldincontext/v1/people.sql) et [`creations.sql`](../worldincontext/v1/creations.sql).

## Règles

- Les tables portent le préfixe `django_biographies_`. `person`, `step` et `creation` suivent le [contrat temporel](../temporal-core/README.md) version 1.
- Plusieurs sources peuvent décrire la même personne, sous le même `code` : au lecteur de choisir laquelle croire d'abord.
- `step.person` est le `code` d'une personne, quelle que soit la source de l'étape.
- Une étape sans date a des bornes `unknown` : elle a eu lieu, sans qu'on sache quand. Ne jamais la placer dans le temps.
- Une fin `unknown` ne veut pas dire que l'étape dure encore.
- Naître, étudier et travailler dans un pays sont trois choses : ne jamais en déduire une nationalité.
- `born` et `died` sont des mots à montrer, pas des dates à calculer. `died` est vide pour une personne en vie, et aussi quand la date est inconnue.
- `renown` ne sert qu'à trier. Il ne dit rien de la valeur d'une personne.
- La table des sources est commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#sources). Ne jamais montrer ce que dit une source dont `is_published` est faux.
- `created_by`, `created_at`, `updated_by` et `updated_at` ne font pas partie du contrat.
- Une création d'avant l'an 1 a un début `open` : elle existe déjà au premier jour de la carte.
- `creation.place_kind` dit ce qu'est son lieu. Une œuvre gardée dans un pays a souvent été faite ailleurs.
- `creation.authors` nomme des auteurs que `person` ne décrit pas toujours.
