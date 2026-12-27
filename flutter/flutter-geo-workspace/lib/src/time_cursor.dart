import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:flutter/services.dart';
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

/// Chooses a day of a period, even a long one: the slider goes to about a year, the box to an
/// exact one, and the calendar to any day.
class TimeCursor extends StatefulWidget {
  const TimeCursor({
    super.key,
    required this.day,
    required this.firstDay,
    required this.lastDay,
    required this.onChanged,
    required this.format,
    this.bookmarks = const [],
    this.labels = const TimeCursorLabels(),
  });

  /// In UTC, at midnight, as every day of this widget.
  final DateTime day;

  /// The period, both days included. A year that starts before it gives its first day.
  final DateTime firstDay, lastDay;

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

  late final _typed = TextEditingController(text: '${widget.day.year}');
  final _typing = FocusNode();

  @override
  void initState() {
    super.initState();
    _typing.addListener(_leave);
  }

  @override
  void didUpdateWidget(TimeCursor old) {
    super.didUpdateWidget(old);
    if (old.day != widget.day) _typed.text = '${widget.day.year}';
  }

  @override
  void dispose() {
    _typing.dispose();
    _typed.dispose();
    super.dispose();
  }

  DateTime _start(int year) {
    final day = DateTime.utc(year);
    if (day.isBefore(widget.firstDay)) return widget.firstDay;
    return day.isAfter(widget.lastDay) ? widget.lastDay : day;
  }

  void _goTo(int year) => widget.onChanged(_start(year));

  /// The keyboard also leaves the box when it validates.
  void _leave() {
    if (!_typing.hasFocus) _submit();
  }

  /// Goes to the year typed, or to the closest one.
  void _submit() {
    final year = int.tryParse(_typed.text) ?? widget.day.year;
    if (year != widget.day.year) _goTo(year);
    _typed.text = '${year == widget.day.year ? year : _start(year).year}';
  }

  Future<void> _choose() async {
    final chosen = await showDatePicker(
      context: context,
      initialDate: widget.day,
      firstDate: widget.firstDay,
      lastDate: widget.lastDay,
    );
    if (chosen == null || !mounted) return;
    widget.onChanged(DateTime.utc(chosen.year, chosen.month, chosen.day));
  }

  @override
  Widget build(BuildContext context) {
    final labels = widget.labels;
    final spacing = ThemeTokens.of(context).spacing;
    final firstYear = widget.firstDay.year;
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
                _dragged == null ? widget.day : _start(year),
              ),
              icon: Icons.calendar_today,
              variant: Variant.tonal,
              onPressed: _choose,
            ),
            for (final bookmark in widget.bookmarks)
              ActionButton(
                label: '$bookmark',
                variant: widget.day == _start(bookmark)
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
              onPressed: year > firstYear ? () => _goTo(year - 1) : null,
            ),
            SizedBox(
              width: 64,
              child: MergeSemantics(
                child: Semantics(
                  label: labels.year,
                  child: TextField(
                    controller: _typed,
                    focusNode: _typing,
                    textAlign: TextAlign.center,
                    keyboardType: TextInputType.number,
                    inputFormatters: [
                      FilteringTextInputFormatter.digitsOnly,
                      LengthLimitingTextInputFormatter(4),
                    ],
                    decoration: InputDecoration(
                      isDense: true,
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 4,
                        vertical: 12,
                      ),
                      border: const OutlineInputBorder(),
                    ),
                  ),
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
            Expanded(
              child: Semantics(
                label: labels.year,
                child: Slider(
                  min: firstYear.toDouble(),
                  max: lastYear.toDouble(),
                  value: year.clamp(firstYear, lastYear).toDouble(),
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
          ],
        ),
      ],
    );
  }
}
