import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'fields.dart';
import 'overlays.dart';

/// A variant that the package does not have: square, with a thick line around.
final ribbon = Variant(
  (tokens, tone) => Variant.tonal
      .resolve(tokens, tone)
      .copyWith(
        corners: BorderRadius.zero,
        side: tokens.side(tokens.palette.tone(tone), 3),
      ),
);

const swatches = [
  Color(0xFF1F6FB2),
  Color(0xFF69DFA4),
  Color(0xFFE0592A),
  Color(0xFFC2185B),
  Color(0xFFF2C230),
  Color(0xFF273583),
];

void main() => runApp(Gallery());

class Gallery extends StatelessWidget {
  Gallery({super.key, ThemeController? controller})
    : controller = controller ?? ThemeController(themes: WorkspaceThemes.all);

  final ThemeController controller;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) => MaterialApp(
      title: 'flutter_workspace_kit',
      debugShowCheckedModeBanner: false,
      theme: controller.theme.data(Brightness.light),
      darkTheme: controller.theme.data(Brightness.dark),
      themeMode: controller.mode,
      home: Scaffold(
        body: SafeArea(
          child: SplitLayout(
            sideWidth: 340,
            main: const _Widgets(),
            side: _Settings(controller),
          ),
        ),
      ),
    ),
  );
}

class _Settings extends StatelessWidget {
  const _Settings(this.controller);

  final ThemeController controller;

  @override
  Widget build(BuildContext context) {
    final theme = controller.theme;
    return Padding(
      padding: const EdgeInsets.all(16),
      child: Panel(
        title: 'Theme',
        scrollable: true,
        actions: [
          ActionButton(
            label: 'Forget my changes',
            icon: Icons.restart_alt,
            iconOnly: true,
            variant: Variant.plain,
            onPressed: () => controller.select(controller.base.id),
          ),
        ],
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 12,
          children: [
            SegmentedButton<ThemeMode>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: ThemeMode.system, label: Text('Auto')),
                ButtonSegment(value: ThemeMode.light, label: Text('Light')),
                ButtonSegment(value: ThemeMode.dark, label: Text('Dark')),
              ],
              selected: {controller.mode},
              onSelectionChanged: (modes) => controller.setMode(modes.single),
            ),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final choice in controller.themes)
                  ActionButton(
                    label: choice.label,
                    variant: choice.id == controller.base.id
                        ? Variant.filled
                        : Variant.outlined,
                    onPressed: () => controller.select(choice.id),
                  ),
              ],
            ),
            _Swatches(
              label: 'Primary',
              selected: theme.primary,
              onSelected: (color) => controller.customize(primary: color),
            ),
            _Swatches(
              label: 'Secondary',
              selected: theme.secondary,
              onSelected: (color) => controller.customize(secondary: color),
            ),
            Text('Radius: ${theme.radius.round()}'),
            Slider(
              label: 'Radius',
              max: 24,
              divisions: 24,
              value: theme.radius.clamp(0, 24),
              onChanged: (value) => controller.customize(radius: value),
            ),
            Text('Border: ${theme.borderWidth.round()}'),
            Slider(
              label: 'Border',
              max: 4,
              divisions: 4,
              value: theme.borderWidth.clamp(0, 4),
              onChanged: (value) => controller.customize(borderWidth: value),
            ),
          ],
        ),
      ),
    );
  }
}

class _Swatches extends StatelessWidget {
  const _Swatches({
    required this.label,
    required this.selected,
    required this.onSelected,
  });

  final String label;
  final Color selected;
  final ValueChanged<Color> onSelected;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    spacing: 6,
    children: [
      Text(label),
      Wrap(
        children: [
          for (final (index, color) in swatches.indexed)
            IconButton(
              tooltip: '$label ${index + 1}',
              isSelected: color == selected,
              onPressed: () => onSelected(color),
              icon: Icon(Icons.circle_outlined, color: color),
              selectedIcon: Icon(Icons.circle, color: color),
            ),
        ],
      ),
    ],
  );
}

class _Widgets extends StatelessWidget {
  const _Widgets();

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    padding: const EdgeInsets.all(16),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 16,
      children: [
        Panel(
          title: 'Buttons',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 12,
            children: [
              for (final (name, variant) in [
                ('Filled', Variant.filled),
                ('Tonal', Variant.tonal),
                ('Outlined', Variant.outlined),
                ('Plain', Variant.plain),
              ])
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final tone in [
                      Tone.primary,
                      Tone.secondary,
                      Tone.neutral,
                      Tone.danger,
                    ])
                      ActionButton(
                        label: '$name ${tone.name}',
                        variant: variant,
                        tone: tone,
                        onPressed: () {},
                      ),
                  ],
                ),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  for (final size in ControlSize.values)
                    ActionButton(
                      label: 'Size ${size.name}',
                      icon: Icons.public,
                      size: size,
                      onPressed: () {},
                    ),
                  const ActionButton(label: 'Disabled', onPressed: null),
                ],
              ),
            ],
          ),
        ),
        Columns(
          minWidth: 280,
          children: [
            Panel(
              title: 'List',
              padding: const EdgeInsets.all(8),
              footer: const Text('3 lines'),
              child: Column(
                children: [
                  ListRow(
                    label: 'Selected line',
                    detail: 'With a detail',
                    leading: const Icon(Icons.map_outlined),
                    trailing: const Tag('Available', tone: Tone.success),
                    selected: true,
                    onTap: () {},
                  ),
                  ListRow(
                    label: 'Line that opens',
                    leading: const Icon(Icons.map_outlined),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () {},
                  ),
                  const ListRow(
                    label: 'Line that does nothing',
                    detail: 'It stays readable',
                    leading: Icon(Icons.block),
                  ),
                ],
              ),
            ),
            Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 12,
              children: [
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final tone in Tone.values) Tag(tone.name, tone: tone),
                  ],
                ),
                for (final tone in [Tone.info, Tone.warning, Tone.danger])
                  Notice(
                    title: 'Notice: ${tone.name}',
                    message: 'The text adapts to the fill.',
                    icon: Icons.info_outline,
                    tone: tone,
                  ),
                Notice(
                  message: 'A variant added by the application.',
                  tone: Tone.secondary,
                  variant: ribbon,
                ),
              ],
            ),
          ],
        ),
        const OverlaysPanel(),
        const FormPanel(),
        const MoreFieldsPanel(),
      ],
    ),
  );
}
