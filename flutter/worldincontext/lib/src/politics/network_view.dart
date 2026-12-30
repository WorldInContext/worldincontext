import 'dart:math';

import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import '../format.dart';
import 'network_controller.dart';
import 'network_layout.dart';
import '../parts.dart';
import 'politics_api.dart';
import 'politics_view.dart';

/// The width under which the drawing leaves its place to a list.
const _wide = 840.0;

/// Who declares the same organizations: a drawing, and what is known of the thing that is open.
class NetworkView extends StatelessWidget {
  const NetworkView({
    super.key,
    required this.network,
    required this.api,
    required this.cursor,
  });

  final NetworkController network;
  final PoliticsApi api;

  /// Chooses the day.
  final Widget cursor;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final wide = constraints.maxWidth >= _wide;
      final part = network.part;
      final panel = _NetworkPanel(network: network, api: api, drawn: wide);
      final main = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (part != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
              child: _Choices(network: network),
            ),
          Expanded(
            child: !wide
                ? Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 12),
                    child: panel,
                  )
                : part == null || part.organizations.isEmpty
                ? const SizedBox.shrink()
                : switch (network.open) {
                    null => _Constellation(part: part, onOpen: network.lookAt),
                    final open => _Star(
                      key: ValueKey(open),
                      centre: open,
                      around: _around(part, open),
                      onOpen: network.lookAt,
                    ),
                  },
          ),
          if (wide && part != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
              child: _Groups(part: part, network: network),
            ),
          cursor,
        ],
      );
      if (!wide) return main;
      return SplitLayout(
        breakpoint: _wide,
        main: main,
        side: Padding(padding: const EdgeInsets.all(12), child: panel),
      );
    },
  );
}

/// What is linked to [node] in [part].
List<NetworkNode> _around(NetworkPart part, NetworkNode node) => switch (node) {
  final NetworkOrganization organization => [
    // Those of the same group are together.
    for (final members in part.groups.values)
      for (final person in members)
        if (organization.people.contains(person)) person,
    for (final person in organization.people)
      if (person.group == null) person,
  ],
  final NetworkPerson person => [?person.group, ...?part.shared[person]],
  final NetworkGroup group => part.groups[group] ?? const [],
};

/// A few words for the buttons. [interestKinds] has the whole names.
const _kinds = {
  'shareholding': 'Participations',
  'employment': 'Activités',
  'consulting': 'Conseil',
  'leadership': 'Direction',
  'volunteering': 'Bénévolat',
};

class _Choices extends StatelessWidget {
  const _Choices({required this.network});

  final NetworkController network;

  @override
  Widget build(BuildContext context) => ButtonStrip(
    children: [
      for (final MapEntry(key: code, value: name) in network.chambers.entries)
        ShownButton(
          label: name,
          shown: code == network.chamber,
          onPressed: () => network.chooseChamber(code),
        ),
      const SizedBox(width: 8),
      for (final MapEntry(key: kind, value: label) in _kinds.entries)
        if (network.kinds.contains(kind))
          ShownButton(
            label: label,
            shown: kind == network.kind,
            onPressed: () => network.chooseKind(kind),
          ),
      if (network.kinds.length > 1)
        ShownButton(
          label: 'Tous les intérêts',
          shown: network.kind == null,
          onPressed: () => network.chooseKind(null),
        ),
    ],
  );
}

/// The colours of the people. Each group opens on its members.
class _Groups extends StatelessWidget {
  const _Groups({required this.part, required this.network});

  final NetworkPart part;
  final NetworkController network;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 8,
    runSpacing: 6,
    children: [
      for (final group in part.groups.keys)
        _Box(
          node: group,
          detail: _countOf(part, group),
          onTap: () => network.lookAt(group),
        ),
    ],
  );
}

String _countOf(NetworkPart part, NetworkNode node) => switch (node) {
  NetworkOrganization(:final people) => _people(people.length),
  final NetworkGroup group => _people(part.groups[group]?.length ?? 0),
  final NetworkPerson person => formatCount(
    part.shared[person]?.length ?? 0,
    'lien',
    'liens',
  ),
};

String _people(int count) => formatCount(count, 'personne', 'personnes');

/// Whole, so that a name is measured as it is drawn.
TextStyle _nameStyle(BuildContext context) =>
    Theme.of(context).textTheme.bodyMedium!
        .copyWith(fontSize: 13, fontWeight: FontWeight.w600);

/// Something of the network, to open. What it is shows in its shape: a dark rectangle for an
/// organization, a rounded one for a person, with the colour of their group.
class _Box extends StatelessWidget {
  const _Box({
    required this.node,
    required this.onTap,
    this.detail,
    this.onHover,
  });

