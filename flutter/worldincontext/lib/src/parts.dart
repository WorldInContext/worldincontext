import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'format.dart';
import 'freshness.dart';
import 'icons.dart';
import 'loaded.dart';
import 'languages.dart';

const bold = TextStyle(fontWeight: FontWeight.w700);

/// Of a detail, smaller than the text around it.
TextStyle mutedStyle(BuildContext context, [double size = 12]) =>
    TextStyle(fontSize: size, color: ThemeTokens.of(context).palette.mutedText);

class Muted extends StatelessWidget {
  const Muted(this.text, {super.key, this.size = 12});

  final String text;
  final double size;

  @override
  Widget build(BuildContext context) =>
      Text(text, style: mutedStyle(context, size));
}

/// A button without words around the content, such as the one that closes a panel.
class IconAction extends StatelessWidget {
  const IconAction(
    this.icon,
    this.label, {
    super.key,
    required this.onPressed,
    this.size = ControlSize.normal,
  });

  final IconData icon;

  /// For the tooltip and the screen readers.
  final String label;
  final VoidCallback? onPressed;
  final ControlSize size;

  @override
  Widget build(BuildContext context) => ActionButton(
    label: label,
    icon: icon,
    iconOnly: true,
    size: size,
    variant: Variant.plain,
    tone: Tone.neutral,
    onPressed: onPressed,
  );
}

/// Stops looking at one place, [name], in a list.
class BackToWorld extends StatelessWidget {
  const BackToWorld(this.name, {super.key, required this.onPressed});

  final String name;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) => Align(
    alignment: Alignment.centerLeft,
    child: ActionButton(
      label: texts.backToWorld(name),
      icon: Icons.public,
      size: ControlSize.small,
      variant: Variant.outlined,
      tone: Tone.neutral,
      onPressed: onPressed,
    ),
  );
}

/// Null if [url] is not a web page: the address comes from data.
Uri? webPage(String url) {
  final link = Uri.tryParse(url);
  return link != null && (link.isScheme('https') || link.isScheme('http'))
      ? link
      : null;
}

/// Opens the page of a source. Nothing if it is not a web page.
class SourceLink extends StatelessWidget {
  const SourceLink(this.url, {super.key, this.label});

  final String url;

  /// `See the source` if it is null.
  final String? label;

  @override
  Widget build(BuildContext context) {
    final link = webPage(url);
    if (link == null) return const SizedBox.shrink();
    return ActionButton(
      label: label ?? texts.seeSource,
      icon: Icons.open_in_new,
      variant: Variant.tonal,
      size: ControlSize.small,
      onPressed: () => launchUrl(link),
    );
  }
}

final _item = RegExp(r'^Q[1-9]\d*$');

/// The address of an item of Wikidata, the same in every language.
const _wikidata = 'https://www.wikidata.org/wiki/';

/// The languages of the articles to open when there is none in the one of the application.
const _otherArticles = ['en', 'fr', 'de', 'es', 'it', 'pl', 'pt', 'nl', 'ru'];

/// Opens the page of something in Wikidata, and its article in Wikipedia.
///
/// Wikidata finds the article, in the first language that has one: no address is kept here.
class ItemLinks extends StatelessWidget {
  const ItemLinks(this.item, {super.key, this.page = '', this.pageLabel});

  /// Its number, such as `Q142`. There are no links to Wikidata if it is anything else.
  final String? item;

  /// Its page in another source, or empty.
  final String page;
  final String? pageLabel;

  @override
  Widget build(BuildContext context) {
    final item = this.item;
    final known = item != null && _item.hasMatch(item);
    final hasPage = webPage(page) != null && !page.startsWith(_wikidata);
    if (!known && !hasPage) return const SizedBox.shrink();
    final wikis = {
      language.code,
      ..._otherArticles,
    }.map((code) => '${code}wiki').join(',');
    return Align(
      alignment: AlignmentDirectional.centerStart,
      child: Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          if (known) ...[
            SourceLink(
              '${_wikidata}Special:GoToLinkedPage/$wikis/$item',
              label: texts.wikipedia,
            ),
            SourceLink('$_wikidata$item', label: texts.wikidata),
          ],
          if (hasPage) SourceLink(page, label: pageLabel),
        ],
      ),
    );
  }
}

