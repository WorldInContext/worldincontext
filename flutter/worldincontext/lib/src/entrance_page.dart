import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'languages.dart';
import 'world_screen.dart';

/// A small form in the middle of the screen, for what comes before the map.
class EntrancePage extends StatelessWidget {
  const EntrancePage({
    super.key,
    required this.themes,
    required this.title,
    required this.form,
    required this.children,
  });

  final ThemeController themes;
  final String title;
  final FormController form;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: Column(
        children: [
          AppHeader(themes: themes),
          Expanded(
            child: Center(
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 400),
                  child: Panel(
                    title: title,
                    child: AutofillGroup(
                      child: FormArea(
                        controller: form,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          spacing: 16,
                          children: children,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    ),
  );
}

/// Why it failed, also read aloud.
class ErrorNotice extends StatelessWidget {
  const ErrorNotice(this.message, {super.key});

  final String message;

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    child: Notice(
      message: message,
      icon: Icons.error_outline,
      tone: Tone.danger,
    ),
  );
}

/// A required text of the [FormArea] above.
class AccessField extends StatelessWidget {
  const AccessField(
    this.name,
    this.label, {
    super.key,
    required this.autofill,
    required this.onSubmitted,
    this.autofocus = false,
    this.focusNode,
  });

  /// The name `password` also hides the text, and `email` and `code` choose the keyboard.
  final String name;
  final String label, autofill;
  final VoidCallback onSubmitted;
  final bool autofocus;
  final FocusNode? focusNode;

  @override
  Widget build(BuildContext context) => Bound<String>(
    name: name,
    label: label,
    required: true,
    builder: (field) => InputField(
      label: field.label,
      value: field.value,
      error: field.error,
      secret: name == 'password',
      revealLabel: texts.showPassword,
      autofocus: autofocus,
      focusNode: focusNode,
      autofillHints: [autofill],
      keyboardType: switch (name) {
        'email' => TextInputType.emailAddress,
        'code' => TextInputType.number,
        _ => null,
      },
      onChanged: field.change,
      onSubmitted: (_) => onSubmitted(),
    ),
  );
}
