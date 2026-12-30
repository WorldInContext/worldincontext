# L'argent public

Ce que les administrations d'un pays dépensent et encaissent, au total et par catégorie, en % du PIB.

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `eurostat-public-spending` | [Eurostat, gov_10a_exp](https://ec.europa.eu/eurostat/databrowser/view/gov_10a_exp/default/table) | CC BY 4.0 | Dépenses publiques, au total et selon les dix fonctions de la nomenclature COFOG |
| `eurostat-taxes` | [Eurostat, gov_10a_taxag](https://ec.europa.eu/eurostat/databrowser/view/gov_10a_taxag/default/table) | CC BY 4.0 | Impôts et cotisations, au total et par type d'impôt |

Les deux couvrent l'Union européenne, l'Islande, la Norvège et la Suisse, chaque année depuis 1995 au plus tôt, et passent après les frontières.

## Une répartition

Un total et ses parts sont le même indicateur. Le total n'a pas de dimension ; une part en a une, comme `{"public-function": "health"}`. La carte et la course ne comparent que les totaux. La fiche montre le total, puis ses parts, de la plus grande à la plus petite.

Pour ajouter une source, écrivez un fournisseur qui donne `dimensions` à ses `PopulationRecord`, avec les codes de `SPENDING` ou de `TAXES` dans [`pipelines.py`](pipelines.py). Une source qui ne donne qu'un total n'a pas besoin de code : voir [« Ajouter une source sans code »](../../../README.md#ajouter-une-source-sans-code).

## À savoir

- **% du PIB n'est pas une part du PIB.** Une grande partie des dépenses publiques est reversée aux ménages et aux entreprises.
- **Arrondis.** Eurostat arrondit chaque chiffre à 0,1 : la somme des parts peut différer un peu du total.
- **Impôts non recouvrés.** Eurostat les retire du total des impôts, mais pas de chaque impôt.
- **Impôts pour l'Union européenne.** Les droits de douane versés à l'Union sont comptés dans le pays qui les perçoit.
- **Deux totaux courants pour les impôts.** Celui-ci comprend les cotisations imputées des employeurs publics : 45,5 % du PIB en France en 2023, contre 43,8 % sans elles.
