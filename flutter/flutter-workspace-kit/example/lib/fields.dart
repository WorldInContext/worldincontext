import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

const countries = [
  Option('FR', 'France', detail: 'Europe'),
  Option('DE', 'Germany', detail: 'Europe'),
  Option('CI', "Côte d'Ivoire", detail: 'Africa'),
  Option('JP', 'Japan', detail: 'Asia'),
  Option('US', 'United States', detail: 'America'),
];

/// Fields linked to a form, with its checks and an answer from a server.
class FormPanel extends StatefulWidget {
  const FormPanel({super.key});

  @override
  State<FormPanel> createState() => _FormPanelState();
}

class _FormPanelState extends State<FormPanel> {
  final _form = FormController(values: {'year': 1980, 'format': 'map'});

  @override
  void dispose() {
    _form.dispose();
    super.dispose();
  }

  void _send() {
    if (!_form.validate()) return;
    if (_form.value<String>('title') == 'France') {
      _form.reject({'title': 'The server already has this title.'});
      return;
    }
    showToast(context, 'Sent: ${_form.values}', tone: Tone.success);
  }

  @override
  Widget build(BuildContext context) => FormArea(
    controller: _form,
    child: Panel(
      title: 'Form',
      footer: Wrap(
        alignment: WrapAlignment.end,
        spacing: 8,
        runSpacing: 8,
        children: [
          ActionButton(
            label: 'Start again',
            variant: Variant.outlined,
            tone: Tone.neutral,
            onPressed: _form.reset,
          ),
          ActionButton(label: 'Send', onPressed: _send),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const FormSummary(),
          Columns(
            children: [
              Bound<String>(
                name: 'title',
                label: 'Title',
                required: true,
                builder: (field) => InputField(
                  label: field.label,
                  value: field.value,
                  error: field.error,
                  required: field.required,
                  onChanged: field.change,
                  help: 'The server refuses "France"',
                ),
              ),
              Bound<num>(
                name: 'year',
                label: 'Year',
                required: true,
                check: (value) => value! < 1900 || value > 2100
                    ? 'Between 1900 and 2100.'
                    : null,
                builder: (field) => NumberField(
                  label: field.label,
                  value: field.value,
                  error: field.error,
                  required: field.required,
                  onChanged: field.change,
                  min: 1900,
                  max: 2100,
                ),
              ),
              Bound<Option<String>>(
                name: 'country',
                label: 'Country',
                required: true,
                builder: (field) => SearchField(
                  label: field.label,
                  value: field.value,
                  error: field.error,
                  required: field.required,
                  onChanged: field.change,
                  options: countries,
                  hint: 'Try "cote"',
                ),
              ),
              Bound<DateTime>(
                name: 'date',
                label: 'Published on',
                builder: (field) => DateField(
                  label: field.label,
                  value: field.value,
                  error: field.error,
                  onChanged: field.change,
                  first: DateTime(1900),
                  last: DateTime(2100),
                ),
              ),
              Bound<String>(
                name: 'format',
                label: 'Format',
                builder: (field) => ChoiceField(
                  label: field.label,
                  value: field.value,
                  error: field.error,
                  onChanged: field.change,
                  buttons: true,
                  options: const [
                    Option('map', 'Map', icon: Icons.map_outlined),
                    Option('table', 'Table', icon: Icons.table_rows_outlined),
                  ],
                ),
              ),
              Bound<bool>(
                name: 'terms',
                label: 'I have checked the sources',
                required: true,
                builder: (field) => CheckField(
                  label: field.label,
                  value: field.value,
                  error: field.error,
                  required: field.required,
                  onChanged: field.change,
                ),
              ),
            ],
          ),
        ],
      ),
    ),
  );
}

/// The other fields and states, without a form.
class MoreFieldsPanel extends StatefulWidget {
  const MoreFieldsPanel({super.key});

  @override
  State<MoreFieldsPanel> createState() => _MoreFieldsPanelState();
}

class _MoreFieldsPanelState extends State<MoreFieldsPanel> {
  String? _password = 'secret';
  String? _notes;
  String? _source = 'un';
  String? _precision = 'year';
  List<String>? _regions = ['europe', 'asia'];
  bool? _undecided;
  bool? _live = true;
  double? _opacity = 60;
  DateTimeRange? _range = DateTimeRange(
    start: DateTime(1980),
    end: DateTime(2020, 12, 31),
  );
  TimeOfDay? _time = const TimeOfDay(hour: 9, minute: 30);

  @override
  Widget build(BuildContext context) => Panel(
    title: 'More fields',
    child: Columns(
      children: [
        SelectField(
          label: 'Source',
          value: _source,
          options: const [
            Option('un', 'United Nations', detail: 'Every country'),
            Option('insee', 'INSEE', detail: 'France only'),
            Option('old', 'Archive', detail: 'Closed', enabled: false),
          ],
          onChanged: (value) => setState(() => _source = value),
        ),
        MultiSelectField(
          label: 'Regions',
          value: _regions,
          options: const [
            Option('africa', 'Africa'),
            Option('america', 'America'),
            Option('asia', 'Asia'),
            Option('europe', 'Europe'),
          ],
          onChanged: (value) => setState(() => _regions = value),
        ),
        DateRangeField(
          label: 'Period',
          value: _range,
          first: DateTime(1900),
          last: DateTime(2100),
          onChanged: (value) => setState(() => _range = value),
        ),
        TimeField(
          label: 'Update time',
          value: _time,
          onChanged: (value) => setState(() => _time = value),
        ),
        InputField(
          label: 'Password',
          value: _password,
          secret: true,
          onChanged: (value) => setState(() => _password = value),
        ),
        const InputField(
          label: 'Disabled',
          value: 'Cannot be changed',
          onChanged: null,
        ),
        InputField(
          label: 'Notes',
          value: _notes,
          lines: 3,
          hint: 'A paragraph',
          variant: Variant.tonal,
          onChanged: (value) => setState(() => _notes = value),
        ),
        InputField(
          label: 'With an error',
          value: 'Atlantis',
          error: 'This country does not exist.',
          onChanged: (_) {},
        ),
        ChoiceField(
          label: 'Precision',
          value: _precision,
          options: const [
            Option('day', 'Day'),
            Option('year', 'Year'),
            Option('century', 'Century', detail: 'For the oldest maps'),
          ],
          onChanged: (value) => setState(() => _precision = value),
        ),
        Column(
          spacing: 12,
          children: [
            SliderField(
              label: 'Opacity',
              value: _opacity,
              format: (value) => '${value.round()} %',
              onChanged: (value) => setState(() => _opacity = value),
            ),
            CheckField(
              label: 'Follow the present',
              toggle: true,
              value: _live,
              onChanged: (value) => setState(() => _live = value),
            ),
            CheckField(
              label: 'Verified',
              undecided: true,
              value: _undecided,
              help: 'Yes, no, or not known yet',
              onChanged: (value) => setState(() => _undecided = value),
            ),
          ],
        ),
      ],
    ),
  );
}
