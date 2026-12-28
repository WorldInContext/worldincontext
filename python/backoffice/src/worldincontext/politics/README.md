# La vie politique

```sh
python manage.py run_pipeline assemblee-people assemblee-texts assemblee-sittings assemblee-ballots assemblee-reports   # législature actuelle, après les frontières
python manage.py run_pipeline assemblee-14 assemblee-15 assemblee-16 assemblee-reports-15 assemblee-reports-16          # les précédentes, une seule fois
```

La source est [l'Assemblée nationale](https://data.assemblee-nationale.fr/), sous Licence Ouverte, sans compte ni clé.

**Load everything** les charge aussi. Ensuite, l'agenda et les scrutins sont redemandés toutes les 6 heures, et le reste chaque jour.

| Import | Contenu | Délai de publication mesuré en décembre 2026 |
|---|---|---|
| `assemblee-people` | Noms des députés, groupes et législatures. Commencez par lui | Fichier refait chaque jour |
| `assemblee-texts` | Dossiers législatifs de la 17e législature | Fichier refait par moments ; deux semaines sans changement pendant les vacances |
| `assemblee-sittings` | Séances publiques et réunions de commission, passées et à venir | Le jour même |
| `assemblee-ballots` | Scrutins publics, avec le vote de chaque député | Fichier refait au moins chaque jour |
| `assemblee-reports` | Compte rendu intégral des séances | 7 à 10 jours après la séance, en général |
| `hatvp-declarations` | Intérêts déclarés par les députés | Redemandé tous les 7 jours |
| `assemblee-14`, `assemblee-15`, `assemblee-16` | Dossiers, agenda et scrutins depuis 2012 | Ne changent plus |
| `assemblee-reports-15`, `assemblee-reports-16` | Comptes rendus depuis 2017 | Ne changent plus |

À savoir :

- **Ce n'est pas du direct.** Pendant une séance, l'agenda dit ce qui est prévu, pas ce qui se passe.
- **Seuls les scrutins publics existent.** La plupart des votes se font à main levée : personne ne publie qui a voté quoi.
- **Motions de censure.** Seules les voix pour sont comptées, comme le veut la Constitution. La source écrit « 0 contre » ; l'import laisse ce nombre vide.
- **14e législature.** Pour la moitié des scrutins, la source ne nomme que les députés qui n'ont pas suivi leur groupe : le scrutin porte alors `detail = dissenters`. Son agenda et ses débats ne sont pas publiés.
- **Absents.** Un député absent n'est dans aucune liste. S'il a dit ensuite ce qu'il voulait voter, il est noté « non-votant », avec cette intention. Le résultat officiel ne change pas.
- **Listes incomplètes.** Les votes nominatifs redonnent le total officiel pour tous les scrutins de la 17e et de la 14e, mais pas pour 4 de la 16e ni pour une trentaine de la 15e, où des noms manquent à la source.
- **Groupe inconnu.** En décembre 2024, un groupe des scrutins n'est décrit nulle part. Les votes de ses membres sont gardés, sans groupe.
- **Autres chambres.** Le scrutin du Congrès du 4 mars 2024 et les séances du Sénat sont laissés de côté. Les réservations de salle aussi.
- **Vie privée.** Les fichiers donnent aussi la date de naissance et l'adresse des députés : elles ne sont pas lues.
- **Gros fichiers.** Leur serveur coupe parfois l'envoi. Le téléchargement reprend où il s'est arrêté. Si le serveur refuse aussi la reprise, l'import échoue sans rien changer : relancez-le plus tard. En décembre 2026, c'est le cas de `assemblee-reports-15` (149 Mo).

## Les lieux de pouvoir

`wikidata-institutions` place sur la carte les parlements, les ministères, les hautes cours et le siège des fonctions publiques (présidence, gouvernement, régions), dans le monde entier. Les données viennent de Wikidata, sous licence CC0. Un déménagement daté est suivi : le Bundestag est à Bonn jusqu'en 1999, puis à Berlin.

- **Même base que les sociétés** : une institution est une organisation avec des noms, une existence et des sièges, dans le domaine `institutions`. Un annuaire officiel s'ajoute de la même façon, avec un import de quelques lignes.
- **Beaucoup de dates manquent.** Sans date d'emménagement, un lieu n'est sûr qu'à partir du jour où il a été lu. Avant, il est noté « date non confirmée », ou absent si la création n'est pas datée non plus. C'est le cas du palais de l'Élysée.
- **Personne n'est nommé.** L'import ne lit pas les titulaires. Il écarte les conjoints de dirigeants, les ambassadeurs et les fonctions religieuses.
- **Durée** : environ 20 minutes, car Wikidata limite les demandes. Renseignez `DATA_BRIDGE_WIKIDATA_USER_AGENT` pour aller plus vite.

## Ajouter une chambre

Pour ajouter une chambre, d'un autre pays ou d'une autre assemblée, écrivez un fournisseur qui produit les faits de [`django-parliament`](../../../../django-parliament/), puis des imports de quelques lignes dans `politics/pipelines.py`, avec leur `House`. L'API et l'application n'ont pas à changer.

## Les intérêts déclarés

`hatvp-declarations` lit les déclarations d'intérêts des députés, publiées par la [Haute Autorité pour la transparence de la vie publique](https://www.hatvp.fr/open-data/) sous Licence Ouverte. La fiche d'une personne les montre à côté de ses votes, avec leur date et un lien vers le document.

- **Des faits, pas un jugement.** Aucune note, aucune étiquette, aucun rapprochement automatique entre un intérêt et un vote.
- **Seul le rôle public est lu :** activités, conseil, organes dirigeants, participations, bénévolat et mandats. L'activité du conjoint, les collaborateurs, les commentaires libres, l'identité et le patrimoine sont laissés de côté.
- **Mots du déclarant.** Une société est écrite comme il l'a déclarée. Elle n'est pas rattachée à une entreprise connue.
- **La dernière déclaration remplace les précédentes**, à partir du jour où elle est publiée.
- **À qui est la déclaration ?** Le fichier ne le dit pas : elle est rapprochée de la liste de la HATVP par le nom et le jour du dépôt. En cas de doute, elle est mise de côté. C'est le cas de 27 déclarations sur 1 192 en décembre 2026.

Pour suivre d'autres élus, complétez `_OFFICES` dans `providers/hatvp.py`. Pour un autre pays, écrivez un fournisseur qui produit des `DeclarationFact`.
