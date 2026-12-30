# Logo et icônes

| Dossier | Contenu |
|---|---|
| [`logo`](logo/) | Le logo : un globe et le curseur du temps. `logo-small.svg` est sa version simplifiée, jusqu'à 40 pixels |
| [`icons`](icons/) | Les icônes d'une seule couleur, sur une grille de 24 × 24, réunies dans une police |

## Changer le logo

Modifiez les deux SVG, puis écrivez les icônes de chaque système :

```sh
node design/logo/export.cjs    # demande le paquet playwright et son Chromium
```

Le logo d'une seule couleur, en haut de l'application, est l'icône `logo` de la police.

## Ajouter une icône

[`draw.py`](icons/draw.py) décrit chaque icône par ses traits, de 2 unités de large et aux bouts ronds. Ajoutez-y le dessin, puis son nom français dans `metadata.json`, et créez le SVG :

```sh
pip install skia-pathops fonttools
python design/icons/draw.py
```

La police est compilée par [icon-foundry](https://github.com/octolo/icon-foundry), installé avec `npm run setup`. Depuis ce dépôt, avec `FOUNDRY` pour l'adresse du sien :

```sh
mkdir -p "$FOUNDRY/fonts/worldincontext" && cp -r design/icons/. "$FOUNDRY/fonts/worldincontext/"
# La première fois, ajoutez "fonts/worldincontext/icon-foundry.json" à icon-foundry.config.json.
(cd "$FOUNDRY" && for step in codepoints build test; do npm run $step -- --font worldincontext; done)
cp "$FOUNDRY/fonts/worldincontext/codepoints.json" design/icons/
cp "$FOUNDRY/dist/worldincontext/fonts/regular.ttf" flutter/worldincontext/assets/fonts/WorldInContextIcons.ttf
```

Ajoutez enfin l'icône à [`icons.dart`](../flutter/worldincontext/lib/src/icons.dart), avec le code écrit dans `codepoints.json`. Un code donné ne change jamais.
