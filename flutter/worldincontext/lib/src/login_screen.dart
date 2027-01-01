import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'entrance_page.dart';
import 'languages.dart';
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
  password,
  signUp,
  link,
  forgotten;

  String get title => switch (this) {
    password => texts.signInTitle,
    signUp => texts.signUpTitle,
    link => texts.signInByEmail,
    forgotten => texts.forgottenPassword,
  };

  String get action => switch (this) {
    password => texts.signIn,
    signUp => texts.signUp,
    link || forgotten => texts.sendMeLink,
  };

  bool get isEmail => this == link || this == forgotten;
}

class _LoginScreenState extends State<LoginScreen> {
  final _form = FormController(requiredMessage: texts.requiredField);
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
        ProviderSignIn(wasRefused: true) => texts.signInFailed,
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
        Notice(message: texts.signInForLink, icon: Icons.info_outline)
      else if (widget.session.status == SessionStatus.expired)
        Notice(message: texts.sessionOver, icon: Icons.info_outline),
      if (_mode.isEmail) ..._emailFields() else ..._passwordFields(),
      if (!_isSent)
        ActionButton(
          label: switch ((_sending, _mode.isEmail)) {
            (true, true) => texts.sending,
            (true, _) => texts.signingIn,
            _ => _mode.action,
          },
          size: ControlSize.large,
          onPressed: _sending ? null : _send,
        ),
      if (_mode.isEmail)
        _change(texts.backToPassword, _Mode.password)
      else ...[
        if (_options.hasEmails) ...[
          ActionButton(
            label: texts.sendMeSignInLink,
            variant: Variant.outlined,
            tone: Tone.neutral,
            size: ControlSize.large,
            onPressed: _sending ? null : () => _become(_Mode.link),
          ),
          if (_mode == _Mode.password)
            _change(texts.forgottenPassword, _Mode.forgotten),
        ],
        if (widget.providers != null)
          for (final provider in _options.providers)
            ActionButton(
              label: texts.continueWith(provider.name),
              variant: Variant.outlined,
              tone: Tone.neutral,
              size: ControlSize.large,
              onPressed: _sending ? null : () => _leaveFor(provider),
            ),
        if (_mode == _Mode.signUp)
          _change(texts.haveAccount, _Mode.password)
        else if (_options.canSignUp)
          _change(texts.signUpTitle, _Mode.signUp),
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
      texts.username,
      autofill: AutofillHints.username,
      autofocus: true,
      onSubmitted: _send,
    ),
    AccessField(
      'password',
      texts.password,
      autofill: _mode == _Mode.signUp
          ? AutofillHints.newPassword
          : AutofillHints.password,
      focusNode: _password,
      onSubmitted: _send,
    ),
    if (_mode == _Mode.signUp) ...[
      Text(texts.passwordRule),
      Text(_options.hasEmails ? texts.addEmailLater : texts.keepPassword),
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
            texts.email,
            autofill: AutofillHints.email,
            autofocus: true,
            onSubmitted: _send,
          ),
          Text(switch (_mode) {
            _Mode.forgotten => texts.linkChoosesPassword,
            _ when _options.canSignUp => texts.linkSignsInOrUp,
            _ => texts.linkSignsIn,
          }),
        ];
}

/// What to tell the user when the sign-in fails.
String loginError(ApiException error) => switch (error) {
  ApiErrorResponse(code: 'invalid_credentials') => texts.errorCredentials,
  ApiErrorResponse(code: 'username_taken') => texts.errorUsernameTaken,
  ApiErrorResponse(code: 'invalid_username') => texts.errorUsername,
  ApiErrorResponse(code: 'weak_password') => texts.errorWeakPassword,
  ApiErrorResponse(code: 'second_factor_unsupported') => texts.errorSecurityKey,
  ApiErrorResponse(code: 'wrong_code') => texts.errorCode,
  ApiErrorResponse(code: 'invalid_challenge') => texts.errorTooSlow,
  ApiErrorResponse(code: 'second_factor_enabled') =>
    texts.errorSecondFactorEnabled,
  ApiErrorResponse(code: 'sign_in_again') => texts.errorSignInAgain,
  ApiErrorResponse(code: 'no_account') => texts.errorNoAccount,
  ApiErrorResponse(code: 'email_taken') => texts.errorEmailTaken,
  ApiErrorResponse(code: 'invalid_email') => texts.errorEmail,
  ApiErrorResponse(code: 'emails_unavailable') => texts.errorEmailsUnavailable,
  ApiErrorResponse(code: 'invalid_link') => texts.errorLink,
  ApiErrorResponse(code: 'other_account') => texts.errorOtherAccount,
  ApiErrorResponse(code: 'no_password') => texts.errorNoPassword,
  ApiErrorResponse(code: 'provider_failed' || 'provider_unavailable') =>
    texts.errorProvider,
  ApiErrorResponse(code: 'too_many_attempts', :final retryAfter) =>
    retryAfter == null
        ? texts.errorTooManyAttempts
        : _tooManyAttempts(retryAfter),
  ApiUnreachable() => texts.errorUnreachable,
  _ => texts.errorSignIn,
};

String _tooManyAttempts(Duration wait) => wait.inSeconds < 60
    ? texts.errorTooManyAttemptsSeconds(wait.inSeconds)
    : texts.errorTooManyAttemptsMinutes((wait.inSeconds / 60).ceil());
