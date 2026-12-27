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
            side: Padding(
              padding: const EdgeInsets.all(16),
              child: Panel(
                title: 'Theme',
                scrollable: true,
                child: ThemeSettingsView(controller: controller),
              ),
            ),
          ),
        ),
      ),
    ),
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