/// The credit that a licence asks for, and what a reader must know of a source.
class SourceCard extends StatelessWidget {
  const SourceCard(this.source, {super.key, this.showsAuthority = false});

  final Source source;

  /// Whether to say how official it is, even if nobody said it.
  final bool showsAuthority;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    spacing: 6,
    children: [
      const Divider(),
      Text(texts.sourceIs(source.publisher), style: bold),
      if (showsAuthority)
        Tag(
          authorityLabel(source.authority),
          tone: source.isOfficial ? Tone.success : Tone.neutral,
        ),
      Muted(source.name),
      if (source.note.isNotEmpty) Text(source.note),
      Muted(licenseLabel(source.license)),
      FreshnessNote(source.code),
      SourceLink(source.url),
    ],
  );
}

class Failure extends StatelessWidget {
  const Failure({super.key, required this.error, required this.onRetry});

  final ApiException error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    if (error case ApiErrorResponse(code: 'profile_unavailable')) {
      return Notice(
        icon: Icons.event_busy,
        title: texts.noFigureTitle,
        message: texts.chooseOtherDate,
      );
    }
    return RetryNotice(
      title: texts.loadFailed,
      message: switch (error) {
        ApiUnreachable() => texts.serverSilent,
        ApiInvalidAnswer() => texts.answerInvalid,
        ApiErrorResponse(code: 'too_many_requests') => texts.tooManyRequests,
        ApiErrorResponse(:final code) => texts.serverRefused(code),
        ApiCancelled() => texts.requestCancelled,
      },
      onRetry: onRetry,
    );
  }
}

/// Something that could not be loaded.
class RetryNotice extends StatelessWidget {
  const RetryNotice({
    super.key,
    this.title,
    required this.message,
    required this.onRetry,
  });

  final String? title;
  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) => Notice(
    icon: Icons.error_outline,
    tone: Tone.danger,
    title: title,
    message: message,
    action: ActionButton(
      label: texts.tryAgain,
      variant: Variant.outlined,
      tone: Tone.danger,
      size: ControlSize.small,
      onPressed: onRetry,
    ),
  );
}

class Waiting extends StatelessWidget {
  const Waiting({super.key});

  @override
  Widget build(BuildContext context) => Center(
    child: Padding(
      padding: EdgeInsets.all(24),
      child: CircularProgressIndicator(semanticsLabel: texts.loading),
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

/// The first lines of a long list, with a search when some are left out.
class SearchList<T> extends StatefulWidget {
  const SearchList({
    super.key,
    required this.controller,
    required this.items,
    required this.textOf,
    required this.row,
    required this.label,
    required this.empty,
    required this.cut,
  });

  /// Keeps what is typed.
  final LoadingController controller;

  /// In the order to show them.
  final List<T> items;

  /// Where the search looks.
  final String Function(T item) textOf;

  final Widget Function(T item) row;

  /// Of the search.
  final String label;

  /// When the search finds nothing.
  final String empty;

  /// Says that only [most] lines are there, among [count].
  final String Function(int count) cut;

  static const most = 100;

  @override
  State<SearchList<T>> createState() => _SearchListState<T>();
}

class _SearchListState<T> extends State<SearchList<T>> {
  @override
  Widget build(BuildContext context) {
    final controller = widget.controller;
    final search = foldText(controller.filter.trim());
    final found = [
      for (final item in widget.items)
        if (foldText(widget.textOf(item)).contains(search)) item,
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        if (widget.items.length > SearchList.most)
          InputField(
            label: widget.label,
            value: controller.filter,
            onChanged: (text) => setState(() => controller.filter = text ?? ''),
          ),
        if (found.isEmpty)
          Empty(widget.empty)
        else
          Column(
            children: [
              for (final item in found.take(SearchList.most)) widget.row(item),
            ],
          ),
        if (found.length > SearchList.most) Text(widget.cut(found.length)),
      ],
    );
  }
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
        theme.isEmpty ? texts.otherTheme : theme,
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
              label: texts.search,
              value: _search,
              onChanged: (text) => setState(() => _search = text ?? ''),
            ),
          ),
        if (found.isEmpty) Text(texts.noIndicatorNamed),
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
