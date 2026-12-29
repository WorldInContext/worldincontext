import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'format.dart';
import 'loaded.dart';

/// The flags and coats of arms of that day. Nothing at all when none is known.
List<Widget> emblemsSection(
  Loaded<List<Emblem>> emblems, {
  required VoidCallback onRetry,
}) {
  if (emblems.error != null) {
    return [
      Notice(
        icon: Icons.error_outline,
        tone: Tone.danger,
        title: 'Drapeau non chargé',
        message: 'Le drapeau de ce territoire n’a pas pu être lu.',
        action: ActionButton(
          label: 'Réessayer',
          variant: Variant.outlined,
          tone: Tone.danger,
          size: ControlSize.small,
          onPressed: onRetry,
        ),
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
    Emblem(isFlag: true, isUnofficial: true) => 'Drapeau non officiel',
    Emblem(isFlag: true) => 'Drapeau',
    Emblem(isUnofficial: true) => 'Blason non officiel',
    _ => 'Blason',
  };

  /// What is known of its dates.
  String get _dates {
    final Period(:from, :to, :certain) = emblem.period;
    if (from.precision == 'unknown' &&
        (to.precision == 'open' || to.precision == 'unknown')) {
      return 'Dates inconnues : il peut être d’une autre époque.';
    }
    final term = formatTerm(emblem.period);
    final written = '${term[0].toUpperCase()}${term.substring(1)}';
    return certain ? written : '$written · date incertaine';
  }

  @override
  Widget build(BuildContext context) {
    final palette = ThemeTokens.of(context).palette;
    final small = TextStyle(fontSize: 12, color: palette.mutedText);
    final link = Uri.tryParse(emblem.pageUrl);
    // The address comes from data: only open web pages.
    final opens =
        link != null && (link.isScheme('https') || link.isScheme('http'));
    final author = emblem.author.isEmpty ? 'auteur non indiqué' : emblem.author;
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
              Text(_name, style: const TextStyle(fontWeight: FontWeight.w700)),
              Text(_dates),
              if (emblem.restrictions.contains('nazi'))
                const Text(
                  'Symbole nazi, montré ici comme document historique.',
                ),
              if (opens)
                InkWell(
                  onTap: () => launchUrl(link),
                  child: Text(
                    'Image : $author, ${emblem.license}',
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                    style: small.copyWith(decoration: TextDecoration.underline),
                  ),
                )
              else
                Text('Image : $author, ${emblem.license}', style: small),
            ],
          ),
        ),
      ],
    );
  }
}
