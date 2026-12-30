import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

/// Fields linked to a form, with its checks and an answer from a server.
class FormPanel extends StatefulWidget {
  const FormPanel({super.key});

  @override
  State<FormPanel> createState() => _FormPanelState();
}

class _FormPanelState extends State<FormPanel> {
  final _form = FormController(values: {'format': 'map'});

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
        spacing: 16,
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
          Bound<String>(
            name: 'format',
            label: 'Format',
            builder: (field) => SelectField(
              label: field.label,
              value: field.value,
              error: field.error,
              onChanged: field.change,
              options: const [
                Option('map', 'Map', icon: Icons.map_outlined),
                Option('table', 'Table', icon: Icons.table_rows_outlined),
              ],
            ),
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

  @override
  Widget build(BuildContext context) => Panel(
    title: 'More fields',
    child: Column(
      spacing: 16,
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
      ],
    ),
  );
}
