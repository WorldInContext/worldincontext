import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'entrance_page.dart';
import 'provider_sign_in.dart';

/// Signs in with an account of the back office, or creates one if the API allows it.
class LoginScreen extends StatefulWidget {
  const LoginScreen({
    super.key,
    required this.themes,
    required this.session,
    this.providers,
    this.isForLink = false,
  });

  final ThemeController themes;
  final ApiSession session;

  /// Null where only a password can be used.
  final ProviderSignIn? providers;

  /// Whether the user has just opened the link that adds an address to an account.
  final bool isForLink;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

enum _Mode {
  password('Connexion', 'Se connecter'),
  signUp('Créer un compte', 'Créer le compte'),
  link('Connexion par e-mail', 'Recevoir un lien'),
  forgotten('Mot de passe oublié', 'Recevoir un lien');

  const _Mode(this.title, this.action);

  final String title, action;

  bool get isEmail => this == link || this == forgotten;
}

class _LoginScreenState extends State<LoginScreen> {
  final _form = FormController(requiredMessage: 'Ce champ est obligatoire.');
  final _password = FocusNode();
  bool _sending = false;
  _Mode _mode = _Mode.password;

  /// Whether the e-mail was asked for.
  bool _isSent = false;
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
      if (_mode.isEmail) {
        await widget.session.sendLink(
          _mode == _Mode.link ? LinkKind.signIn : LinkKind.resetPassword,
          _form.value<String>('email')!.trim(),
        );
        if (mounted) {
          setState(() {
            _sending = false;
            _isSent = true;
          });
        }
        return;
      }
      final send = _mode == _Mode.signUp
          ? widget.session.signUp
          : widget.session.signIn;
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
      if (!_mode.isEmail) _password.requestFocus();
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

  void _become(_Mode mode) => setState(() {
    _mode = mode;
    _isSent = false;
    _error = null;
  });

  @override
  Widget build(BuildContext context) => EntrancePage(
    themes: widget.themes,
    title: _mode.title,
    form: _form,
    children: [
      if (_error case final error?)
        ErrorNotice(error)
      else if (widget.isForLink)
        const Notice(
          message:
              'Connectez-vous avec votre compte pour confirmer votre adresse '
              'e-mail.',
          icon: Icons.info_outline,
        )
      else if (widget.session.status == SessionStatus.expired)
        const Notice(
          message:
              'Votre session est terminée. Reconnectez-vous pour continuer.',
          icon: Icons.info_outline,
        ),
      if (_mode.isEmail) ..._emailFields() else ..._passwordFields(),
      if (!_isSent)
        ActionButton(
          label: switch ((_sending, _mode.isEmail)) {
            (true, true) => 'Envoi…',
            (true, _) => 'Connexion…',
            _ => _mode.action,
          },
          size: ControlSize.large,
          onPressed: _sending ? null : _send,
        ),
      if (_mode.isEmail)
        _change('Revenir au mot de passe', _Mode.password)
      else ...[
        if (_options.hasEmails) ...[
          ActionButton(
            label: 'Recevoir un lien par e-mail',
            variant: Variant.outlined,
            tone: Tone.neutral,
            size: ControlSize.large,
            onPressed: _sending ? null : () => _become(_Mode.link),
          ),
          if (_mode == _Mode.password)
            _change('Mot de passe oublié', _Mode.forgotten),
        ],
        if (widget.providers != null)
          for (final provider in _options.providers)
            ActionButton(
              label: 'Continuer avec ${provider.name}',
              variant: Variant.outlined,
              tone: Tone.neutral,
              size: ControlSize.large,
              onPressed: _sending ? null : () => _leaveFor(provider),
            ),
        if (_mode == _Mode.signUp)
          _change("J'ai déjà un compte", _Mode.password)
        else if (_options.canSignUp)
          _change('Créer un compte', _Mode.signUp),
      ],
    ],
  );

