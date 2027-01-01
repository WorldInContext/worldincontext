import 'dart:math';

import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';

import 'area.dart';
import 'feature.dart';
import 'line.dart';
import 'map_style.dart';
import 'mark.dart';

/// The texts of a [GeoMap], in the language of the application.
@immutable
class GeoMapLabels {
  const GeoMapLabels({
    this.map = 'Map',
    this.zoomIn = 'Zoom in',
    this.zoomOut = 'Zoom out',
    this.showAll = 'Show everything',
  });

  final String map, zoomIn, zoomOut, showAll;
}

/// A map where only the features that are enabled can be chosen.
///
/// A map cannot be read by a screen reader: also give the features in a list.
class GeoMap extends StatefulWidget {
  const GeoMap({
    super.key,
    required this.features,
    required this.onSelected,
    this.selectedId,
    this.place,
    this.areas = const [],
    this.lines = const [],
    this.marks = const [],
    this.onMarkSelected,
    this.selectedMarkId,
    this.labels = const GeoMapLabels(),
  });

  final List<MapFeature> features;
  final ValueChanged<String> onSelected;
  final String? selectedId;

  /// What the features are about. When it changes, the view moves to show the new ones.
  final Object? place;

  /// Drawn above the features, in this order.
  final List<MapArea> areas;

  /// Drawn above the areas, in this order.
  final List<MapLine> lines;

  /// Drawn above all the rest. Those too close to each other are drawn as one, that zooms in.
  final List<MapMark> marks;

  final ValueChanged<String>? onMarkSelected;
  final String? selectedMarkId;
  final GeoMapLabels labels;

  @override
  State<GeoMap> createState() => _GeoMapState();
}

class _GeoMapState extends State<GeoMap> {
  static const _world = [LatLng(-58, -170), LatLng(75, 170)];
  static final _grid = [
    for (var longitude = -180.0; longitude <= 180; longitude += 15)
      [LatLng(-85, longitude), LatLng(85, longitude)],
    for (var latitude = -75.0; latitude <= 75; latitude += 15)
      [LatLng(latitude, -180), LatLng(latitude, 180)],
  ];

  final _controller = MapController();
  final _polygonHit = LayerHitNotifier<MapFeature>(null);
  final _pointHit = LayerHitNotifier<MapFeature>(null);

  /// Whether the pointer is on something to open. The layers notify at each hit test, and
  /// a rebuild causes another one: only a change of this value may rebuild.
  final _clickable = ValueNotifier(false);

  /// The view is only moved by itself once for a place, when there is something to show.
  bool _placed = false;

  @override
  void initState() {
    super.initState();
    _placed = widget.features.isNotEmpty;
    for (final hit in [_polygonHit, _pointHit]) {
      hit.addListener(() => _clickable.value = _target != null);
    }
  }

  @override
  void didUpdateWidget(GeoMap oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.place != oldWidget.place) _placed = false;
    if (!_placed && widget.features.isNotEmpty) {
      _placed = true;
      _showAll();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    _polygonHit.dispose();
    _pointHit.dispose();
    _clickable.dispose();
    super.dispose();
  }

  CameraFit get _everything {
    final positions = [
      for (final feature in widget.features) ...feature.shape.positions,
    ];
    return CameraFit.coordinates(
      coordinates: positions.isEmpty ? _world : positions,
      padding: const EdgeInsets.fromLTRB(48, 48, 48, 72),
      maxZoom: 10,
    );
  }

  void _showAll() => _controller.fitCamera(_everything);

  void _zoom(double change) {
    final camera = _controller.camera;
    _controller.move(camera.center, camera.clampZoom(camera.zoom + change));
  }

  /// The first feature under the pointer that can be opened: points are above areas.
  MapFeature? get _target => [
    ...?_pointHit.value?.hitValues,
    ...?_polygonHit.value?.hitValues,
  ].where((feature) => feature.enabled).firstOrNull;

