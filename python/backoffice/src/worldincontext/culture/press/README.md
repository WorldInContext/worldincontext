# Les médias et leurs propriétaires

À qui appartient un journal, une radio ou une chaîne, et à qui appartient ce propriétaire. Ce sont des [liens](../../links/README.md), avec deux sortes de plus : un pays a des médias (`publishes-media`), un propriétaire possède un média ou une société (`owns-media`). Il n'y a pas de modèle à part.

```sh
python manage.py run_pipeline french-media wikidata-media   # après les frontières
```

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `french-media` | [Médias français, qui possède quoi ?](https://github.com/mdiplo/Medias_francais), Le Monde diplomatique et Acrimed | ODC-By 1.0 | Les principaux médias d'information français et leurs actionnaires, avec les parts : 525 liens, dans leur état de décembre 2024 |
| `wikidata-media` | [Wikidata](https://www.wikidata.org/) | CC0 | Fin 2026 : 3 570 liens pour les médias du monde les plus connus, jusqu'à quatre propriétaires au-dessus d'eux |

Aucun compte, aucune clé, aucun coût.

L'API les donne avec `/v1/links/{kind}/{key}` : `territory` et son identifiant pour un pays, puis le `kind` et la `key` de chaque partie, `media`, `organization` ou `person`.

## À savoir

- **France.** L'édition lue est celle de décembre 2024 : les ventes faites depuis n'y sont pas, et rien n'est montré avant, car la source ne dit pas depuis quand. Quand une autre est publiée, l'import s'arrête et le dit, car sa date est à changer dans `providers/french_media.py`. Les médias disparus et les parts de 0 % sont mis de côté.
- **Monde.** Un média est gardé s'il a une page dans au moins dix Wikipédias et un propriétaire connu. Un média sans propriétaire connu n'est donc pas montré comme indépendant : il est absent.
- **Dates.** Wikidata les donne rarement. Sans elles, un lien est possible pendant la vie commune du propriétaire et de ce qu'il possède, et l'application dit que le début n'est pas connu. Un ancien propriétaire sans date est mis de côté.
- **Parts.** « contrôle » et « société mère » sont les mots de la source quand elle n'a pas de chiffre. Rien n'est calculé : posséder la moitié d'une société qui possède la moitié d'un journal n'est écrit nulle part.
- **Doublons.** La France est dans les deux sources, chacune sous son nom. Rien ne les rapproche.
- **Personnes.** Seulement leur nom, ce qu'elles possèdent et depuis quand.

## Ajouter une source

Écrivez dans `providers/` un fournisseur qui produit des `LinkRecord` avec les deux sortes de `culture/press/records.py`, puis un `LinkPipeline` dans `pipelines.py`. L'API et l'application ne changent pas.
