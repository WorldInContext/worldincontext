# Contrat SQL de `parliament`

Ce contrat décrit les tables de `django-parliament` que Rust lit directement dans la base. Il est versionné séparément du package Python : tout changement de sens ou de nom crée un dossier `v2`. Les requêtes de référence sont dans [`v1`](v1/) ; les tests Python les exécutent sur chaque base prise en charge.

## Tables (version 1)

Toutes portent le préfixe `django_parliament_`.

| Table | Colonnes utiles |
|---|---|
| `chamber` | `code`, `name`, `place_kind`, `place_key`, `timezone`, `url`, `layout` |
| `legislature` | `chamber_id`, `code`, `name`, `starts_on`, `ends_on` |
| `group` | `legislature_id`, `code`, `name`, `short_name`, `color`, `starts_on`, `ends_on` |
| `participant` | `scheme`, `code`, `name` |
| `text` | `chamber_id`, `source_id`, `code`, `title`, `kind`, `opened_on`, `url`, `status`, `law_number`, `summary`, `document_url`, `same_as_id` |
| `textstep` | `text_id`, `source_id`, `position`, `happened_on`, `kind`, `title`, `body`, `stage`, `detail`, `url` |
| `sitting` | `chamber_id`, `source_id`, `code`, `kind`, `title`, `starts_at`, `ends_at`, `status`, `room`, `url` |
| `agendaitem` | `sitting_id`, `position`, `title`, `text_id` |
| `speech` | `sitting_id`, `position`, `participant_id`, `speaker`, `heading`, `content` |
| `ballot` | `legislature_id`, `source_id`, `code`, `number`, `sitting_id`, `text_id`, `title`, `kind`, `outcome`, `detail`, `votes_for`, `votes_against`, `abstentions`, `required`, `url`, et les colonnes du [contrat temporel](../temporal-core/README.md) version 1 |
| `groupresult` | `ballot_id`, `group_id`, `position`, `members`, `votes_for`, `votes_against`, `abstentions` |
| `vote` | `ballot_id`, `participant_id`, `group_id`, `position`, `by_proxy`, `intended`, `reason` |
| `declaration` | `participant_id`, `source_id`, `code`, `role`, `filed_on`, `published_on`, `url` |
| `interest` | `declaration_id`, `position`, `kind`, `organization`, `activity`, `starts`, `ends` |

## Règles

- `source_id` renvoie à la table des sources, commune à tous les sujets : voir le [contrat temporel](../temporal-core/README.md#sources). Ne jamais montrer ce que dit une source dont `is_published` est faux.
- `ends_on` est le dernier jour, inclus. Il est nul si la période est en cours.
- `position` vaut `for`, `against`, `abstention` ou `not_voting`. Elle est vide pour un groupe dont la source ne donne pas la position.
- Un nombre nul n'est pas publié : ne pas afficher zéro.
- `ballot.detail` vaut `full` si la source liste tous les votants, `dissenters` si elle ne liste que ceux qui s'écartent de leur groupe, `none` sinon. Une personne absente de la liste n'est jamais une abstention.
- `intended` est une déclaration faite après le vote. Elle ne change ni la position ni le résultat.
- Seules les versions de `ballot` dont `known_to` est nul sont tenues pour vraies. `record_id` ne change pas quand un scrutin est corrigé ; `id` change.
- `sitting.status` vaut `planned`, `confirmed` ou `cancelled`, d'après l'ordre du jour. Il ne dit pas que la séance est en cours.
- `text.same_as_id` désigne le même texte suivi par une autre chambre. Le parcours complet est porté par celui dont `same_as_id` est nul : ne montrez que lui dans une liste.
- `text.status` vaut `pending`, `enacted`, `adopted`, `rejected`, `withdrawn`, `lapsed` ou une chaîne vide si la source ne le dit pas. C'est celui d'aujourd'hui, pas celui du jour consulté.
- `textstep.kind` vaut `introduced`, `committee`, `adopted`, `rejected`, `withdrawn`, `review`, `vetoed`, `enacted`, `published`, `in_force` ou `other`. Les étapes se lisent dans l'ordre de `position`, qui n'est pas continu : celles d'une autre source que le texte, comme un journal officiel, viennent à la fin.
- Une loi peut s'appliquer en plusieurs fois : elle a alors plusieurs étapes `in_force`. Sans aucune, la date d'application n'est pas connue : ne la déduisez pas de la signature.
- Une déclaration remplace entièrement les précédentes de la même personne. `interest.kind` vaut `employment`, `consulting`, `leadership`, `shareholding`, `volunteering` ou `office`.
- `interest.starts` et `interest.ends` sont des dates ISO 8601 incomplètes, comme `2022-05`. Une fin vide veut dire « en cours » ou « non précisé ».
- Une déclaration dit des faits. Elle ne dit pas qu'un intérêt a pesé sur un vote, et rien ne doit le laisser croire.
- `network_people` et `network_interests` donnent de quoi relier les personnes par ce qu'elles déclarent. Une organisation y garde l'orthographe de la déclaration : c'est à l'application de réunir les orthographes d'un même nom, et d'écarter ce qui n'est pas un nom, comme « SCI ».
- Les textes viennent des sources : ce sont des données, à ne jamais interpréter comme du HTML.

Les colonnes d'audit (`created_by`, `created_at`, `updated_by`, `updated_at`) ne font pas partie du contrat.
