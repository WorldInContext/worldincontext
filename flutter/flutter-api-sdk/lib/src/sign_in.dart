import 'dart:convert';
import 'dart:math';

import 'package:crypto/crypto.dart';

/// How a user can sign in, besides with a password.
class SignInOptions {
  const SignInOptions({
    this.canSignUp = false,
    this.hasEmails = false,
    this.providers = const [],
  });

  SignInOptions.fromJson(Map<String, Object?> json)
    : canSignUp = json['sign_up']! as bool,
      hasEmails = json['emails']! as bool,
      providers = [
        for (final provider in json['providers']! as List<Object?>)
          SignInProvider.fromJson(provider! as Map<String, Object?>),
      ];

  /// Whether anyone can create an account.
  final bool canSignUp;

  /// Whether links can be sent by e-mail.
  final bool hasEmails;
  final List<SignInProvider> providers;
}

/// A service such as Google.
class SignInProvider {
  SignInProvider.fromJson(Map<String, Object?> json)
    : id = json['id']! as String,
      name = json['name']! as String;

  final String id, name;
}

/// What the reader of an e-mail can do with its link.
enum LinkKind {
  signIn('sign_in'),
  resetPassword('reset_password'),
  verifyEmail('verify_email');

  const LinkKind(this.code);

  final String code;
}

/// A link received by e-mail, which works once.
class EmailLink {
  const EmailLink(this.kind, this.token);

  /// From the address that opened the application, such as `https://example.org/#sign_in=…`. Null
  /// if it is not one of these links.
  static EmailLink? parse(Uri address) {
    for (final kind in LinkKind.values) {
      final start = '${kind.code}=';
      if (address.fragment.startsWith(start) &&
          address.fragment.length > start.length) {
        return EmailLink(kind, address.fragment.substring(start.length));
      }
    }
    return null;
  }

  final LinkKind kind;
  final String token;
}

/// The code asked for after the password, if the account has chosen it.
class SecondFactor {
  SecondFactor.fromJson(Map<String, Object?> json)
    : isEnabled = json['enabled']! as bool,
      recoveryCodesLeft = json['recovery_codes_left']! as int,
      hasPassword = json['has_password']! as bool;

  final bool isEnabled;
  final int recoveryCodesLeft;

  /// Whether activating it asks for the password.
  final bool hasPassword;
}

/// What an application such as Google Authenticator needs to give codes.
class SecondFactorSetup {
  SecondFactorSetup.fromJson(Map<String, Object?> json)
    : secret = json['secret']! as String,
      url = json['url']! as String;

  /// To type in the application, if it cannot read the QR code.
  final String secret;

  /// To show as a QR code, or to open on the device of the application.
  final String url;
}

/// What a device keeps while its user is on the page of a provider. It proves, on the way back,
/// that the sign-in started here: use it once, then forget it.
class PendingSignIn {
  PendingSignIn.start(this.provider, this.redirectUri)
    : state = _random(),
      nonce = _random(),
      verifier = _random();

  PendingSignIn.fromJson(Map<String, Object?> json)
    : provider = json['provider']! as String,
      redirectUri = Uri.parse(json['redirect_uri']! as String),
      state = json['state']! as String,
      nonce = json['nonce']! as String,
      verifier = json['verifier']! as String;

  final String provider;
  final Uri redirectUri;
  final String state, nonce, verifier;

  /// To send first; [verifier] is only sent at the end (RFC 7636).
  String get challenge => _encode(sha256.convert(ascii.encode(verifier)).bytes);

  Map<String, Object?> toJson() => {
    'provider': provider,
    'redirect_uri': '$redirectUri',
    'state': state,
    'nonce': nonce,
    'verifier': verifier,
  };

  static String _random() {
    final random = Random.secure();
    return _encode(List.generate(32, (_) => random.nextInt(256)));
  }

  static String _encode(List<int> bytes) =>
      base64Url.encode(bytes).replaceAll('=', '');
}
