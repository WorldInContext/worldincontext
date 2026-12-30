import 'dart:async';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';

/// Makes the appearance follow the account that is signed in.
///
/// The device keeps its own copy, which is enough without an account or without a network. The
/// account wins when it already has an appearance; otherwise it takes the one of the device.
class AccountAppearance {
  AccountAppearance(this._session, this._themes) : _shared = _themes.settings {
    _changes = _session.changes.listen(_follow);
    _themes.addListener(_onChanged);
    _follow(_session.status);
  }

  final ApiSession _session;
  final ThemeController _themes;
  late final StreamSubscription<SessionStatus> _changes;

  /// What the account does not need to receive.
  ThemeSettings _shared;

  /// A slider changes the appearance many times: only the last one is sent.
  Timer? _sending;

  void _follow(SessionStatus status) {
    // Never sent to the next account.
    _sending?.cancel();
    if (status == SessionStatus.signedIn) unawaited(_load());
  }

  Future<void> _load() async {
    final before = _themes.settings;
    try {
      final saved = await _session.appearance();
      // The user can have signed out, or chosen something else in the meantime.
      if (_session.status != SessionStatus.signedIn ||
          !identical(_themes.settings, before)) {
        return;
      }
      if (saved != null) {
        _themes.apply(_shared = ThemeSettings.fromJson(saved));
      } else if (_themes.isCustomized ||
          before.themeId != null ||
          before.mode != const ThemeSettings().mode) {
        await _session.saveAppearance(before.toJson());
      }
    } on ApiException {
      // The device keeps its appearance.
    }
  }

  void _onChanged() {
    if (_session.status != SessionStatus.signedIn ||
        identical(_themes.settings, _shared)) {
      return;
    }
    _sending?.cancel();
    _sending = Timer(const Duration(milliseconds: 500), _send);
  }

  Future<void> _send() async {
    try {
      await _session.saveAppearance(_themes.settings.toJson());
    } on ApiException {
      // Sent with the next change.
    }
  }

  void dispose() {
    _sending?.cancel();
    _themes.removeListener(_onChanged);
    unawaited(_changes.cancel());
  }
}
