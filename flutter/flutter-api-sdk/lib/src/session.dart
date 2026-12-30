import 'dart:async';

import 'client.dart';
import 'exceptions.dart';
import 'sign_in.dart';

/// Keeps the refresh token between two starts of the application, in a safe place.
///
/// If it fails, the user only has to sign in again: an error is never shown.
abstract interface class TokenStore {
  Future<String?> read();

  /// Null to forget it.
  Future<void> write(String? token);
}

/// Forgets everything when the application stops.
class MemoryTokenStore implements TokenStore {
  MemoryTokenStore([this.token]);

  String? token;

  @override
  Future<String?> read() async => token;

  @override
  Future<void> write(String? token) async => this.token = token;
}

enum SessionStatus {
  /// No user. The API may be open, or may not have been asked yet.
  anonymous,

  signedIn,

  /// The API refuses to answer without a user.
  signInNeeded,

  /// The same, for a user who was signed in: the session is too old, or was closed.
  expired,
}

/// The session of a user with the routes of django-rust-auth.
///
/// Give it to an [ApiClient], which then sends the access token. A refresh token works once, and
/// using it twice closes the session, so all requests share the same renewal. For that reason too,
/// a stored token must never be shared by two running applications, such as two tabs.
class ApiSession {
  /// [client] must not have a session itself. [path] is that of the routes.
  ApiSession(
    this._client, {
    TokenStore? store,
    this.path = const ['v1', 'auth'],
    this.margin = const Duration(seconds: 30),
  }) : assert(_client.session == null),
       _store = store ?? MemoryTokenStore();

  final ApiClient _client;
  final TokenStore _store;
  final List<String> path;

  /// An access token is renewed this long before its end.
  final Duration margin;

  String? _access, _refresh;

  /// The clock of the device can change, this one cannot.
  final _age = Stopwatch();
  Duration _life = Duration.zero;

  Future<void>? _renewal;

  final _changes = StreamController<SessionStatus>.broadcast(sync: true);
  SessionStatus _status = SessionStatus.anonymous;

  SessionStatus get status => _status;

  /// The next values of [status].
  Stream<SessionStatus> get changes => _changes.stream;

  /// Takes back the session of the last time, without asking the API yet.
  Future<void> restore() async {
    try {
      _refresh = await _store.read();
    } on Object {
      return;
    }
    if (_refresh != null) _become(SessionStatus.signedIn);
  }

  /// Fails with the code `invalid_credentials`, `second_factor_required` or `too_many_attempts`.
  Future<void> signIn(String username, String password) =>
      _open(['login'], {'username': username, 'password': password});

  /// Creates an account. Fails with the code `username_taken`, `invalid_username`,
  /// `weak_password` or `too_many_attempts`.
  Future<void> signUp(String username, String password) =>
      _open(['signup'], {'username': username, 'password': password});

  /// What the API offers besides a password.
  Future<SignInOptions> options() =>
      _client.get([...path, 'options'], decode: SignInOptions.fromJson);

  /// The page of [provider] to open, and what to keep until the user comes back to
  /// [redirectUri].
  Future<(Uri, PendingSignIn)> leaveFor(
    String provider,
    Uri redirectUri,
  ) async {
    final pending = PendingSignIn.start(provider, redirectUri);
    final page = await _client.post(
      [...path, 'providers', provider, 'authorize'],
      body: {
        'redirect_uri': '$redirectUri',
        'state': pending.state,
        'nonce': pending.nonce,
        'code_challenge': pending.challenge,
      },
      decode: (json) => Uri.parse(json['url']! as String),
    );
    return (page, pending);
  }

  /// Signs in with the [code] that the provider gave. Fails with the code `invalid_code`,
  /// `no_account`, `email_taken`, `second_factor_required` or `too_many_attempts`.
  Future<void> comeBack(PendingSignIn pending, String code) => _open(
    ['providers', pending.provider, 'login'],
    {
      'redirect_uri': '${pending.redirectUri}',
      'nonce': pending.nonce,
      'code': code,
      'code_verifier': pending.verifier,
    },
  );

  /// Asks for a link to sign in or to replace a forgotten password. Succeeds even if no account
  /// has this address. Fails with the code `invalid_email`, `emails_unavailable` or
  /// `too_many_attempts`.
  Future<void> sendLink(LinkKind kind, String email) {
    assert(kind != LinkKind.verifyEmail, 'Use addEmail.');
    return _client.send(
      [...path, 'email-links'],
      body: {'kind': kind.code, 'email': email},
    );
  }