  static const height = 32.0, _widest = 230.0, _dot = 10.0;

  final NetworkNode node;

  /// Null when it is what is open.
  final VoidCallback? onTap;

  /// Read by screen readers. The drawing shows it otherwise.
  final String? detail;
  final ValueChanged<bool>? onHover;

  static Size sizeOf(BuildContext context, NetworkNode node) {
    final painter = TextPainter(
      text: TextSpan(text: _label(node), style: _nameStyle(context)),
      textDirection: TextDirection.ltr,
      textScaler: MediaQuery.textScalerOf(context),
      maxLines: 1,
    )..layout();
    final width = painter.width + 26 + (_colour(node) == null ? 0 : _dot + 6);
    final line = painter.height + 10;
    painter.dispose();
    return Size(min(width.ceilToDouble(), _widest), max(height, line));
  }

  static String _label(NetworkNode node) => switch (node) {
    NetworkOrganization(:final name, :final people) =>
      '$name  ${people.length}',
    _ => node.name,
  };

  static Color? _colour(NetworkNode node) => switch (node) {
    NetworkOrganization() => null,
    NetworkPerson(:final group) => group?.color,
    NetworkGroup(:final color) => color,
  };

  @override
  Widget build(BuildContext context) {
    final tokens = ThemeTokens.of(context);
    final palette = tokens.palette;
    final dark = node is NetworkOrganization;
    final shape = RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(
        node is NetworkPerson ? height : min(tokens.radius, 8),
      ),
      side: dark
          ? BorderSide.none
          : BorderSide(color: palette.outline, width: onTap == null ? 2 : 1),
    );
    return Semantics(
      button: onTap != null,
      label: [node.name, ?detail].join(', '),
      excludeSemantics: true,
      onTap: onTap,
      child: Material(
        color: dark ? palette.text : palette.surface,
        shape: shape,
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          onHover: onHover,
          onFocusChange: onHover,
          child: SizedBox.fromSize(
            size: sizeOf(context, node),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: Row(
                spacing: 6,
                children: [
                  if (_colour(node) case final colour?)
                    Container(
                      width: _dot,
                      height: _dot,
                      decoration: BoxDecoration(
                        color: colour,
                        shape: BoxShape.circle,
                        border: Border.all(color: palette.outline, width: 0.5),
                      ),
                    ),
                  Expanded(
                    child: Text(
                      _label(node),
                      maxLines: 1,
                      softWrap: false,
                      overflow: TextOverflow.ellipsis,
                      style: _nameStyle(
                        context,
                      ).copyWith(color: dark ? palette.surface : palette.text),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// The organizations that are the most declared, and the people who link them.
class _Constellation extends StatefulWidget {
  const _Constellation({required this.part, required this.onOpen});

  final NetworkPart part;
  final ValueChanged<NetworkNode> onOpen;

  @override
  State<_Constellation> createState() => _ConstellationState();
}

class _ConstellationState extends State<_Constellation> {
  /// What the drawing was computed from.
  (NetworkPart, Size, TextScaler)? _drawn;
  late _Drawing _drawing;

  NetworkNode? _pointed;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final size = constraints.biggest;
      final from = (widget.part, size, MediaQuery.textScalerOf(context));
      if (from != _drawn) {
        _drawn = from;
        _pointed = null;
        _drawing = _Drawing(widget.part, size, context);
      }
      final _Drawing(:nodes, :places, :links) = _drawing;
      final near = {
        if (_pointed case final pointed?) ...{
          pointed,
          for (final (a, b) in links)
            if (nodes[a] == pointed)
              nodes[b]
            else if (nodes[b] == pointed)
              nodes[a],
        },
      };
      final palette = ThemeTokens.of(context).palette;
      return Stack(
        children: [
          Positioned.fill(
            child: CustomPaint(
              painter: _Lines(
                [
                  for (final (a, b) in links)
                    (
                      from: places[a],
                      to: places[b],
                      strong: nodes[a] == _pointed || nodes[b] == _pointed,
                    ),
                ],
                line: palette.border,
                strong: palette.primary,
              ),
            ),
          ),
          for (final (index, node) in nodes.indexed)
            Positioned(
              left: places[index].dx - _drawing.boxes[index].width / 2,
              top: places[index].dy - _drawing.boxes[index].height / 2,
              child: Opacity(
                opacity: near.isEmpty || near.contains(node) ? 1 : 0.35,
                child: _Box(
                  node: node,
                  detail: _countOf(widget.part, node),
                  onTap: () => widget.onOpen(node),
                  onHover: (on) => setState(
                    () => _pointed = on
                        ? node
                        : _pointed == node
                        ? null
                        : _pointed,
                  ),
                ),
              ),
            ),
        ],
      );
    },
  );
}

/// Chooses what fits in a place, and where.
class _Drawing {
  _Drawing(NetworkPart part, Size area, BuildContext context) {
    final most = max(3, area.width * area.height ~/ 14000);
    final whole = part.organizations.length + part.shared.length <= most;
    final organizations = whole
        ? part.organizations
        : part.organizations.take((most * 0.4).ceil()).toList();
    final people = <NetworkPerson, int>{};
    for (final organization in organizations) {
      for (final person in organization.people) {
        people.update(person, (count) => count + 1, ifAbsent: () => 1);
      }
    }
    // Someone with only one of them links nothing: the number beside its name counts them.
    final linking =
        [
          for (final MapEntry(key: person, value: count) in people.entries)
            if (whole || count > 1) person,
        ]..sort((a, b) {
          final order = people[b]!.compareTo(people[a]!);
          return order == 0 ? a.name.compareTo(b.name) : order;
        });
    nodes = [
      ...organizations,
      ...linking.take(max(0, most - organizations.length)),
    ];
    final ranks = {for (final (index, node) in nodes.indexed) node: index};
    links = [
      for (final (index, organization) in organizations.indexed)
        for (final person in organization.people)
          if (ranks[person] case final other?) (index, other),
    ];
    boxes = [for (final node in nodes) _Box.sizeOf(context, node)];
    const margin = 12.0;
    places = [
      for (final place in placeBoxes(
        boxes,
        links,
        Size(max(1, area.width - 2 * margin), max(1, area.height - 2 * margin)),
      ))
        place + const Offset(margin, margin),
    ];
  }

  late final List<NetworkNode> nodes;
  late final List<(int, int)> links;
  late final List<Size> boxes;
  late final List<Offset> places;
}

/// One thing in the middle, and what is linked to it on both sides.
class _Star extends StatelessWidget {
  const _Star({
    super.key,
    required this.centre,
    required this.around,
    required this.onOpen,
  });

  final NetworkNode centre;
  final List<NetworkNode> around;
  final ValueChanged<NetworkNode> onOpen;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final size = constraints.biggest;
      final palette = ThemeTokens.of(context).palette;
      final middle = _Box.sizeOf(context, centre);
      // The group of a person is alone on its side.
      final left = centre is NetworkPerson
          ? around.whereType<NetworkGroup>().length
          : around.length ~/ 2;
      final sides = [around.sublist(0, left), around.sublist(left)];
      final line = middle.height + 10;
      final rows = max(sides[0].length, sides[1].length);
      final height = max(size.height, rows * line + 24);
      // Where the reader arrives, even when the sides are longer than the screen.
      final start = Offset(size.width / 2, size.height / 2);
      final boxes = <Widget>[];
      final lines = <_Line>[];
      for (final (side, nodes) in sides.indexed) {
        final top = max(
          12 + line / 2,
          start.dy - (nodes.length - 1) * line / 2,
        );
        for (final (index, node) in nodes.indexed) {
          final box = _Box.sizeOf(context, node);
          final y = top + index * line;
          final x = side == 0 ? 16.0 : size.width - 16 - box.width;
          lines.add((
            from: start,
            to: Offset(side == 0 ? x + box.width : x, y),
            strong: false,
          ));
          boxes.add(
            Positioned(
              left: x,
              top: y - box.height / 2,
              child: _Box(node: node, onTap: () => onOpen(node)),
            ),
          );
        }
      }
      return SingleChildScrollView(
        child: SizedBox(
          height: height,
          child: Stack(
            children: [
              Positioned.fill(
                child: CustomPaint(
                  painter: _Lines(
                    lines,
                    line: palette.outline,
                    strong: palette.primary,
                    curved: true,
                  ),
                ),
              ),
              ...boxes,
              Positioned(
                left: start.dx - middle.width / 2,
                top: start.dy - middle.height / 2,
                child: _Box(node: centre, onTap: null),
              ),
            ],
          ),
        ),
      );
    },
  );
}

typedef _Line = ({Offset from, Offset to, bool strong});

class _Lines extends CustomPainter {
  const _Lines(
    this.lines, {
    required this.line,
    required this.strong,
    this.curved = false,
  });

  final List<_Line> lines;
  final Color line, strong;
  final bool curved;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()..style = PaintingStyle.stroke;
    // The strong ones are above.
    for (final above in [false, true]) {
      paint
        ..color = above ? strong : line
        ..strokeWidth = above ? 2 : 1.2;
      for (final (:from, :to, strong: isStrong) in lines) {
        if (isStrong != above) continue;
        final path = Path()..moveTo(from.dx, from.dy);
        if (curved) {
          final half = (from.dx + to.dx) / 2;
          path.cubicTo(half, from.dy, half, to.dy, to.dx, to.dy);
        } else {
          path.lineTo(to.dx, to.dy);
        }
        canvas.drawPath(path, paint);
      }
    }
  }

  @override
  bool shouldRepaint(_Lines old) =>
      old.lines != lines || old.line != line || old.strong != strong;
}

/// The list of what is shared, or what is known of the thing that is open.
class _NetworkPanel extends StatelessWidget {
  const _NetworkPanel({
    required this.network,
    required this.api,
    required this.drawn,
  });

  final NetworkController network;
  final PoliticsApi api;

  /// The links are drawn beside.
  final bool drawn;

  @override
  Widget build(BuildContext context) {
    final NetworkController(:open, :part) = network;
    return Panel(
      // Starts each thing at the top.
      key: ValueKey(open),
      title: open?.name ?? 'Réseau au ${formatDay(network.day)}',
      scrollable: true,
      actions: [
        if (open != null) ...[
          ActionButton(
            label: 'Retour',
            icon: Icons.arrow_back,
            iconOnly: true,
            variant: Variant.plain,
            tone: Tone.neutral,
            onPressed: network.back,
          ),
          ActionButton(
            label: 'Tout le réseau',
            icon: Icons.hub_outlined,
            iconOnly: true,
            variant: Variant.plain,
            tone: Tone.neutral,
            onPressed: network.lookAtAll,
          ),
        ],
      ],
      child: switch (network.network) {
        final loaded when loaded.error != null => Failure(
          error: loaded.error!,
          onRetry: network.retry,
        ),
        final loaded when loaded.value != null => Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 8,
          children: [
            if (open == null)
              _Overview(network: network, part: part!, drawn: drawn)
            else
              _Opened(
                network: network,
                part: part!,
                open: open,
                api: api,
                drawn: drawn,
              ),
            const Notice(
              icon: Icons.info_outline,
              message:
                  'Ce sont les mots de la personne qui déclare. Avoir un '
                  'intérêt dans une société ne prouve pas qu’il a pesé sur un '
                  'vote.',
            ),
            _Sources(loaded.value!),
          ],
        ),
        _ => const Waiting(),
      },
    );
  }
}

class _Overview extends StatefulWidget {
  const _Overview({
    required this.network,
    required this.part,
    required this.drawn,
  });

  final NetworkController network;
  final NetworkPart part;
  final bool drawn;

  @override
  State<_Overview> createState() => _OverviewState();
}

class _OverviewState extends State<_Overview> {
  /// Beyond this, the user looks for one by its name.
  static const _rows = 60;

  String _search = '';

  @override
  Widget build(BuildContext context) {
    final _Overview(:network, :part, :drawn) = widget;
    if (part.organizations.isEmpty) {
      return const Empty(
        'Aucune organisation n’est déclarée par deux personnes à cette date.',
      );
    }
    final search = foldText(_search.trim());
    final found = <NetworkNode>[
      ...part.organizations,
      if (search.isNotEmpty) ...[...part.shared.keys, ...part.groups.keys],
    ].where((node) => foldText(node.name).contains(search)).toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        Text(
          '${formatCount(part.organizations.length, 'organisation déclarée', 'organisations déclarées')} '
          'par plusieurs des ${_people(part.shared.length)} de ce réseau.'
          '${drawn ? ' Le dessin montre les plus déclarées, et qui les relie.' : ''}',
        ),
        InputField(
          label: 'Rechercher',
          hint: 'Organisation, personne ou groupe',
          value: _search,
          onChanged: (text) => setState(() => _search = text ?? ''),
        ),
        if (found.isEmpty) const Text('Rien de ce nom dans ce réseau.'),
        for (final node in found.take(_rows))
          _Row(part: part, node: node, onOpen: network.lookAt),
        if (found.length > _rows)
          Text(
            'Et ${found.length - _rows} de plus : cherchez-les par leur nom.',
          ),
        if (!drawn && search.isEmpty) ...[
          const Text('Groupes', style: _bold),
          _Groups(part: part, network: network),
        ],
      ],
    );
  }
}

