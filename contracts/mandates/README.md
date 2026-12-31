# Contrat SQL de `mandates`

Ce contrat décrit les tables de `django-mandates` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée un dossier `v2`. La requête de référence est [`v1/holders.sql`](v1/holders.sql) ; les tests Python et Rust l'exécutent.

## Tables (version 1)

Toutes portent le préfixe `django_mandates_`.

| Table | Colonnes utiles |
|---|---|
| `term` | `person_id`, `office_id`, `source_id`, `title`, `constituency`, `end_reason`, `evidence`, et les colonnes du [contrat temporel](../temporal-core/README.md) version 1 |
| `office` | `role_id`, `subject_kind`, `subject_key`, `code`, `name`, `is_shared` |
| `role` | `key`, `name`, `position` |
| `person` | `id`, `name`, `given_name`, `family_name`, `same_as_id` |
| `personcode` | `person_id`, `scheme_id`, `code` |
| `identifierscheme` | `key`, `name` |

## Règles

- `source_id` renvoie à la table des sources, commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#sources). Ne jamais montrer ce que dit une source dont `is_published` est faux.
- Un mandat vient d'une seule source. La même personne au même poste a donc une ligne par source : regroupez-les par `person_id`, ne comptez pas les lignes.
- `person.same_as_id` désigne la ligne à utiliser à la place, quand deux sources nommaient la même personne. Il n'y a jamais plus d'une étape à suivre.
- `office.is_shared` est vrai si plusieurs personnes occupent normalement ce poste ensemble, comme les membres d'un gouvernement. S'il est faux et que plusieurs personnes sortent, les sources se contredisent ou la date tombe dans une période de transition incertaine.
- `subject_key` est l'identifiant stable du sujet dans l'application qui le possède.
- L'absence de ligne signifie que ce système n'a rien enregistré, pas que le poste était vacant.

## Colonnes d'audit

`created_by`, `created_at`, `updated_by` et `updated_at` servent au suivi interne et ne font pas partie du contrat. Un lecteur ne doit ni les utiliser ni les publier.
