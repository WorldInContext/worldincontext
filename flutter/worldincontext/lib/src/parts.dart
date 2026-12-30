import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'format.dart';
import 'icons.dart';

/// Opens the page of a source. Nothing if it is not a web page: the address comes from data.
class SourceLink extends StatelessWidget {
  const SourceLink(this.url, {super.key, this.label = 'Voir la source'});

  final String url, label;

  @override
  Widget build(BuildContext context) {
    final link = Uri.tryParse(url);
    if (link == null || !(link.isScheme('https') || link.isScheme('http'))) {
      return const SizedBox.shrink();
    }
    return ActionButton(
      label: label,
      icon: Icons.open_in_new,
      variant: Variant.tonal,
      size: ControlSize.small,
      onPressed: () => launchUrl(link),
    );
  }
}

/// The credit that a licence asks for.
class SourceCard extends StatelessWidget {
  const SourceCard(this.source, {super.key});

  final Source source;

  @override
  Widget build(BuildContext context) {
    final muted = ThemeTokens.of(context).palette.mutedText;
    Widget detail(String text) =>
        Text(text, style: TextStyle(fontSize: 12, color: muted));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 6,
      children: [
        const Divider(),
        Text(
          'Source : ${source.publisher}',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        Tag(
          authorityLabel(source.authority),
          tone: source.isOfficial ? Tone.success : Tone.neutral,
        ),
        detail(source.name),
        detail(
          source.license.isEmpty
              ? 'Licence non renseignée'
              : 'Licence : ${source.license}',
        ),
        SourceLink(source.url),
      ],
    );
  }
}

/// The same for a source that says what a reader must know.
class NotedSourceCard extends StatelessWidget {
  const NotedSourceCard(this.source, {super.key});

  final EventSource source;

  @override
  Widget build(BuildContext context) {
    final muted = ThemeTokens.of(context).palette.mutedText;
    Widget detail(String text) =>
        Text(text, style: TextStyle(fontSize: 12, color: muted));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 6,
      children: [
        const Divider(),
        Text(
          'Source : ${source.publisher}',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        detail(source.name),
        if (source.note.isNotEmpty) Text(source.note),
        detail(
          source.license.isEmpty
              ? 'Licence non renseignée'
              : 'Licence : ${source.license}',
        ),
        SourceLink(source.url),
      ],
    );
  }
}

class Failure extends StatelessWidget {
  const Failure({super.key, required this.error, required this.onRetry});

  final ApiException error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    if (error case ApiErrorResponse(code: 'profile_unavailable')) {
      return const Notice(
        icon: Icons.event_busy,
        title: 'Pas de chiffre à cette date',
        message: 'Choisissez une autre date.',
      );
    }
    return Notice(
      icon: Icons.error_outline,
      tone: Tone.danger,
      title: 'Chargement impossible',
      message: switch (error) {
        ApiUnreachable() => 'Le serveur ne répond pas.',
        ApiInvalidAnswer() => 'La réponse du serveur n’est pas comprise. L’application est peut-être à mettre à jour.',
        ApiErrorResponse(:final code) => 'Le serveur a refusé ($code).',
        ApiCancelled() => 'La demande a été annulée.',
      },
      action: ActionButton(
        label: 'Réessayer',
        variant: Variant.outlined,
        tone: Tone.danger,
        size: ControlSize.small,
        onPressed: onRetry,
      ),
    );
  }
}

class Waiting extends StatelessWidget {
  const Waiting({super.key});

  @override
  Widget build(BuildContext context) => const Center(
    child: Padding(
      padding: EdgeInsets.all(24),
      child: CircularProgressIndicator(semanticsLabel: 'Chargement'),
    ),
  );
}

class Empty extends StatelessWidget {
  const Empty(this.message, {super.key});

  final String message;

  @override
  Widget build(BuildContext context) =>
      Padding(padding: const EdgeInsets.all(8), child: Text(message));
}