const _bold = TextStyle(fontWeight: FontWeight.w700);

class _Row extends StatelessWidget {
  const _Row({
    required this.part,
    required this.node,
    required this.onOpen,
    this.detail,
  });

  final NetworkPart part;
  final NetworkNode node;
  final ValueChanged<NetworkNode> onOpen;

  /// By default, how many things are linked to it.
  final String? detail;

  @override
  Widget build(BuildContext context) => ListRow(
    label: node.name,
    detail: detail ?? _countOf(part, node),
    trailing: const Icon(Icons.chevron_right),
    onTap: () => onOpen(node),
  );
}

class _Opened extends StatelessWidget {
  const _Opened({
    required this.network,
    required this.part,
    required this.open,
    required this.api,
    required this.drawn,
  });

  final NetworkController network;
  final NetworkPart part;
  final NetworkNode open;
  final PoliticsApi api;
  final bool drawn;

  /// How [person] is linked to [organization].
  static String _kindsOf(
    NetworkOrganization organization,
    NetworkPerson person,
  ) => {
    for (final link in organization.links)
      if (link.person == person) interestKinds[link.kind] ?? 'Autre intérêt',
  }.join(' · ');

  @override
  Widget build(BuildContext context) {
    final around = _around(part, open);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        Text(switch (open) {
          NetworkOrganization(:final people) =>
            '${_people(people.length)} déclarent cette organisation.',
          NetworkPerson(:final chamberName) => chamberName,
          NetworkGroup() =>
            '${formatCount(around.length, 'membre', 'membres')} dans ce réseau.',
        }),
        if (!drawn) _Tree(centre: open, around: around, onOpen: network.lookAt),
        if (drawn)
          for (final node in around)
            _Row(
              part: part,
              node: node,
              onOpen: network.lookAt,
              detail: switch ((open, node)) {
                (
                  final NetworkOrganization organization,
                  final NetworkPerson person,
                ) =>
                  [
                    ?person.group?.name,
                    if (network.kind == null) _kindsOf(organization, person),
                  ].join(' · '),
                (
                  final NetworkPerson person,
                  final NetworkOrganization organization,
                )
                    when network.kind == null =>
                  _kindsOf(organization, person),
                (_, NetworkGroup()) => 'Groupe à son dernier vote',
                _ => null,
              },
            ),
        if (open case final NetworkPerson person)
          PersonPolitics(api: api, person: person, day: network.day),
      ],
    );
  }
}

