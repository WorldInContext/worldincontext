import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

/// Everything that opens over the page.
class OverlaysPanel extends StatelessWidget {
  const OverlaysPanel({super.key});

  @override
  Widget build(BuildContext context) {
    void done(String message) => showToast(context, message);
    final entries = [
      MenuEntry('Rename', icon: Icons.edit, onPressed: () => done('Renamed')),
      MenuEntry(
        'Export',
        icon: Icons.download,
        children: [
          MenuEntry('CSV', onPressed: () => done('Exported to CSV')),
          MenuEntry('JSON', onPressed: () => done('Exported to JSON')),
        ],
      ),
      const MenuEntry('Unavailable', icon: Icons.block),
      const MenuEntry.divider(),
      MenuEntry(
        'Delete',
        icon: Icons.delete,
        tone: Tone.danger,
        onPressed: () => done('Deleted'),
      ),
    ];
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
              opener('Confirmation', () => _delete(context)),
              for (final edge in DrawerEdge.values)
                opener('Drawer: ${edge.name}', () => _drawer(context, edge)),
              MenuButton(label: 'Menu', entries: entries),
              Popover(
                builder: (context, toggle, focusNode) => ActionButton(
                  label: 'Popover',
                  variant: Variant.tonal,
                  focusNode: focusNode,
                  onPressed: toggle,
                ),
                content: (_) => const Text(
                  'A small panel next to its button. A click elsewhere or '
                  'Escape closes it.',
                ),
              ),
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
                  onAction: () => done('Line restored'),
                ),
              ),
            ],
          ),
          ContextMenu(
            entries: entries,
            child: const Notice(
              message: 'Right click here, or press for a long time.',
              icon: Icons.mouse,
              tone: Tone.neutral,
            ),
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

  Future<void> _delete(BuildContext context) async {
    final yes = await confirm(
      context,
      title: 'Delete this view?',
      message: 'The view is removed for everyone. The data stays.',
      confirmLabel: 'Delete',
      icon: Icons.warning_amber,
      tone: Tone.danger,
    );
    if (context.mounted) showToast(context, yes ? 'Deleted' : 'Kept');
  }

  Future<void> _drawer(BuildContext context, DrawerEdge edge) =>
      showDrawerPanel<void>(
        context,
        title: 'Filters',
        edge: edge,
        builder: (_) => const _ViewSettings(),
        actions: (context) => [
          ActionButton(label: 'Apply', onPressed: () => Navigator.pop(context)),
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
  bool? _shared = true;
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
      CheckField(
        label: 'Shared with the team',
        toggle: true,
        value: _shared,
        onChanged: (value) => setState(() => _shared = value),
      ),
    ],
  );
}
