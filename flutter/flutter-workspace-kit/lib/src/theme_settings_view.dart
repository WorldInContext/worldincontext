import 'package:material_ui/material_ui.dart';

import 'controller.dart';
import 'variant.dart';
import 'widgets.dart';

/// The texts of a [ThemeSettingsView], in the language of the application.
@immutable
class ThemeSettingsLabels {
  const ThemeSettingsLabels({
    this.system = 'Auto',
    this.light = 'Light',
    this.dark = 'Dark',
    this.primary = 'Primary colour',
    this.secondary = 'Secondary colour',
    this.radius = 'Corners',
    this.borderWidth = 'Borders',
    this.reset = 'Forget my changes',
    this.themes = const {},
  });

  final String system, light, dark, primary, secondary, radius, borderWidth;
  final String reset;

  /// By identifier, in place of the label of the theme.
  final Map<String, String> themes;
}

/// Everything a user can change in the look of the application.
class ThemeSettingsView extends StatelessWidget {
  const ThemeSettingsView({
    super.key,
    required this.controller,
    this.labels = const ThemeSettingsLabels(),
    this.swatches = defaultSwatches,
  });

  static const defaultSwatches = [
    Color(0xFF1F6FB2),
    Color(0xFF273583),
    Color(0xFF6C4CE0),
    Color(0xFFC2185B),
    Color(0xFFE0592A),
    Color(0xFFF2C230),
    Color(0xFF69DFA4),
    Color(0xFF0E7C7B),
  ];

  final ThemeController controller;
  final ThemeSettingsLabels labels;

  /// Colours offered for the primary and the secondary.
  final List<Color> swatches;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) {
      final theme = controller.theme;
      return Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 12,
        children: [
          SegmentedButton<ThemeMode>(
            showSelectedIcon: false,
            segments: [
              ButtonSegment(
                value: ThemeMode.system,
                label: Text(labels.system),
              ),
              ButtonSegment(value: ThemeMode.light, label: Text(labels.light)),
              ButtonSegment(value: ThemeMode.dark, label: Text(labels.dark)),
            ],
            selected: {controller.mode},
            onSelectionChanged: (modes) => controller.setMode(modes.single),
          ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final choice in controller.themes)
                Semantics(
                  selected: choice.id == controller.base.id,
                  child: ActionButton(
                    label: labels.themes[choice.id] ?? choice.label,
                    variant: choice.id == controller.base.id
                        ? Variant.filled
                        : Variant.outlined,
                    onPressed: () => controller.select(choice.id),
                  ),
                ),
            ],
          ),
          _swatches(
            labels.primary,
            theme.primary,
            (color) => controller.customize(primary: color),
          ),
          _swatches(
            labels.secondary,
            theme.secondary,
            (color) => controller.customize(secondary: color),
          ),
          _slider(
            labels.radius,
            theme.radius,
            24,
            (value) => controller.customize(radius: value),
          ),
          _slider(
            labels.borderWidth,
            theme.borderWidth,
            4,
            (value) => controller.customize(borderWidth: value),
          ),
          ActionButton(
            label: labels.reset,
            icon: Icons.restart_alt,
            variant: Variant.plain,
            onPressed: controller.isCustomized
                ? () => controller.select(controller.base.id)
                : null,
          ),
        ],
      );
    },
  );

  Widget _swatches(
    String label,
    Color selected,
    ValueChanged<Color> onSelected,
  ) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(label),
      Wrap(
        children: [
          for (final (index, color) in swatches.indexed)
            IconButton(
              tooltip: '$label ${index + 1}',
              isSelected: color == selected,
              onPressed: () => onSelected(color),
              icon: Icon(Icons.circle, color: color),
              selectedIcon: Icon(Icons.check_circle, color: color),
            ),
        ],
      ),
    ],
  );

  Widget _slider(
    String label,
    double value,
    double max,
    ValueChanged<double> onChanged,
  ) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text('$label: ${value.round()}'),
      Semantics(
        label: label,
        child: Slider(
          max: max,
          divisions: max.round(),
          value: value.clamp(0, max),
          semanticFormatterCallback: (value) => '${value.round()}',
          onChanged: onChanged,
        ),
      ),
    ],
  );
}
