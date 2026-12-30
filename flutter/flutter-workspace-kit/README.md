# flutter-workspace-kit

Le design system : des thèmes calculés à partir de deux couleurs, et des widgets dont l'apparence se choisit avec des variantes. Il ne connaît ni les cartes ni le métier du produit.

Les idées viennent des bibliothèques JavaScript d'Octolo ([js-ui](https://github.com/octolo/js-ui), [js-builder](https://github.com/octolo/js-builder), [js-overlay](https://github.com/octolo/js-overlay), [js-dynamic-form](https://github.com/octolo/js-dynamic-form), [js-calendar](https://github.com/octolo/js-calendar)). Le code est écrit pour Flutter.

## Voir le résultat

```sh
cd flutter/flutter-workspace-kit/example
flutter run -d chrome
```

La galerie montre chaque widget. Son panneau change le thème, les couleurs, le rayon et la bordure.

## Démarrage

```dart
final themes = ThemeController(themes: WorkspaceThemes.all);

ListenableBuilder(
  listenable: themes,
  builder: (context, _) => MaterialApp(
    theme: themes.theme.data(Brightness.light),
    darkTheme: themes.theme.data(Brightness.dark),
    themeMode: themes.mode, // clair, sombre ou celui du système
    home: const Home(),
  ),
);

themes.select('aurora');
themes.setMode(ThemeMode.dark);
themes.customize(primary: Colors.teal, radius: 16); // par-dessus le thème choisi
```

`onChanged` et `ThemeSettings.toJson()` servent à enregistrer le choix. L'application décide où.

## Créer un thème

Deux couleurs suffisent. Le fond, les textes, les bordures et les couleurs d'état sont calculés, en clair et en sombre.

```dart
const ocean = WorkspaceTheme(
  id: 'ocean',
  label: 'Océan',
  primary: Color(0xFF0C4A6E),
  secondary: Color(0xFF14B8A6),
  radius: 16,
  borderWidth: 1,
);
```

Ajoutez-le à la liste `themes` : aucun écran n'est à modifier. Trois niveaux de personnalisation :

1. **Imposer une couleur.** Les autres s'y adaptent. Avec un `surface` sombre, le texte devient clair.

   ```dart
   palette: (primary, secondary, brightness) =>
       Palette(primary, secondary, brightness, surface: const Color(0xFFFBF5E9)),
   ```

2. **Changer le calcul.** `palette` est une fonction. Elle peut utiliser `mix`, `readableOn`, `blackOrWhiteOn` et `contrastRatio`.
3. **Ajouter ses propres valeurs**, comme les couleurs d'une carte, calculées à partir du thème fini :

   ```dart
   extensions: [(tokens) => MapStyle(water: mix(tokens.palette.background, Colors.blue, 0.2))],
   ```

Pour changer l'apparence d'une seule zone, entourez-la de `Theme(data: ocean.data(Brightness.dark), child: …)`.

### Lisibilité

Les couleurs calculées respectent les contrastes WCAG AA : 4,5 pour les textes et 3 pour les contours utiles. Un test le vérifie sur 500 paires de couleurs tirées au hasard.

Une couleur que vous imposez n'est jamais corrigée. Vérifiez-la dans un test :

```dart
expect(ocean.tokens(Brightness.dark).palette.contrastProblems(), isEmpty);
```

`primary` et `secondary` restent celles que vous donnez, sauf si elles se confondent avec le fond. Pour écrire avec, passez par `palette.readable(couleur)`.

## Widgets et variantes

| Widget | Rôle |
|---|---|
| `Surface` | Boîte de base des autres widgets |
| `Panel` | Titre, actions, contenu défilant et pied |
| `SplitLayout` | Zone principale et panneau latéral, placé dessous sur un petit écran |
| `ActionButton` | Bouton avec texte, icône ou les deux |
| `ListRow` | Ligne d'une liste |
| `Tag`, `Notice` | Étiquette et message |
| `ScaleLegend` | Légende d'une échelle de couleurs, `ColorScale` |
| `ThemeSettingsView` | Tous les réglages d'apparence, à placer dans un panneau ou un dialogue |

Ils partagent deux réglages :

- `tone` dit ce que le widget exprime : `neutral`, `primary`, `secondary`, `success`, `warning`, `danger`, `info`.
- `variant` dit comment le dessiner : `plain`, `outlined`, `tonal`, `filled`, `glass`.

`ListRow` fait exception : elle suit seulement l'état sélectionné.

Une variante est une fonction, donc une application ajoute les siennes sans modifier la bibliothèque :

```dart
final ticket = Variant.tonal.adapt(
  (look, tokens) => look.copyWith(corners: BorderRadius.zero),
);

Panel(variant: ticket, title: 'Billet', child: …);
```

Les widgets de Flutter (`Slider`, `SegmentedButton`, `Tooltip`, calendriers) suivent aussi le thème.

## Fenêtres superposées

| Élément | Rôle |
|---|---|
| `showModal` | Fenêtre avec titre, contenu défilant et boutons |
| `showToast` | Message court, avec une action au choix |

Échap ferme tout ce qui peut l'être, puis le clavier revient au bouton qui a ouvert. `showModal(dismissible: false)` impose une réponse.

## Champs

| Champ | Valeur |
|---|---|
| `InputField` | Texte, paragraphe (`lines`) ou mot de passe (`secret`) |
| `SelectField` | Une réponse dans un menu |

Ils ont tous `label`, `value`, `onChanged`, `help`, `error` et `required`. Sans `onChanged`, le champ est désactivé. Un champ vide vaut `null`. Ceux qui ont un cadre acceptent aussi `variant` et `tone`.

Pour créer un champ qui ressemble aux autres, étendez `Field` et utilisez sa méthode `decoration`.

### Formulaire

`Bound` relie n'importe quel champ au `FormController`, sous un nom :

```dart
FormArea(
  controller: form,
  child: Column(children: [
    Bound<String>(
      name: 'email',
      label: 'E-mail',
      required: true,
      check: (email) => email!.contains('@') ? null : 'Il manque le @.',
      builder: (field) => InputField(
        label: field.label,
        value: field.value,
        error: field.error,
        required: field.required,
        onChanged: field.change,
      ),
    ),
  ]),
);

if (form.validate()) send(form.values);
form.reject({'email': 'Refusé par le serveur.'});
```

`validate` montre les erreurs et va à la première. Une erreur disparaît dès que son champ est corrigé, ou modifié si elle vient du serveur.

## Limites de cette version

- `glass` laisse voir 14 % du fond. Son contraste dépend donc de ce qu'il recouvre.
- Pas encore de panneaux déplaçables, de tableaux ni de graphiques. Côté champs, le package a le texte et le choix dans un menu ; il manque les nombres, les dates, les cases à cocher, l'envoi de fichiers, les codes à usage unique et les groupes répétables.
- Un message `showToast` passe sous une fenêtre ouverte. Dans une fenêtre, utilisez `Notice`.
- Les textes affichés sont fournis par l'application. Les rares textes par défaut, comme « Show » ou ceux de `ThemeSettingsView`, sont en anglais et se remplacent. « Fermer » suit la langue de Flutter.
- Le package n'est pas sur pub.dev. En version 0.x, l'API peut changer ; le journal le signale.

## Contribuer

Voir [`flutter/README.md`](../README.md#développer).

## Licence

Apache 2.0.
