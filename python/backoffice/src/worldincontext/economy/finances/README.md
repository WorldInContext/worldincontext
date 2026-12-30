# L'argent public

Ce que les administrations dépensent, encaissent et doivent. Les pays se comparent en % du PIB, les collectivités françaises en euros par habitant.

## Les pays

| Import | Source | Licence | Contenu |
|---|---|---|---|
| `eurostat-public-spending` | [Eurostat, gov_10a_exp](https://ec.europa.eu/eurostat/databrowser/view/gov_10a_exp/default/table) | CC BY 4.0 | Dépenses publiques, au total et selon les dix fonctions de la nomenclature COFOG |
| `eurostat-taxes` | [Eurostat, gov_10a_taxag](https://ec.europa.eu/eurostat/databrowser/view/gov_10a_taxag/default/table) | CC BY 4.0 | Impôts et cotisations, au total et par type d'impôt |
| `imf-public-debt`, `imf-public-balance` | [FMI, World Economic Outlook](https://www.imf.org/external/datamapper/datasets/WEO) | [Conditions du FMI](https://www.imf.org/en/About/copyright-and-terms) | Dette brute et solde public depuis 1980, avec cinq ans de projections |
| `imf-public-revenue`, `imf-public-spending` | [FMI, Fiscal Monitor](https://www.imf.org/external/datamapper/datasets/FM) | Conditions du FMI | Recettes et dépenses publiques depuis 1990, avec cinq ans de projections |
| `imf-public-debt-history`, `imf-public-revenue-history`, `imf-public-spending-history` | [FMI, Public Finances in Modern History](https://www.imf.org/external/datamapper/datasets/FPP) | Conditions du FMI | Les mêmes montants depuis 1800, pour 151 pays au plus |

Eurostat couvre l'Union européenne, l'Islande, la Norvège et la Suisse, chaque année depuis 1995 au plus tôt. Pour une même année, Eurostat passe avant le FMI, et les séries courantes du FMI avant sa base historique.

**Le FMI demande une autorisation écrite pour un usage commercial** de ses chiffres (`copyright@imf.org`) et pour leur téléchargement en masse. Ces imports lisent son interface publique, trois petits fichiers par série, une fois par mois. Pour s'en passer, désactivez les sept imports `imf-…`.

## Les collectivités françaises

| Import | Contenu | Années |
|---|---|---|
| `dgfip-divisions-debt`, `dgfip-divisions-costs`, `dgfip-divisions-equipment` | Dette, dépenses de fonctionnement et d'équipement des départements et des régions | depuis 2008 |
| `dgfip-communes-debt`, `dgfip-communes-costs`, `dgfip-communes-equipment` | Les mêmes montants pour les communes | depuis 2011 |

La source est la [DGFiP](https://data.economie.gouv.fr/explore/?q=comptes+individuels), sous Licence Ouverte 2.0. Les fichiers des nouvelles années sont trouvés seuls dans son catalogue. Les dépenses de fonctionnement des départements et des régions sont aussi données par type : personnel, achats, aides à la personne, subventions, intérêts.

## Une répartition

Un total et ses parts sont le même indicateur. Le total n'a pas de dimension ; une part en a une, comme `{"public-function": "health"}`. La carte et la course ne comparent que les totaux. La fiche montre le total, puis ses parts, de la plus grande à la plus petite.

Pour ajouter une source, écrivez un fournisseur qui donne `dimensions` à ses `PopulationRecord`, avec les codes de `SPENDING`, `TAXES` ou `LOCAL_COSTS` dans [`pipelines.py`](pipelines.py). Une source qui ne donne qu'un total n'a pas besoin de code : voir [« Ajouter une source sans code »](../../../../README.md#ajouter-une-source-sans-code).

## À savoir

- **% du PIB n'est pas une part du PIB.** Une grande partie des dépenses publiques est reversée aux ménages et aux entreprises.
- **Arrondis.** Eurostat arrondit chaque chiffre à 0,1 : la somme des parts peut différer un peu du total.
- **Impôts non recouvrés.** Eurostat les retire du total des impôts, mais pas de chaque impôt.
- **Impôts pour l'Union européenne.** Les droits de douane versés à l'Union sont comptés dans le pays qui les perçoit.
- **Deux totaux courants pour les impôts.** Celui-ci comprend les cotisations imputées des employeurs publics : 45,5 % du PIB en France en 2023, contre 43,8 % sans elles.
- **Trois sources pour une dette.** La base historique ne compte parfois que l'État, sans les collectivités ni la sécurité sociale. Une marche entre deux époques peut venir du changement de source.
- **Dernières années du FMI.** Il ne dit pas quels chiffres récents sont définitifs. L'année d'avant l'édition est donc présentée comme provisoire, et les suivantes comme des projections.
- **Budget principal seul.** La dette de l'intercommunalité, du métro ou des logements sociaux n'est pas dans celle de la commune.
- **Collectivités uniques.** La Corse depuis 2018 est donnée comme une région, la Guyane et la Martinique depuis 2016 et Mayotte comme une région et un département. L'Alsace depuis 2021 est la Collectivité européenne d'Alsace. Elles ont plus de tâches que les autres, donc des chiffres plus élevés.
- **Paris.** Depuis 2019, la ville a aussi les tâches du département : ses comptes sont ceux de la commune, et le département n'a plus de chiffre.
