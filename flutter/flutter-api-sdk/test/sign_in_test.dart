import 'dart:convert';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:test/test.dart';

void main() {
  test('survives while the user is away', () {
    final page = Uri.parse('http://localhost:8090/');
    final pending = PendingSignIn.start('google', page);
    final kept = PendingSignIn.fromJson(
      jsonDecode(jsonEncode(pending)) as Map<String, Object?>,
    );
    expect(kept.toJson(), pending.toJson());
    expect(kept.redirectUri, page);
    expect({kept.state, kept.nonce, kept.verifier}, hasLength(3));
    // RFC 7636 wants 43 characters or more.
    expect(kept.verifier, matches(RegExp(r'^[\w-]{43}$')));
    expect(PendingSignIn.start('google', page).state, isNot(kept.state));
  });

  test('the challenge is that of RFC 7636', () {
    final pending = PendingSignIn.fromJson({
      'provider': 'google',
      'redirect_uri': 'http://localhost:8090/',
      'state': '',
      'nonce': '',
      'verifier': 'dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk',
    });
    expect(pending.challenge, 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM');
  });

  test('reads the link of an e-mail', () {
    EmailLink? parse(String address) => EmailLink.parse(Uri.parse(address));
    final link = parse('https://example.org/#reset_password=a-_9')!;
    expect((link.kind, link.token), (LinkKind.resetPassword, 'a-_9'));
    expect(parse('https://example.org/'), isNull);
    expect(parse('https://example.org/#/'), isNull);
    expect(parse('https://example.org/#sign_in='), isNull);
    expect(parse('https://example.org/?sign_in=a'), isNull);
  });
}