  @override
  Widget build(BuildContext context) {
    final style = MapStyle.of(context);
    final spacing = ThemeTokens.of(context).spacing;
    // The features that stand out are drawn last, so their outline is whole.
    int rank(MapFeature feature) => feature.id == widget.selectedId
        ? 2
        : feature.enabled
        ? 1
        : 0;
    final features = [
      for (var level = 0; level < 3; level++)
        ...widget.features.where((feature) => rank(feature) == level),
    ];
    return Stack(
      children: [
        Positioned.fill(
          child: Semantics(
            label: widget.labels.map,
            child: ListenableBuilder(
              listenable: _clickable,
              builder: (context, map) => MouseRegion(
                cursor: _clickable.value
                    ? SystemMouseCursors.click
                    : MouseCursor.defer,
                child: map,
              ),
              child: LayoutBuilder(
                builder: (context, box) => FlutterMap(
                  mapController: _controller,
                  options: MapOptions(
                    initialCameraFit: _everything,
                    // A world that is smaller than the map would be refused by the constraint below.
                    minZoom: max(1, log((box.maxHeight + 1) / 256) / ln2),
                    maxZoom: 12,
                    backgroundColor: style.water,
                    backgroundGridOptions: null, // the grid below has a scale
                    cameraConstraint: const CameraConstraint.containLatitude(),
                    interactionOptions: const InteractionOptions(
                      flags: InteractiveFlag.all & ~InteractiveFlag.rotate,
                    ),
                    onTap: (_, _) {
                      if (_target case final target?) {
                        widget.onSelected(target.id);
                      }
                    },
                  ),
                  children: [
                    PolylineLayer(
                      polylines: [
                        for (final line in _grid)
                          Polyline(points: line, color: style.grid),
                      ],
                    ),
                    PolygonLayer<MapFeature>(
                      hitNotifier: _polygonHit,
                      simplificationTolerance: 0.3,
                      drawLabelsLast: true,
                      polygons: [
                        for (final feature in features)
                          for (final (index, rings)
                              in feature.shape.polygons.indexed)
                            _polygon(
                              style,
                              feature,
                              rings,
                              labelled: index == 0,
                            ),
                      ],
                    ),
                    CircleLayer<MapFeature>(
                      hitNotifier: _pointHit,
                      circles: [
                        for (final feature in features)
                          for (final point in feature.shape.points)
                            _circle(style, feature, point),
                      ],
                    ),
                    if (widget.areas.isNotEmpty)
                      IgnorePointer(
                        child: PolygonLayer<MapArea>(
                          // A small round area would become a square.
                          simplificationTolerance: 0,
                          polygons: [
                            for (final area in widget.areas)
                              for (final rings in area.shape.polygons)
                                Polygon(
                                  points: rings.outline,
                                  holePointsList: rings.holes,
                                  color: area.color,
                                  borderColor: area.color.withValues(alpha: 1),
                                  borderStrokeWidth: style.borderWidth,
                                ),
                          ],
                        ),
                      ),
                    if (widget.lines.isNotEmpty)
                      IgnorePointer(
                        child: PolylineLayer(
                          polylines: [
                            for (final line in widget.lines)
                              for (final points in line.shape.lines)
                                Polyline(
                                  points: points,
                                  color: line.color,
                                  strokeWidth: line.width,
                                  pattern: line.uncertain
                                      ? StrokePattern.dashed(
                                          segments: const [8, 6],
                                        )
                                      : const StrokePattern.solid(),
                                ),
                          ],
                        ),
                      ),
                    if (widget.marks.isNotEmpty)
                      MarkLayer(
                        marks: widget.marks,
                        selectedId: widget.selectedMarkId,
                        onSelected: widget.onMarkSelected ?? (_) {},
                      ),
                  ],
                ),
              ),
            ),
          ),
        ),
        Positioned(
          right: spacing * 2,
          top: spacing * 2,
          child: Column(
            spacing: spacing,
            children: [
              for (final (label, icon, action) in [
                (widget.labels.zoomIn, Icons.add, () => _zoom(1)),
                (widget.labels.zoomOut, Icons.remove, () => _zoom(-1)),
                (widget.labels.showAll, Icons.fit_screen, _showAll),
              ])
                ActionButton(
                  label: label,
                  icon: icon,
                  iconOnly: true,
                  variant: Variant.glass,
                  tone: Tone.neutral,
                  onPressed: action,
                ),
            ],
          ),
        ),
      ],
    );
  }

  Polygon<MapFeature> _polygon(
    MapStyle style,
    MapFeature feature,
    PolygonRings rings, {
    required bool labelled,
  }) {
    final selected = feature.id == widget.selectedId;
    final (fill, line) = style.colorsOf(
      enabled: feature.enabled,
      selected: selected,
      color: feature.color,
    );
    return Polygon(
      points: rings.outline,
      holePointsList: rings.holes,
      hitValue: feature,
      color: fill,
      borderColor: line,
      borderStrokeWidth: style.borderWidth * (selected ? 2.5 : 1.5),
      pattern: feature.uncertain
          ? StrokePattern.dashed(segments: const [8, 6])
          : const StrokePattern.solid(),
      label: labelled ? feature.label : null,
      labelStyle: TextStyle(
        color: readableOn([fill], blackOrWhiteOn([fill])),
        fontSize: 13,
        fontWeight: feature.enabled ? FontWeight.w700 : FontWeight.w400,
      ),
    );
  }

  CircleMarker<MapFeature> _circle(
    MapStyle style,
    MapFeature feature,
    LatLng point,
  ) {
    final (fill, line) = style.colorsOf(
      enabled: feature.enabled,
      selected: feature.id == widget.selectedId,
      color: feature.color,
    );
    return CircleMarker(
      point: point,
      radius: 8,
      hitValue: feature,
      color: fill,
      borderColor: line,
      borderStrokeWidth: style.borderWidth * 1.5,
    );
  }
}
