import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'format.dart';
import 'icons.dart';
import 'lines.dart';
import 'parts.dart';
import 'world_controller.dart';

/// The lines of the application: a name opens one alone, and its plus adds it to the map.
class LinesBar extends StatelessWidget {
  const LinesBar({super.key, required this.world, this.vertical = false});

  final WorldController world;

  /// On the left of a large screen. Otherwise, a strip that slides.
  final bool vertical;

  @override
  Widget build(BuildContext context) {
    final lines = [
      for (final line in Line.values)
        _LineButton(world: world, line: line, wide: vertical),
    ];
    return Semantics(
      container: true,
      label: 'Les grandes lignes',
      child: vertical
          ? SizedBox(
              width: 200,
              child: ListView(
                padding: const EdgeInsets.all(8),
                children: [
                  for (final line in lines)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 4),
                      child: line,
                    ),
                ],
              ),
            )
          : SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
              child: Row(spacing: 4, children: lines),
            ),
    );
  }
}

class _LineButton extends StatelessWidget {
  const _LineButton({
    required this.world,
    required this.line,
    required this.wide,
  });

  final WorldController world;
  final Line line;

  /// Takes all the width.
  final bool wide;

  @override
  Widget build(BuildContext context) {
    final tokens = ThemeTokens.of(context);
    final onMap = world.hasActive(line);
    final open = world.menu == line;
    final name = Text(
      line.title,
      style: TextStyle(fontWeight: open ? FontWeight.w700 : FontWeight.w500),
    );
    return Surface(
      variant: open || onMap ? Variant.outlined : Variant.plain,
      padding: EdgeInsets.zero,
      child: Row(
        mainAxisSize: wide ? MainAxisSize.max : MainAxisSize.min,
        children: [
          Flexible(
            fit: wide ? FlexFit.tight : FlexFit.loose,
            child: Semantics(
              button: true,
              selected: open,
              child: InkWell(
                borderRadius: BorderRadius.circular(tokens.radius),
                onTap: () => world.enterLine(line),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(minHeight: 48),
                  child: Padding(
                    padding: const EdgeInsets.only(left: 8, right: 4),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      spacing: 8,
                      children: [
                        Container(
                          width: 30,
                          height: 30,
                          decoration: BoxDecoration(
                            color: line.color,
                            borderRadius: BorderRadius.circular(
                              tokens.radius.clamp(0, 10),
                            ),
                          ),
                          child: Icon(
                            line.icon,
                            size: 18,
                            color: blackOrWhiteOn([line.color]),
                          ),
                        ),
                        if (wide) Expanded(child: name) else name,
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
          ActionButton(
            label: onMap
                ? 'Retirer ${line.title} de la carte'
                : 'Ajouter ${line.title} à la carte',
            icon: onMap ? Icons.check : Icons.add,
            iconOnly: true,
            variant: Variant.plain,
            tone: onMap ? Tone.primary : Tone.neutral,
            onPressed: () =>
                onMap ? world.leaveLine(line) : world.crossLine(line),
          ),
        ],
      ),
    );
  }
}

/// The subjects of a line, sector by sector.
class LinePanel extends StatefulWidget {
  const LinePanel({super.key, required this.world, required this.line});

  final WorldController world;
  final Line line;

  @override
  State<LinePanel> createState() => _LinePanelState();
}

class _LinePanelState extends State<LinePanel> {
  /// The sectors that the reader opened or closed.
  final _open = <String, bool>{};

  String _search = '';

  WorldController get world => widget.world;

  @override
  Widget build(BuildContext context) {
    final line = widget.line;
    final topics = world.topics;
    return Panel(
      title: line.title,
      leading: Icon(line.icon, color: line.ink(context)),
      scrollable: true,
      padding: const EdgeInsets.all(8),
      actions: [
        ActionButton(
          label: 'Voir les territoires',
          icon: Icons.close,
          iconOnly: true,
          variant: Variant.plain,
          tone: Tone.neutral,
          onPressed: () => world.openMenu(null),
        ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 4,
        children: [
          if (topics.error case final error?)
            Failure(error: error, onRetry: world.retry)
          else if (topics.value == null)
            const Waiting()
          else ...[
            Padding(
              padding: const EdgeInsets.all(8),
              child: InputField(
                label: 'Trouver un sujet dans toutes les lignes',
                value: _search,
                onChanged: (text) => setState(() => _search = text ?? ''),
              ),
            ),
            if (foldText(_search.trim()) case final search
                when search.isNotEmpty)
              ..._found(search)
            else
              ..._sectors(line),
          ],
        ],
      ),
    );
  }

  List<Widget> _found(String search) {
    final found = [
      for (final topic in world.offered)
        if (foldText('${topic.name} ${topic.sector}').contains(search)) topic,
    ];
    return [
      if (found.isEmpty) const Empty('Aucun sujet de ce nom.'),
      for (final line in Line.values)
        if (found.where((topic) => topic.line == line).toList() case final own
            when own.isNotEmpty) ...[
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
            child: IconTitle(line.title, icon: line.icon),
          ),
          for (final topic in own) _TopicRow(world: world, topic: topic),
        ],
    ];
  }

  List<Widget> _sectors(Line line) {
    final sectors = bySector(
      world.offered.where((topic) => topic.line == line),
    );
    if (sectors.isEmpty) return const [Empty('Aucun sujet pour l’instant.')];
    return [
      for (final MapEntry(key: sector, value: topics) in sectors.entries)
        if (_open[sector] ?? sectors.length == 1 || topics.any(world.isActive)
            case final open) ...[
          if (sectors.length > 1)
            Semantics(
              expanded: open,
              child: ListRow(
                label: sector,
                detail: formatCount(topics.length, 'sujet', 'sujets'),
                leading: Icon(
                  AppIcons.ofSector(sector) ?? line.icon,
                  color: line.ink(context),
                ),
                trailing: Icon(open ? Icons.expand_less : Icons.expand_more),
                onTap: () => setState(() => _open[sector] = !open),
              ),
            ),
          if (open)
            for (final topic in topics)
              Padding(
                padding: EdgeInsets.only(left: sectors.length > 1 ? 16 : 0),
                child: _TopicRow(world: world, topic: topic),
              ),
        ],
    ];
  }
}

class _TopicRow extends StatelessWidget {
  const _TopicRow({required this.world, required this.topic});

  final WorldController world;
  final Topic topic;

  @override
  Widget build(BuildContext context) {
    final active = world.isActive(topic);
    final drawn =
        topic.kind == TopicKind.colour || topic.kind == TopicKind.layer;
    return ListRow(
      label: topic.name,
      detail: topic.isKnown || topic.family == 'borders'
          ? topic.kind.label
          : 'Pas encore de données',
      leading: Icon(topic.icon),
      selected: active,
      trailing: active
          ? ActionButton(
              label: 'Détailler ${topic.name}',
              icon: Icons.format_list_bulleted,
              iconOnly: true,
              size: ControlSize.small,
              variant: Variant.plain,
              onPressed: () => world.reveal(topic.code),
            )
          : Icon(drawn ? Icons.add : Icons.chevron_right),
      onTap: drawn && !world.canDraw ? null : () => world.toggle(topic),
    );
  }
}
