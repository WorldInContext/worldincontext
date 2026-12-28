# Zones exposées aux inondations

La part de chaque pays, région ou département que couvrirait une inondation rare, pour le monde entier. « Rare » veut dire centennale : une chance sur cent d'arriver chaque année.

```sh
python manage.py run_pipeline aqueduct-river-floods aqueduct-coastal-floods aqueduct-coastal-floods-projections   # après les frontières
```

| Import | Indicateur | Période |
|---|---|---|
| `aqueduct-river-floods` | Zones exposées aux crues | Climat de référence, 1980 |
| `aqueduct-coastal-floods` | Zones exposées à la mer | Climat de référence |
| `aqueduct-coastal-floods-projections` | Projection : zones exposées à la mer | 2030, 2050 et 2080 |

La source est [Aqueduct Floods](https://aqueduct.wridata.org/AqueductFloods20/index.html), du World Resources Institute. Sans compte ni clé, « [sans restriction d'usage ni de diffusion](https://developers.google.com/earth-engine/datasets/catalog/WRI_Aqueduct_Flood_Hazard_Maps_V2) », en citant le WRI. Un import prend quelques minutes au plus.

## Ce que les chiffres disent

- **Un modèle, pas des inondations observées.** Le statut est « estimé », ou « projection » pour l'avenir.
- **Sans les digues.** Les Pays-Bas ont donc un chiffre élevé alors qu'ils sont bien protégés.
- **Au moins 10 cm d'eau.** Ce seuil est notre choix : voir `DEPTH` dans `providers/aqueduct.py`. Le lit habituel des rivières et les lacs ne comptent pas.
- **Pas de ville.** Les mailles font environ 1 km, et la source déconseille ses cartes pour un lieu précis. Ni pour une ville, ni pour une adresse.
- **Pas de petit territoire.** Sous 500 km², rien n'est donné. Le modèle des rivières y met parfois la même hauteur d'eau partout : il voyait 68 % d'Antigua sous l'eau. Ce seuil est notre choix : voir `SMALLEST`.
- **Ce qui manque.** Les petits cours d'eau, et la pluie qui ruisselle dans les rues.
- **Projection.** Scénario intermédiaire RCP 4.5, montée médiane de la mer, enfoncement du sol compris. À comparer avec la référence de la mer, pas avec les crues des rivières.
- **Date de référence.** Le fichier des rivières porte l'année 1980. La source ne date pas celui de la mer : il est rangé à la même année.

Les crues futures des rivières existent dans la même source, pour cinq modèles et deux scénarios. Elles ne sont pas importées.
