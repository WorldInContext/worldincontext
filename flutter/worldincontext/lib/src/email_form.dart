import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'entrance_page.dart';
import 'languages.dart';
import 'login_screen.dart';

/// Asks for the address to add to the account of [session].
Future<void> showEmailForm(BuildContext context, ApiSession session) =>
    showModal<void>(
      context,
      title: texts.myEmail,
      maxWidth: 420,
      builder: (_) => EmailForm(session: session),
    );

class EmailForm extends StatefulWidget {
  const EmailForm({super.key, required this.session});

  final ApiSession session;

  @override
  State<EmailForm> createState() => _EmailFormState();
}

class _EmailFormState extends State<EmailForm> {
  final _form = FormController(requiredMessage: texts.requiredField);
  bool _sending = false;
  bool _isSent = false;
  String? _error;

  @override
  void dispose() {
    _form.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (_sending || !_form.validate()) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      await widget.session.addEmail(
        _form.value<String>('email')!.trim(),
        _form.value<String>('password')!,
      );
      if (mounted) setState(() => _isSent = true);
    } on ApiException catch (error) {
      if (mounted) {
        setState(
          () => _error = switch (error) {
            ApiErrorResponse(code: 'invalid_credentials') =>
              texts.errorPassword,
            _ => loginError(error),
          },
        );
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) => FormArea(
    controller: _form,
    child: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 16,
      children: _isSent
          ? [
              Notice(
                message: texts.emailToConfirm,
                icon: Icons.mark_email_read_outlined,
              ),
            ]
          : [
              Text(texts.emailUse),
              if (_error case final error?) ErrorNotice(error),
              AccessField(
                'email',
                texts.email,
                autofill: AutofillHints.email,
                autofocus: true,
                onSubmitted: _send,
              ),
              AccessField(
                'password',
                texts.currentPassword,
                autofill: AutofillHints.password,
                onSubmitted: _send,
              ),
              ActionButton(
                label: _sending ? texts.sending : texts.sendMeTheLink,
                size: ControlSize.large,
                onPressed: _sending ? null : _send,
              ),
            ],
    ),
  );
}
