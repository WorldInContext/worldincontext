import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

/// Everything that opens over the page.
class OverlaysPanel extends StatelessWidget {
  const OverlaysPanel({super.key});

  @override
  Widget build(BuildContext context) {
    Widget opener(String label, VoidCallback open) =>
        ActionButton(label: label, variant: Variant.tonal, onPressed: open);
    return Panel(
      title: 'Overlays',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 12,
        children: [
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              opener('Modal', () => _modal(context)),
              Tooltip(
                message: 'Flutter tooltips follow the theme',
                child: opener('Tooltip', () {}),
              ),
            ],
          ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final tone in [Tone.neutral, Tone.success, Tone.danger])
                opener(
                  'Toast: ${tone.name}',
                  () => showToast(context, 'Something happened', tone: tone),
                ),
              opener(
                'Toast with an action',
                () => showToast(
                  context,
                  'Line removed',
                  icon: Icons.delete,
                  actionLabel: 'Undo',
                  onAction: () => showToast(context, 'Line restored'),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Future<void> _modal(BuildContext context) => showModal<void>(
    context,
    title: 'New view',
    icon: Icons.map_outlined,
    builder: (_) => const _ViewSettings(),
    actions: (context) => [
      ActionButton(
        label: 'Cancel',
        variant: Variant.outlined,
        tone: Tone.neutral,
        onPressed: () => Navigator.pop(context),
      ),
      ActionButton(label: 'Create', onPressed: () => Navigator.pop(context)),
    ],
  );
}

class _ViewSettings extends StatefulWidget {
  const _ViewSettings();

  @override
  State<_ViewSettings> createState() => _ViewSettingsState();
}

class _ViewSettingsState extends State<_ViewSettings> {
  String? _name = 'Population';
  String? _unit = 'people';

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    spacing: 16,
    children: [
      InputField(
        label: 'Name',
        value: _name,
        onChanged: (value) => setState(() => _name = value),
      ),
      SelectField(
        label: 'Unit',
        value: _unit,
        options: const [
          Option('people', 'People'),
          Option('density', 'People per km²'),
        ],
        onChanged: (value) => setState(() => _unit = value),
      ),
    ],
  );
}
