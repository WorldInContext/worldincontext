import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api.dart';
import '../format.dart';
import '../loaded.dart';
import '../parts.dart';
import '../languages.dart';

/// The flags and coats of arms of that day. Nothing at all when none is known.
List<Widget> emblemsSection(
  Loaded<List<Emblem>> emblems, {
  required VoidCallback onRetry,
}) {
  if (emblems.error != null) {
    return [
      RetryNotice(
        title: texts.flagFailed,
        message: texts.flagFailedNote,
        onRetry: onRetry,
      ),
    ];
  }
  return [
    for (final emblem in emblems.value ?? const <Emblem>[]) _EmblemRow(emblem),
  ];
}

class _EmblemRow extends StatelessWidget {
  const _EmblemRow(this.emblem);

  final Emblem emblem;

  String get _name => switch (emblem) {
    Emblem(isFlag: true, isUnofficial: true) => texts.flagUnofficial,
    Emblem(isFlag: true) => texts.flag,
    Emblem(isUnofficial: true) => texts.armsUnofficial,
    _ => texts.arms,
  };

  /// What is known of its dates.
  String get _dates {
    final Period(:from, :to, :certain) = emblem.period;
    if (from.precision == 'unknown' &&
        (to.precision == 'open' || to.precision == 'unknown')) {
      return texts.emblemUndated;
    }
    final term = formatTerm(emblem.period);
    final written = sentence(term);
    return certain ? written : '$written · ${texts.uncertainDate}';
  }

  @override
  Widget build(BuildContext context) {
    final palette = ThemeTokens.of(context).palette;
    final small = mutedStyle(context);
    final link = webPage(emblem.pageUrl);
    final author = emblem.author.isEmpty ? texts.authorUnknown : emblem.author;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 12,
      children: [
        SizedBox(
          width: 96,
          height: 72,
          child: Center(
            child: DecoratedBox(
              // A white flag must show on a white panel. A coat of arms has its own shape.
              position: DecorationPosition.foreground,
              decoration: BoxDecoration(
                border: emblem.isFlag
                    ? Border.all(color: palette.border)
                    : null,
              ),
              child: Image.memory(
                emblem.image,
                semanticLabel: _name,
                fit: BoxFit.contain,
                filterQuality: FilterQuality.medium,
                errorBuilder: (_, _, _) =>
                    const Icon(Icons.broken_image_outlined),
              ),
            ),
          ),
        ),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 2,
            children: [
              Text(_name, style: bold),
              Text(_dates),
              if (emblem.restrictions.contains('nazi')) Text(texts.naziSymbol),
              if (link != null)
                InkWell(
                  onTap: () => launchUrl(link),
                  child: Text(
                    texts.imageBy(author, emblem.license),
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                    style: small.copyWith(decoration: TextDecoration.underline),
                  ),
                )
              else
                Text(texts.imageBy(author, emblem.license), style: small),
            ],
          ),
        ),
      ],
    );
  }
}
