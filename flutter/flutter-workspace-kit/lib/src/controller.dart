import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// What a user chose: a theme, light or dark, and their own changes to the theme.
@immutable
class ThemeSettings {
  const ThemeSettings({
    this.themeId,
    this.mode = ThemeMode.system,
    this.primary,
    this.secondary,
    this.radius,
    this.borderWidth,
  });

  /// Reads what [toJson] wrote. A value that cannot be read is ignored.
  factory ThemeSettings.fromJson(Map<String, Object?> json) {
    Color? color(String key) => switch (json[key]) {
      final int value => Color(value),
      _ => null,
    };
    double? size(String key) => switch (json[key]) {
      final num value when value >= 0 && value.isFinite => value.toDouble(),
      _ => null,
    };
    return ThemeSettings(
      themeId: switch (json['theme']) {
        final String id => id,
        _ => null,
      },
      mode: ThemeMode.values.asNameMap()[json['mode']] ?? ThemeMode.system,
      primary: color('primary'),
      secondary: color('secondary'),
      radius: size('radius'),
      borderWidth: size('borderWidth'),
    );
  }

  /// Null for the first theme.
  final String? themeId;

  final ThemeMode mode;

  /// Null keeps the value of the theme.
  final Color? primary, secondary;

  /// Null keeps the value of the theme.
  final double? radius, borderWidth;

  Map<String, Object?> toJson() => {
    'theme': ?themeId,
    'mode': mode.name,
    'primary': ?primary?.toARGB32(),
    'secondary': ?secondary?.toARGB32(),
    'radius': ?radius,
    'borderWidth': ?borderWidth,
  };
}

/// Holds the [ThemeSettings] of the user. Listen to it around the `MaterialApp`.
class ThemeController extends ChangeNotifier {
  ThemeController({
    required this.themes,
    this._settings = const ThemeSettings(),
    this.onChanged,
  }) : assert(themes.isNotEmpty);

  /// The themes offered. The first one is the default.
  final List<WorkspaceTheme> themes;

  /// Called after each change, to save the settings.
  final void Function(ThemeSettings settings)? onChanged;

  ThemeSettings _settings;
  ThemeSettings get settings => _settings;

  ThemeMode get mode => _settings.mode;

  /// The chosen theme, without the changes of the user.
  WorkspaceTheme get base => themes.firstWhere(
    (theme) => theme.id == _settings.themeId,
    orElse: () => themes.first, // it may have been removed since it was saved
  );

  /// Whether the user changed something in the theme.
  bool get isCustomized =>
      _settings.primary != null ||
      _settings.secondary != null ||
      _settings.radius != null ||
      _settings.borderWidth != null;

  /// The theme to show.
  WorkspaceTheme get theme => base.copyWith(
    primary: _settings.primary,
    secondary: _settings.secondary,
    radius: _settings.radius,
    borderWidth: _settings.borderWidth,
  );

  /// Chooses a theme and forgets the changes made to the previous one.
  void select(String themeId) =>
      _update(ThemeSettings(themeId: themeId, mode: mode));

  /// Replaces everything, for example with what the user chose on another device.
  void apply(ThemeSettings settings) => _update(settings);

  void setMode(ThemeMode mode) => _update(_copy(mode: mode));

  /// Changes the values that are given, over those of the theme.
  void customize({
    Color? primary,
    Color? secondary,
    double? radius,
    double? borderWidth,
  }) => _update(
    _copy(
      primary: primary,
      secondary: secondary,
      radius: radius,
      borderWidth: borderWidth,
    ),
  );

  ThemeSettings _copy({
    ThemeMode? mode,
    Color? primary,
    Color? secondary,
    double? radius,
    double? borderWidth,
  }) => ThemeSettings(
    themeId: _settings.themeId,
    mode: mode ?? _settings.mode,
    primary: primary ?? _settings.primary,
    secondary: secondary ?? _settings.secondary,
    radius: radius ?? _settings.radius,
    borderWidth: borderWidth ?? _settings.borderWidth,
  );

  void _update(ThemeSettings settings) {
    _settings = settings;
    notifyListeners();
    onChanged?.call(settings);
  }
}