  /// Signs in with a link. Fails with the code `invalid_link` or `second_factor_required`.
  Future<void> signInWithLink(EmailLink link) =>
      _open(['email-links', 'login'], {'token': link.token});

  /// Replaces a forgotten password, then signs in. Fails with the code `invalid_link`,
  /// `weak_password`, after which the link still works, or `second_factor_required`.
  Future<void> resetPassword(EmailLink link, String password) => _open(
    ['email-links', 'password'],
    {'token': link.token, 'new_password': password},
  );

  /// Sends a link to an address that the user wants to add to the account. Fails with the code
  /// `invalid_credentials`, `no_password`, or like [sendLink].
  Future<void> addEmail(String email, String password) async => _client.send(
    [...path, 'email'],
    body: {'email': email, 'current_password': password},
    token: await token(),
  );

  /// Adds the address to the account that asked for the link. Fails with the code `invalid_link`,
  /// `other_account` or `email_taken`.
  Future<void> verifyEmail(EmailLink link) async => _client.send(
    [...path, 'email', 'verify'],
    body: {'token': link.token},
    token: await token(),
  );

  Future<void> _open(List<String> route, Map<String, Object?> body) async {
    final tokens = await _client.post(
      [...path, ...route],
      body: body,
      decode: _Tokens.fromJson,
    );
    await _keep(tokens);
    _become(SessionStatus.signedIn);
  }

  /// Signs out on this device in any case, and on the server if it can be reached.
  Future<void> signOut() async {
    // Its answer holds the only token that still works.
    await _renewal?.then((_) {}, onError: (_) {});
    final token = _refresh;
    await _forget();
    _become(SessionStatus.signInNeeded);
    if (token == null) return;
    try {
      await _client.send([...path, 'logout'], body: {'refresh_token': token});
    } on ApiException {
      // The session ends by itself later.
    }
  }

  /// The access token to send, renewed if it is about to end. Null without a user.
  Future<String?> token() async {
    if (_refresh == null) return null;
    if (_access == null || _age.elapsed >= _life - margin) await _renewOnce();
    return _access;
  }

  /// Called after the API refused [refused]. True if there is now another token to try.
  Future<bool> renew(String? refused) async {
    if (_refresh == null) {
      // Expired in another request: that is more useful to say.
      if (_status == SessionStatus.anonymous) {
        _become(SessionStatus.signInNeeded);
      }
      return false;
    }
    if (_access == refused) await _renewOnce();
    return _access != null && _access != refused;
  }

  Future<void> _renewOnce() =>
      _renewal ??= _renew().whenComplete(() => _renewal = null);

  Future<void> _renew() async {
    try {
      final tokens = await _client.post(
        [...path, 'refresh'],
        body: {'refresh_token': _refresh},
        decode: _Tokens.fromJson,
      );
      await _keep(tokens);
    } on ApiErrorResponse catch (error) {
      switch (error.status) {
        case 401:
          await _forget();
          _become(SessionStatus.expired);
        case 404:
          // This API has no users: go on without one.
          await _forget();
          _become(SessionStatus.anonymous);
        default:
          rethrow;
      }
    }
  }

  Future<void> _keep(_Tokens tokens) async {
    _access = tokens.access;
    _refresh = tokens.refresh;
    _life = tokens.life;
    _age
      ..reset()
      ..start();
    await _write(tokens.refresh);
  }

  Future<void> _forget() async {
    _access = _refresh = null;
    await _write(null);
  }

  Future<void> _write(String? token) async {
    try {
      await _store.write(token);
    } on Object {
      // The session then lasts until the application stops.
    }
  }

  void _become(SessionStatus status) {
    if (status == _status) return;
    _status = status;
    if (!_changes.isClosed) _changes.add(status);
  }

  void close() {
    _client.close();
    unawaited(_changes.close());
  }
}

class _Tokens {
  _Tokens.fromJson(Map<String, Object?> json)
    : access = json['access_token']! as String,
      refresh = json['refresh_token']! as String,
      life = Duration(seconds: json['expires_in']! as int);

  final String access, refresh;
  final Duration life;
}
