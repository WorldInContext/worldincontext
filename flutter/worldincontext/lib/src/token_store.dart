import 'package:flutter/foundation.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// The keychain of the system. On the web, only the memory of the page: a browser has no place
/// that its scripts cannot read, and two tabs with the same token would close the session.
TokenStore deviceTokenStore() =>
    kIsWeb ? MemoryTokenStore() : const _KeychainStore();

class _KeychainStore implements TokenStore {
  const _KeychainStore();

  static const _key = 'refresh_token';
  static const _storage = FlutterSecureStorage(
    // The other keychain of macOS only works in an application signed with a profile.
    mOptions: MacOsOptions(usesDataProtectionKeychain: false),
  );

  @override
  Future<String?> read() => _storage.read(key: _key);

  @override
  Future<void> write(String? token) => token == null
      ? _storage.delete(key: _key)
      : _storage.write(key: _key, value: token);
}