  Widget _change(String label, _Mode mode) => ActionButton(
    label: label,
    variant: Variant.plain,
    onPressed: _sending ? null : () => _become(mode),
  );

  List<Widget> _passwordFields() => [
    AccessField(
      'username',
      'Identifiant',
      autofill: AutofillHints.username,
      autofocus: true,
      onSubmitted: _send,
    ),
    AccessField(
      'password',
      'Mot de passe',
      autofill: _mode == _Mode.signUp
          ? AutofillHints.newPassword
          : AutofillHints.password,
      focusNode: _password,
      onSubmitted: _send,
    ),
    if (_mode == _Mode.signUp) ...[
      const Text('Au moins 8 caractères, et pas seulement des chiffres.'),
      Text(
        _options.hasEmails
            ? 'Ajoutez ensuite votre adresse e-mail : sans elle, un mot de '
                  'passe oublié ne peut pas être remplacé.'
            : 'Un mot de passe oublié ne peut pas être remplacé : gardez-le '
                  'bien.',
      ),
    ],
  ];

  static const _howToOpen =
      'Ouvrez son lien dans les 15 minutes : il fonctionne une seule fois.';

  List<Widget> _emailFields() => _isSent
      ? [
          Semantics(
            liveRegion: true,
            child: Notice(
              message: _mode == _Mode.link && _options.canSignUp
                  ? 'Un message vient de partir. $_howToOpen'
                  : 'Si un compte utilise cette adresse, un message vient de '
                        'partir. $_howToOpen',
              icon: Icons.mark_email_read_outlined,
            ),
          ),
        ]
      : [
          AccessField(
            'email',
            'Adresse e-mail',
            autofill: AutofillHints.email,
            autofocus: true,
            onSubmitted: _send,
          ),
          Text(switch (_mode) {
            _Mode.forgotten =>
              'Le lien reçu permet de choisir un nouveau mot de passe.',
            _ when _options.canSignUp =>
              "Le lien reçu vous connecte. Si vous n'avez pas de compte, il "
                  'en crée un.',
            _ => 'Le lien reçu vous connecte.',
          }),
        ];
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
  ApiErrorResponse(code: 'second_factor_unsupported') =>
    'Ce compte utilise une clé de sécurité, '
        "que l'application ne gère pas encore.",
  ApiErrorResponse(code: 'wrong_code') =>
    'Ce code est faux, ou a déjà servi. Attendez le suivant, puis réessayez.',
  ApiErrorResponse(code: 'invalid_challenge') =>
    'Trop de temps a passé. Recommencez la connexion.',
  ApiErrorResponse(code: 'second_factor_enabled') =>
    'La double authentification est déjà activée sur ce compte.',
  ApiErrorResponse(code: 'sign_in_again') =>
    'Par sécurité, déconnectez-vous et reconnectez-vous, puis recommencez '
        'dans les 10 minutes.',
  ApiErrorResponse(code: 'no_account') =>
    "Aucun compte n'est relié à cet utilisateur. "
        "Demandez à l'administrateur.",
  ApiErrorResponse(code: 'email_taken') =>
    'Un autre compte utilise déjà cette adresse. Connectez-vous avec lui.',
  ApiErrorResponse(code: 'invalid_email') =>
    "Cette adresse e-mail n'est pas valable.",
  ApiErrorResponse(code: 'emails_unavailable') =>
    'Les e-mails ne partent pas pour le moment. Réessayez plus tard.',
  ApiErrorResponse(code: 'invalid_link') =>
    'Ce lien ne fonctionne plus. Demandez-en un autre.',
  ApiErrorResponse(code: 'other_account') =>
    'Ce lien a été demandé par un autre compte. Connectez-vous avec lui.',
  ApiErrorResponse(code: 'no_password') =>
    "Ce compte n'a pas de mot de passe. Choisissez-en un avec « Mot de passe "
        'oublié », sur la page de connexion.',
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
