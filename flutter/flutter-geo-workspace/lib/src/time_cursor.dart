import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

/// The texts of a [TimeCursor], in the language of the application.
@immutable
class TimeCursorLabels {
  const TimeCursorLabels({
    this.year = 'Year',
    this.previousYear = 'Previous year',
    this.nextYear = 'Next year',
    this.chooseDay = 'Choose a day',
  });

  final String year, previousYear, nextYear, chooseDay;
}

/// Chooses a day: the slider goes to the first day of a year, and a calendar to any day.
class TimeCursor extends StatefulWidget {
  const TimeCursor({
    super.key,
    required this.day,
    required this.firstYear,
    required this.lastDay,
    required this.onChanged,
    required this.format,
    this.bookmarks = const [],
    this.labels = const TimeCursorLabels(),
  });

  /// In UTC, at midnight, as every day of this widget.
  final DateTime day;

  final int firstYear;
  final DateTime lastDay;

  /// Called when a day is chosen, not while the slider moves.
  final ValueChanged<DateTime> onChanged;

  final String Function(DateTime day) format;

  /// Years with a shortcut.
  final List<int> bookmarks;

  final TimeCursorLabels labels;

  @override
  State<TimeCursor> createState() => _TimeCursorState();
}

class _TimeCursorState extends State<TimeCursor> {
  /// The year under the finger, until it is released.
  int? _dragged;

  void _goTo(int year) => widget.onChanged(DateTime.utc(year));

  Future<void> _choose() async {
    final chosen = await showDatePicker(
      context: context,
      initialDate: widget.day,
      firstDate: DateTime.utc(widget.firstYear),
      lastDate: widget.lastDay,
    );
    if (chosen == null || !mounted) return;
    widget.onChanged(DateTime.utc(chosen.year, chosen.month, chosen.day));
  }

  @override
  Widget build(BuildContext context) {
    final labels = widget.labels;
    final spacing = ThemeTokens.of(context).spacing;
    final lastYear = widget.lastDay.year;
    final year = _dragged ?? widget.day.year;
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Wrap(
          alignment: WrapAlignment.center,
          spacing: spacing,
          runSpacing: spacing,
          children: [
            ActionButton(
              label: widget.format(
                _dragged == null ? widget.day : DateTime.utc(year),
              ),
              icon: Icons.calendar_today,
              variant: Variant.tonal,
              onPressed: _choose,
            ),
            for (final bookmark in widget.bookmarks)
              ActionButton(
                label: '$bookmark',
                variant: widget.day == DateTime.utc(bookmark)
                    ? Variant.filled
                    : Variant.outlined,
                onPressed: () => _goTo(bookmark),
              ),
          ],
        ),
        Row(
          children: [
            ActionButton(
              label: labels.previousYear,
              icon: Icons.chevron_left,
              iconOnly: true,
              variant: Variant.plain,
              onPressed: year > widget.firstYear ? () => _goTo(year - 1) : null,
            ),
            Expanded(
              child: Semantics(
                label: labels.year,
                child: Slider(
                  min: widget.firstYear.toDouble(),
                  max: lastYear.toDouble(),
                  value: year.clamp(widget.firstYear, lastYear).toDouble(),
                  label: '$year',
                  semanticFormatterCallback: (value) => '${value.round()}',
                  onChanged: (value) =>
                      setState(() => _dragged = value.round()),
                  onChangeEnd: (value) {
                    setState(() => _dragged = null);
                    _goTo(value.round());
                  },
                ),
              ),
            ),
            ActionButton(
              label: labels.nextYear,
              icon: Icons.chevron_right,
              iconOnly: true,
              variant: Variant.plain,
              onPressed: year < lastYear ? () => _goTo(year + 1) : null,
            ),
          ],
        ),
      ],
    );
  }
}
