import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'provider_sign_in.dart';
import 'world_screen.dart';

/// Signs in with an account of the back office, or creates one if the API allows it.
class LoginScreen extends StatefulWidget {
  const LoginScreen({
    super.key,
    required this.themes,
    required this.session,
    this.providers,
  });

  final ThemeController themes;
  final ApiSession session;

  /// Null where only a password can be used.
  final ProviderSignIn? providers;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _form = FormController(requiredMessage: 'Ce champ est obligatoire.');
  final _password = FocusNode();
  bool _sending = false;
  bool _isNew = false;
  String? _error;
  SignInOptions _options = const SignInOptions();

  @override
  void initState() {
    super.initState();
    if (widget.providers case final providers?) {
      _error = switch (providers) {
        ProviderSignIn(:final error?) => loginError(error),
        ProviderSignIn(wasRefused: true) => "La connexion n'a pas abouti.",
        _ => null,
      };
      providers
        ..error = null
        ..wasRefused = false;
    }
    unawaited(_ask());
  }

  Future<void> _ask() async {
    try {
      final options = await widget.session.options();
      if (mounted) setState(() => _options = options);
    } on ApiException {
      // A password is still possible, and sending it will tell what is wrong.
    }
  }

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
      final send = _isNew ? widget.session.signUp : widget.session.signIn;
      await send(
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

  Future<void> _leaveFor(SignInProvider provider) async {
    if (_sending) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      await widget.providers!.leaveFor(provider, Uri.base);
    } on ApiException catch (error) {
      if (mounted) setState(() => _error = loginError(error));
    } finally {
      // The user can also come back with the button of the browser.
      if (mounted) setState(() => _sending = false);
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
                      title: _isNew ? 'Créer un compte' : 'Connexion',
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
                                _isNew
                                    ? AutofillHints.newPassword
                                    : AutofillHints.password,
                                focusNode: _password,
                                secret: true,
                              ),
                              if (_isNew)
                                const Text(
                                  'Au moins 8 caractères, et pas seulement '
                                  "des chiffres. Il n'y a pas encore de "
                                  'mot de passe oublié : gardez-le bien.',
                                ),
                              ActionButton(
                                label: switch ((_sending, _isNew)) {
                                  (true, _) => 'Connexion…',
                                  (_, true) => 'Créer le compte',
                                  _ => 'Se connecter',
                                },
                                size: ControlSize.large,
                                onPressed: _sending ? null : _send,
                              ),
                              if (widget.providers != null)
                                for (final provider in _options.providers)
                                  ActionButton(
                                    label: 'Continuer avec ${provider.name}',
                                    variant: Variant.outlined,
                                    tone: Tone.neutral,
                                    size: ControlSize.large,
                                    onPressed: _sending
                                        ? null
                                        : () => _leaveFor(provider),
                                  ),
                              if (_options.canSignUp)
                                ActionButton(
                                  label: _isNew
                                      ? "J'ai déjà un compte"
                                      : 'Créer un compte',
                                  variant: Variant.plain,
                                  onPressed: _sending
                                      ? null
                                      : () => setState(() {
                                          _isNew = !_isNew;
                                          _error = null;
                                        }),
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
  ApiErrorResponse(code: 'username_taken') => 'Cet identifiant est déjà pris.',
  ApiErrorResponse(code: 'invalid_username') =>
    "L'identifiant ne peut contenir que des lettres, des chiffres "
        'et les signes @ . + - _',
  ApiErrorResponse(code: 'weak_password') =>
    'Choisissez un mot de passe plus difficile à deviner.',
  ApiErrorResponse(code: 'second_factor_required') =>
    'Ce compte utilise la double authentification, '
        "que l'application ne gère pas encore.",
  ApiErrorResponse(code: 'no_account') =>
    "Aucun compte n'est relié à cet utilisateur. "
        "Demandez à l'administrateur.",
  ApiErrorResponse(code: 'email_taken') =>
    'Un autre compte utilise déjà cette adresse. Connectez-vous avec lui.',
  ApiErrorResponse(code: 'provider_failed' || 'provider_unavailable') =>
    'Ce service ne permet pas de se connecter pour le moment.',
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
