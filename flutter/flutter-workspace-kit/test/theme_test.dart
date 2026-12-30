import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

class Accent extends ThemeExtension<Accent> {
  const Accent(this.color);

  final Color color;

  @override
  Accent copyWith() => this;

  @override
  Accent lerp(Accent? other, double t) => t < 0.5 ? this : other ?? this;
}

void main() {
  test('the themes of the package are readable', () {
    for (final theme in WorkspaceThemes.all) {
      for (final brightness in Brightness.values) {
        final palette = theme.tokens(brightness).palette;
        expect(palette.contrastProblems(), isEmpty, reason: theme.id);
        expect(theme.data(brightness).brightness, brightness);
      }
    }
  });

  test('an application can add its own values to a theme', () {
    final theme = WorkspaceThemes.atlas.copyWith(
      extensions: [(tokens) => Accent(tokens.palette.secondary)],
    );
    final data = theme.data(Brightness.dark);
    expect(
      data.extension<Accent>()!.color,
      data.extension<ThemeTokens>()!.palette.secondary,
    );
  });

  test('tokens change gradually from a theme to another', () {
    final light = WorkspaceThemes.atlas.tokens(Brightness.light);
    final dark = WorkspaceThemes.aurora.tokens(Brightness.dark);
    expect(light.lerp(dark, 0).palette, light.palette);
    expect(light.lerp(dark, 1).palette, dark.palette);
    expect(light.lerp(dark, 0.5).radius, 13);
  });

  group('ThemeController', () {
    test('keeps the changes of the user over the theme', () {
      final saved = <ThemeSettings>[];
      final controller = ThemeController(
        themes: WorkspaceThemes.all,
        onChanged: saved.add,
      );
      expect(controller.theme.id, 'atlas');
      expect(controller.mode, ThemeMode.system);

      controller
        ..select('aurora')
        ..setMode(ThemeMode.dark)
        ..customize(primary: Colors.pink, radius: 2)
        ..customize(borderWidth: 3);
      expect(controller.theme.primary.toARGB32(), Colors.pink.toARGB32());
      expect(controller.theme.secondary, WorkspaceThemes.aurora.secondary);
      expect(controller.theme.radius, 2);
      expect(controller.theme.borderWidth, 3);
      expect(saved, hasLength(4));

      final restored = ThemeController(
        themes: WorkspaceThemes.all,
        settings: ThemeSettings.fromJson(saved.last.toJson()),
      );
      expect(restored.settings.toJson(), controller.settings.toJson());

      controller.select('sepia');
      expect(controller.theme.radius, WorkspaceThemes.sepia.radius);
      expect(controller.mode, ThemeMode.dark);
    });

    test('takes the settings of another device, and saves them', () {
      final saved = <ThemeSettings>[];
      final controller = ThemeController(
        themes: WorkspaceThemes.all,
        settings: const ThemeSettings(radius: 2),
        onChanged: saved.add,
      )..apply(const ThemeSettings(themeId: 'sepia', mode: ThemeMode.dark));
      expect(controller.theme.radius, WorkspaceThemes.sepia.radius);
      expect(controller.mode, ThemeMode.dark);
      expect(saved, [controller.settings]);
    });

    test('ignores saved values that cannot be read', () {
      final controller = ThemeController(
        themes: WorkspaceThemes.all,
        settings: ThemeSettings.fromJson(const {
          'theme': 'removed',
          'mode': 3,
          'radius': -4,
          'primary': 'red',
        }),
      );
      expect(controller.theme.id, 'atlas');
      expect(controller.mode, ThemeMode.system);
      expect(controller.theme.radius, WorkspaceThemes.atlas.radius);
      expect(controller.theme.primary, WorkspaceThemes.atlas.primary);
    });
  });
}
