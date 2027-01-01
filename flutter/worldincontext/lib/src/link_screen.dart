import 'package:flutter/services.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'entrance_page.dart';
import 'languages.dart';
import 'login_screen.dart';

/// What a link received by e-mail does.
///
/// It waits for a button: some mailboxes open the links to check them, which must not use them.
class LinkScreen extends StatefulWidget {
  const LinkScreen({
    super.key,
    required this.themes,
    required this.session,
    required this.link,
    required this.onDone,
  });

  final ThemeController themes;
  final ApiSession session;
  final EmailLink link;

  /// Forgets the link.
  final VoidCallback onDone;

  @override
  State<LinkScreen> createState() => _LinkScreenState();
}

class _LinkScreenState extends State<LinkScreen> {
  final _form = FormController(requiredMessage: texts.requiredField);
  bool _sending = false;
  bool _isOver = false;
  String? _error;

  LinkKind get _kind => widget.link.kind;

  @override
  void dispose() {
    _form.dispose();
    super.dispose();
  }

  Future<void> _use() async {
    if (_sending || !_form.validate()) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    final ApiSession session = widget.session;
    try {
      switch (_kind) {
        case LinkKind.signIn:
          await session.signInWithLink(widget.link);
        case LinkKind.resetPassword:
          await session.resetPassword(
            widget.link,
            _form.value<String>('password')!,
          );
          TextInput.finishAutofillContext();
        case LinkKind.verifyEmail:
          await session.verifyEmail(widget.link);
          if (mounted) setState(() => _isOver = true);
          return;
      }
      if (mounted) widget.onDone();
    } on ApiException catch (error) {
      if (mounted) setState(() => _error = loginError(error));
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final (title, action) = switch (_kind) {
      LinkKind.signIn => (texts.signInTitle, texts.linkSignIn),
      LinkKind.resetPassword => (texts.newPassword, texts.save),
      LinkKind.verifyEmail => (texts.email, texts.linkEmail),
    };
    return EntrancePage(
      themes: widget.themes,
      title: title,
      form: _form,
      children: [
        if (_error case final error?) ErrorNotice(error),
        if (_isOver)
          Notice(
            message: texts.emailLinked,
            icon: Icons.check,
            tone: Tone.success,
          )
        else ...[
          if (_kind == LinkKind.resetPassword) ...[
            AccessField(
              'password',
              texts.newPassword,
              autofill: AutofillHints.newPassword,
              autofocus: true,
              onSubmitted: _use,
            ),
            Text(texts.passwordRuleAndDevices),
          ],
          ActionButton(
            label: _sending ? texts.oneMoment : action,
            size: ControlSize.large,
            onPressed: _sending ? null : _use,
          ),
        ],
        ActionButton(
          label: _isOver ? texts.continueOn : texts.ignoreLink,
          variant: _isOver ? Variant.filled : Variant.plain,
          onPressed: _sending ? null : widget.onDone,
        ),
      ],
    );
  }
}
