import 'package:flutter/services.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'world_screen.dart';

/// Signs in with an account of the back office.
class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.themes, required this.session});

  final ThemeController themes;
  final ApiSession session;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _form = FormController(requiredMessage: 'Ce champ est obligatoire.');
  final _password = FocusNode();
  bool _sending = false;
  String? _error;

  @override
  void dispose() {
    _form.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (_sending || !_form.validate()) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      await widget.session.signIn(
        _form.value<String>('username')!.trim(),
        _form.value<String>('password')!,
      );
      // Lets the system offer to save the password.
      TextInput.finishAutofillContext();
    } on ApiException catch (error) {
      if (!mounted) return;
      _form.change('password', null);
      setState(() {
        _sending = false;
        _error = loginError(error);
      });
      _password.requestFocus();
    }
  }

  @override
  Widget build(BuildContext context) {
    final expired = widget.session.status == SessionStatus.expired;
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            AppHeader(themes: widget.themes),
            Expanded(
              child: Center(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 400),
                    child: Panel(
                      title: 'Connexion',
                      child: AutofillGroup(
                        child: FormArea(
                          controller: _form,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            spacing: 16,
                            children: [
                              if (_error case final error?)
                                Semantics(
                                  liveRegion: true,
                                  child: Notice(
                                    message: error,
                                    icon: Icons.error_outline,
                                    tone: Tone.danger,
                                  ),
                                )
                              else if (expired)
                                const Notice(
                                  message:
                                      'Votre session est terminée. '
                                      'Reconnectez-vous pour continuer.',
                                  icon: Icons.info_outline,
                                ),
                              _field(
                                'username',
                                'Identifiant',
                                AutofillHints.username,
                                autofocus: true,
                              ),
                              _field(
                                'password',
                                'Mot de passe',
                                AutofillHints.password,
                                focusNode: _password,
                                secret: true,
                              ),
                              ActionButton(
                                label: _sending ? 'Connexion…' : 'Se connecter',
                                size: ControlSize.large,
                                onPressed: _sending ? null : _send,
                              ),
                            ],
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

  Widget _field(
    String name,
    String label,
    String autofill, {
    bool secret = false,
    bool autofocus = false,
    FocusNode? focusNode,
  }) => Bound<String>(
    name: name,
    label: label,
    required: true,
    builder: (field) => InputField(
      label: field.label,
      value: field.value,
      error: field.error,
      secret: secret,
      revealLabel: 'Afficher',
      autofocus: autofocus,
      focusNode: focusNode,
      autofillHints: [autofill],
      onChanged: field.change,
      onSubmitted: (_) => _send(),
    ),
  );
}

/// What to tell the user when the sign-in fails.
String loginError(ApiException error) => switch (error) {
  ApiErrorResponse(code: 'invalid_credentials') =>
    'Identifiant ou mot de passe incorrect.',
  ApiErrorResponse(code: 'too_many_attempts', :final retryAfter) =>
    retryAfter == null
        ? "Trop d'essais. Réessayez plus tard."
        : "Trop d'essais. Réessayez dans ${_wait(retryAfter)}.",
  ApiUnreachable() =>
    'Le serveur ne répond pas. Vérifiez la connexion, puis réessayez.',
  _ => "La connexion n'a pas fonctionné. Réessayez plus tard.",
};

String _wait(Duration time) {
  if (time.inSeconds < 60) return '${time.inSeconds} s';
  return '${(time.inSeconds / 60).ceil()} min';
}
