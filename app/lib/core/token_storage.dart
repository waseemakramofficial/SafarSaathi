import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Access token lives in memory only; the refresh token is persisted where allowed
/// (SDD §18.1: platform secure storage on mobile, memory on the web dashboard).
abstract class TokenStorage {
  String? get accessToken;
  Future<String?> readRefreshToken();
  Future<void> save({required String accessToken, required String refreshToken});
  Future<void> clear();
}

class SecureTokenStorage implements TokenStorage {
  static const _refreshKey = 'safarsaathi_refresh_token';
  final FlutterSecureStorage _storage = const FlutterSecureStorage();
  String? _access;

  @override
  String? get accessToken => _access;

  @override
  Future<String?> readRefreshToken() => _storage.read(key: _refreshKey);

  @override
  Future<void> save({required String accessToken, required String refreshToken}) async {
    _access = accessToken;
    await _storage.write(key: _refreshKey, value: refreshToken);
  }

  @override
  Future<void> clear() async {
    _access = null;
    await _storage.delete(key: _refreshKey);
  }
}

class MemoryTokenStorage implements TokenStorage {
  String? _access;
  String? _refresh;

  @override
  String? get accessToken => _access;

  @override
  Future<String?> readRefreshToken() async => _refresh;

  @override
  Future<void> save({required String accessToken, required String refreshToken}) async {
    _access = accessToken;
    _refresh = refreshToken;
  }

  @override
  Future<void> clear() async {
    _access = null;
    _refresh = null;
  }
}
