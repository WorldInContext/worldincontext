import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

/// The colours of the map.
///
/// By default, they are computed from the theme. To choose them, add an extension to the
/// theme:
///
/// ```dart
/// extensions: [
///   (tokens) => MapStyle.from(tokens).copyWith(water: const Color(0xFF0B2233)),
/// ]
/// ```
@immutable
class MapStyle extends ThemeExtension<MapStyle> {
  const MapStyle({
    required this.water,
    required this.grid,
    required this.land,
    required this.landBorder,
    required this.open,
    required this.openBorder,
    required this.selected,
    required this.selectedBorder,
    required this.borderWidth,
  });

  /// Computes the colours from a theme.
  factory MapStyle.from(ThemeTokens tokens) {
    final colors = tokens.palette;
    final water = mix(colors.background, colors.info, 0.12);
    final land = mix(colors.surface, colors.text, 0.1);
    final open = mix(colors.surface, colors.primary, 0.55);
    Color line(Color color, Color fill) =>
        readableOn([water, fill], color, minimum: 3);
    return MapStyle(
      water: water,
      grid: mix(water, colors.text, 0.1),
      land: land,
      landBorder: line(colors.mutedText, land),
      open: open,
      openBorder: line(colors.primary, water),
      selected: colors.secondary,
      selectedBorder: line(colors.text, water),
      borderWidth: tokens.borderWidth.clamp(1, 3),
    );
  }

  static MapStyle of(BuildContext context) =>
      Theme.of(context).extension<MapStyle>() ??
      MapStyle.from(ThemeTokens.of(context));

  /// Behind the territories, and its lines of latitude and longitude.
  final Color water, grid;

  /// Territories that cannot be opened.
  final Color land, landBorder;

  /// Territories that can be opened.
  final Color open, openBorder;

  /// The territory that is open.
  final Color selected, selectedBorder;

  final double borderWidth;

  /// The fill and the outline of a territory. A [color] of its own is never hidden.
  (Color, Color) colorsOf({
    required bool enabled,
    required bool selected,
    Color? color,
  }) => color != null
      ? (color, selected ? selectedBorder : landBorder)
      : selected
      ? (this.selected, selectedBorder)
      : enabled
      ? (open, openBorder)
      : (land, landBorder);

  @override
  MapStyle copyWith({
    Color? water,
    Color? grid,
    Color? land,
    Color? landBorder,
    Color? open,
    Color? openBorder,
    Color? selected,
    Color? selectedBorder,
    double? borderWidth,
  }) => MapStyle(
    water: water ?? this.water,
    grid: grid ?? this.grid,
    land: land ?? this.land,
    landBorder: landBorder ?? this.landBorder,
    open: open ?? this.open,
    openBorder: openBorder ?? this.openBorder,
    selected: selected ?? this.selected,
    selectedBorder: selectedBorder ?? this.selectedBorder,
    borderWidth: borderWidth ?? this.borderWidth,
  );

  @override
  MapStyle lerp(MapStyle? other, double t) => other == null
      ? this
      : MapStyle(
          water: Color.lerp(water, other.water, t)!,
          grid: Color.lerp(grid, other.grid, t)!,
          land: Color.lerp(land, other.land, t)!,
          landBorder: Color.lerp(landBorder, other.landBorder, t)!,
          open: Color.lerp(open, other.open, t)!,
          openBorder: Color.lerp(openBorder, other.openBorder, t)!,
          selected: Color.lerp(selected, other.selected, t)!,
          selectedBorder: Color.lerp(selectedBorder, other.selectedBorder, t)!,
          borderWidth: borderWidth + (other.borderWidth - borderWidth) * t,
        );
}
