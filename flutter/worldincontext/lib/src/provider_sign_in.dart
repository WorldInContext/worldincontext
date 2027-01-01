import 'dart:convert';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';

/// Signs in on the page of a provider such as Google, which replaces the application in the
/// browser and then opens it again.
class ProviderSignIn {
  ProviderSignIn({
    required this.session,
    required this.read,
    required this.write,
    required this.open,
  });

  final ApiSession session;

  /// What is kept by this browser. Null to forget it.
  final Future<String?> Function() read;
  final Future<void> Function(String? value) write;

  /// Leaves the application for this page.
  final Future<void> Function(Uri page) open;

  /// Why the last sign-in failed, once the application is open again.
  ApiException? error;

  /// Whether the user gave up on the page of the provider.
  bool wasRefused = false;

  /// The view that the user left to sign in: what was after `#`. Null if nobody comes back.
  Uri? view;

  /// [application] is the address of the application, which the provider must know. Its view is
  /// kept apart, for the way back.
  Future<void> leaveFor(SignInProvider provider, Uri application) async {
    final (page, pending) = await session.leaveFor(
      provider.id,
      application.withoutQuery(),
    );
    await write(
      jsonEncode({...pending.toJson(), 'view': application.fragment}),
    );
    await open(page);
  }

  /// Ends the sign-in if [address] is the one where a provider sends the user back.
  Future<void> comeBack(Uri address) async {
    final answer = address.queryParameters;
    if (!answer.containsKey('state')) return;
    final PendingSignIn pending;
    final Uri? left;
    try {
      final kept = await read();
      if (kept == null) return; // the page was only loaded again
      await write(null);
      final json = jsonDecode(kept) as Map<String, Object?>;
      pending = PendingSignIn.fromJson(json);
      left = Uri.tryParse(json['view'] as String? ?? '');
    } on Object {
      return;
    }
    // Otherwise a link could sign the user in to the account of someone else.
    if (answer['state'] != pending.state) return;
    view = left;
    final code = answer['code'];
    if (code == null) {
      wasRefused = true;
      return;
    }
    try {
      await session.comeBack(pending, code);
    } on ApiException catch (failure) {
      error = failure;
    }
  }
}

extension ApplicationAddress on Uri {
  /// Without `?` nor `#`, which a provider compares too.
  Uri withoutQuery() => Uri(
    scheme: scheme,
    host: host,
    port: hasPort ? port : null,
    path: path.isEmpty ? '/' : path,
  );
}