/// The same as [_Star], for a narrow screen: what is open, and its branches below.
class _Tree extends StatelessWidget {
  const _Tree({
    required this.centre,
    required this.around,
    required this.onOpen,
  });

  final NetworkNode centre;
  final List<NetworkNode> around;
  final ValueChanged<NetworkNode> onOpen;

  @override
  Widget build(BuildContext context) {
    final line = ThemeTokens.of(context).palette.outline;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _Box(node: centre, onTap: null),
        for (final (index, node) in around.indexed)
          Padding(
            padding: const EdgeInsets.only(left: 16),
            child: CustomPaint(
              painter: _Branch(line, last: index == around.length - 1),
              child: Padding(
                padding: const EdgeInsets.only(left: 24, top: 8),
                child: _Box(node: node, onTap: () => onOpen(node)),
              ),
            ),
          ),
      ],
    );
  }
}

/// The corner that leads to a branch, and the trunk that goes on to the next one.
class _Branch extends CustomPainter {
  const _Branch(this.line, {required this.last});

  final Color line;
  final bool last;

  @override
  void paint(Canvas canvas, Size size) {
    final middle = (size.height + 8) / 2;
    final path = Path()
      ..lineTo(0, last ? middle - 8 : size.height)
      ..moveTo(0, middle - 8)
      ..quadraticBezierTo(0, middle, 8, middle)
      ..lineTo(24, middle);
    canvas.drawPath(
      path,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.2
        ..color = line,
    );
  }

  @override
  bool shouldRepaint(_Branch old) => old.line != line || old.last != last;
}

class _Sources extends StatelessWidget {
  const _Sources(this.network);

  final Network network;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    spacing: 6,
    children: [
      const Divider(),
      Text(
        '${formatCount(network.declared, 'déclaration lue', 'déclarations lues')} : '
        'celles des personnes qui ont voté depuis le '
        '${formatDay(network.since)}.',
      ),
      const Text(
        'Une organisation n’est reconnue que par son nom : deux orthographes '
        'peuvent en faire deux, et deux homonymes une seule.',
      ),
      for (final source in network.sources) ...[
        Text('Source : ${source.publisher}', style: _bold),
        if (source.license.isNotEmpty) Text('Licence : ${source.license}'),
        SourceLink(source.url),
      ],
    ],
  );
}