/// Buttons on several lines if they need them, except on a phone, where they slide.
class ButtonStrip extends StatelessWidget {
  const ButtonStrip({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) => constraints.maxWidth >= 500
        ? Wrap(spacing: 8, runSpacing: 8, children: children)
        : SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(spacing: 8, children: children),
          ),
  );
}

/// A button that stays pressed while what it shows is there.
class ShownButton extends StatelessWidget {
  const ShownButton({
    super.key,
    required this.label,
    required this.shown,
    required this.onPressed,
    this.icon,
    this.idle = Variant.outlined,
  });

  final String label;
  final IconData? icon;
  final bool shown;
  final VoidCallback onPressed;

  /// When it is not pressed.
  final Variant idle;

  @override
  Widget build(BuildContext context) => Semantics(
    toggled: shown,
    child: ActionButton(
      label: label,
      icon: icon,
      variant: shown ? Variant.filled : idle,
      tone: shown ? Tone.primary : Tone.neutral,
      onPressed: onPressed,
    ),
  );
}

/// The indicators by theme, in the order of the first one of each.
Map<String, List<Indicator>> byTheme(Iterable<Indicator> indicators) {
  final themes = <String, List<Indicator>>{};
  for (final indicator in indicators) {
    themes.putIfAbsent(indicator.theme, () => []).add(indicator);
  }
  return themes;
}

/// The name of a theme, above its indicators.
class ThemeTitle extends StatelessWidget {
  const ThemeTitle(this.theme, {super.key});

  /// Empty for the indicators without one.
  final String theme;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 12, bottom: 4),
    child: Semantics(
      header: true,
      child: IconTitle(
        theme.isEmpty ? 'Autres' : theme,
        icon: AppIcons.ofTheme(theme),
      ),
    ),
  );
}

/// A title, after the icon of what it is about if there is one.
class IconTitle extends StatelessWidget {
  const IconTitle(this.text, {super.key, required this.icon, this.fontSize});

  final String text;
  final IconData? icon;
  final double? fontSize;

  @override
  Widget build(BuildContext context) => Row(
    spacing: 8,
    children: [
      if (icon != null) Icon(icon, size: 20),
      Expanded(
        child: Text(
          text,
          style: TextStyle(fontSize: fontSize, fontWeight: FontWeight.w700),
        ),
      ),
    ],
  );
}

/// Every indicator by theme, with a search when there are many.
class IndicatorChoice extends StatefulWidget {
  const IndicatorChoice({
    super.key,
    required this.indicators,
    required this.chosen,
    required this.onChosen,
  });

  final List<Indicator> indicators;
  final Indicator? chosen;
  final ValueChanged<Indicator> onChosen;

  @override
  State<IndicatorChoice> createState() => _IndicatorChoiceState();
}

class _IndicatorChoiceState extends State<IndicatorChoice> {
  String _search = '';

  @override
  Widget build(BuildContext context) {
    final indicators = widget.indicators;
    final search = foldText(_search.trim());
    final found = indicators.where(
      (one) => foldText('${one.name} ${one.theme}').contains(search),
    );
    final themes = byTheme(found);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (indicators.length > 8)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: InputField(
              label: 'Rechercher',
              value: _search,
              onChanged: (text) => setState(() => _search = text ?? ''),
            ),
          ),
        if (found.isEmpty) const Text('Aucun indicateur de ce nom.'),
        for (final MapEntry(key: theme, value: indicators)
            in themes.entries) ...[
          if (themes.length > 1 || theme.isNotEmpty) ThemeTitle(theme),
          for (final indicator in indicators)
            ListRow(
              label: '${indicator.name} (${indicator.unit.label})',
              detail: indicator.definition.isEmpty
                  ? null
                  : indicator.definition,
              selected: indicator.code == widget.chosen?.code,
              onTap: () {
                Navigator.pop(context);
                widget.onChosen(indicator);
              },
            ),
        ],
      ],
    );
  }
}
