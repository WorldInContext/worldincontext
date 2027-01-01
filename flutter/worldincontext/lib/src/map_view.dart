import 'package:flutter_geo_workspace/flutter_geo_workspace.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'format.dart';
import 'layers.dart';
import 'legend.dart';
import 'loaded.dart';
import 'parts.dart';
import 'world_controller.dart';
import 'languages.dart';

/// What is typed in a window, which nothing else keeps.
class _Typed extends LoadingController {}

/// The map: the territories in one colour, and above them every subject that was added.
class MapView extends StatelessWidget {
  const MapView({super.key, required this.world, required this.cursor});

  final WorldController world;

  /// Chooses the day, under the map.
  final Widget cursor;

  void _openMark(String id) {
    final cut = id.indexOf('/');
    final code = id.substring(0, cut);
    world
      ..reveal(code)
      ..layerFor(code)!.open(id.substring(cut + 1));
  }

  /// Lists what is at a single point, such as the works of a museum.
  void _openPlace(BuildContext context, List<MapMark> marks) {
    final typed = _Typed();
    showModal<void>(
      context,
      title: counted(marks.length, texts.samePlaceCount),
      builder: (context) => SearchList(
        controller: typed,
        items: marks,
        textOf: (mark) => mark.label,
        row: (mark) => ListRow(
          label: mark.label,
          leading: mark.icon == null ? null : Icon(mark.icon),
          onTap: () {
            Navigator.pop(context);
            _openMark(mark.id);
          },
        ),
        label: texts.samePlaceFind,
        empty: texts.samePlaceNotFound,
        cut: (count) =>
            texts.samePlaceCut(SearchList.most, formatNumber('$count')),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final territories = world.map.value?.territories ?? const <Territory>[];
    final WorldController(:elections, :layers, :focus) = world;
    final leads = elections.shown
        ? elections.leads.value ?? const {}
        : const <String, Never>{};
    final color = _colours(context);
    final lines = _lines(context);
    final focused = focus != null && focus.byTerritory ? focus : null;
    return Column(
      children: [
        Expanded(
          child: Stack(
            children: [
              GeoMap(
                labels: GeoMapLabels(
                  map: texts.mapLabel,
                  zoomIn: texts.zoomIn,
                  zoomOut: texts.zoomOut,
                  showAll: texts.showWhole,
                ),
                place: world.map.value?.within,
                // Lines are hard to see on the colour of what is chosen.
                selectedId: lines.isNotEmpty
                    ? null
                    : focused != null
                    ? focused.territory?.id
                    : world.openId,
                areas: _zones(context),
                lines: lines,
                marks: switch (layers) {
                  [final only] => only.marks,
                  _ => [for (final layer in layers) ...layer.marks],
                },
                selectedMarkId: switch (focus?.openId) {
                  final id? => '${focus!.topic.code}/$id',
                  null => null,
                },
                onMarkSelected: _openMark,
                onPlaceSelected: (marks) => _openPlace(context, marks),
                onSelected: (id) => world.touch(
                  territories.firstWhere((territory) => territory.id == id),
                ),
                features: [
                  for (final territory in territories)
                    MapFeature(
                      id: territory.id,
                      label: formatNames(territory.names),
                      shape: territory.shape,
                      enabled:
                          focused != null ||
                          territory.canOpen ||
                          leads.containsKey(territory.id),
                      color: color(territory),
                      uncertain: !territory.certain,
                    ),
                ],
              ),
              Positioned(
                left: 16,
                top: 16,
                right: 72, // the buttons of the map
                child: _Shown(world: world),
              ),
              if (world.map.value case final map?)
                Positioned(
                  left: 16,
                  right: 16,
                  bottom: 16,
                  child: Legend(world: world, map: map),
                ),
              if (world.loading ||
                  elections.shown &&
                      (elections.all.loading || elections.leads.loading) ||
                  layers.any((layer) => layer.loading))
                Positioned(
                  left: 0,
                  right: 0,
                  top: 0,
                  child: LinearProgressIndicator(
                    semanticsLabel: texts.mapLoading,
                  ),
                ),
            ],
          ),
        ),
        cursor,
      ],
    );
  }

  /// The colour of each territory: who came first in an election, the partners of the open one, or
  /// the figure of the indicator. Null for the colour of the theme.
  Color? Function(Territory territory) _colours(BuildContext context) {
    final land = MapStyle.of(context).land;
    if (world.elections case final elections when elections.shown) {
      final colours = elections.colours;
      final leads = elections.leads.value ?? const {};
      return (territory) => switch (leads[territory.id]?.leading) {
        [final only] => colours[only.code] ?? otherChoice,
        [_, ...] => otherChoice,
        _ => land,
      };
    }
    // Its partners take the place of the figures of the indicator.
    if (world.links.drawn case final linked?) {
      final partners = partnersOf(context, linked);
      return (territory) => partners[territory.id] ?? land;
    }
    // Those of the map that is shown, until the one of another indicator arrives.
    final indicator = world.showsIndicator
        ? world.indicatorOf(world.map.value?.indicator)
        : null;
    if (indicator == null) return (_) => null;
    final scale = scaleOf(context, indicator);
    return (territory) => switch (territory.figure?.value) {
      null => land,
      final value => scale.colorOf(num.parse(value)),
    };
  }

  List<MapLine> _lines(BuildContext context) => [
    for (final layer in world.layers)
      if (layer is InfrastructuresLayer && layer.controller.lines.isNotEmpty)
        if (lineStyles(context, layer.controller.kind!) case final styles)
          // The first ones are drawn last, above the others.
          for (final code in styles.keys.toList().reversed)
            for (final line in layer.controller.lines)
              if (line.category == code)
                MapLine(
                  shape: line.shape,
                  color: styles[code]!.$1,
                  width: styles[code]!.$2,
                  uncertain: !line.certain,
                ),
  ];

  List<MapArea> _zones(BuildContext context) {
    final (around, today) = zoneColors(context);
    // Several categories of events have the same ones.
    final zones = {
      for (final layer in world.layers)
        if (layer is EventsLayer) ...layer.zones,
    };
    return [
      for (final zone in zones) MapArea(shape: zone.shape, color: around),
      for (final zone in zones)
        if (zone.ongoingShape case final shape?)
          MapArea(shape: shape, color: today),
    ];
  }
}

/// What is on the map, subject by subject: each one opens its list, or leaves the map.
class _Shown extends StatelessWidget {
  const _Shown({required this.world});

  final WorldController world;

  @override
  Widget build(BuildContext context) {
    final active = world.active;
    return ButtonStrip(
      children: [
        for (final topic in active)
          Surface(
            variant: Variant.glass,
            padding: EdgeInsets.zero,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                ActionButton(
                  label: topic.name,
                  icon: topic.icon,
                  size: ControlSize.small,
                  variant: Variant.plain,
                  tone: Tone.neutral,
                  onPressed: () => world.reveal(topic.code),
                ),
                IconAction(
                  Icons.close,
                  texts.removeTopic(topic.name),
                  size: ControlSize.small,
                  onPressed: () => world.remove(topic.code),
                ),
              ],
            ),
          ),
        if (active.length > 1)
          ActionButton(
            label: texts.clearAll,
            size: ControlSize.small,
            variant: Variant.glass,
            tone: Tone.neutral,
            onPressed: world.removeAll,
          ),
      ],
    );
  }
}
