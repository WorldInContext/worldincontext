import 'dart:convert';
import 'dart:math';

import 'package:crypto/crypto.dart';

/// How a user can sign in, besides with a password.
class SignInOptions {
  const SignInOptions({this.canSignUp = false, this.providers = const []});

  SignInOptions.fromJson(Map<String, Object?> json)
    : canSignUp = json['sign_up']! as bool,
      providers = [
        for (final provider in json['providers']! as List<Object?>)
          SignInProvider.fromJson(provider! as Map<String, Object?>),
      ];

  /// Whether anyone can create an account.
  final bool canSignUp;
  final List<SignInProvider> providers;
}

/// A service such as Google.
class SignInProvider {
  SignInProvider.fromJson(Map<String, Object?> json)
    : id = json['id']! as String,
      name = json['name']! as String;

  final String id, name;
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
