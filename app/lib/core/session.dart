import 'package:flutter/foundation.dart';

import 'api_client.dart';
import 'errors.dart';

/// Logged-in user state shared by every screen. `me` is the GET /users/me payload.
class Session extends ChangeNotifier {
  Session(this.api) {
    api.onSessionExpired = _expire;
  }

  final ApiClient api;
  Map<String, dynamic>? me;
  bool restoring = true;

  /// 'rider' or 'driver' – UI mode only; the backend authorises by roles (FR-ROL-03).
  String mode = 'rider';

  bool get isLoggedIn => me != null;
  List<String> get roles => List<String>.from((me?['roles'] as List?) ?? const []);
  bool get isRider => roles.contains('rider');
  bool get isDriver => roles.contains('driver');
  bool get isAdmin => roles.contains('admin');
  String get firstName => ((me?['full_name'] as String?) ?? '').split(' ').first;

  /// On app start: use a stored refresh token, if any, to resume the session.
  Future<void> restore() async {
    try {
      if (await api.refreshTokens()) {
        await reloadMe();
      }
    } on ApiException {
      me = null;
    } finally {
      restoring = false;
      notifyListeners();
    }
  }

  Future<void> login(String mobile, String password) async {
    final data = await api.post('/auth/login',
        body: {'mobile_number': mobile, 'password': password, 'device_info': 'flutter'}, auth: false);
    await api.saveTokens(Map<String, dynamic>.from(data as Map));
    await reloadMe();
  }

  Future<void> register({
    required String fullName,
    required String mobile,
    required String password,
    String? email,
  }) async {
    await api.post('/auth/register', auth: false, body: {
      'full_name': fullName,
      'mobile_number': mobile,
      'password': password,
      if (email != null && email.trim().isNotEmpty) 'email': email.trim(),
    });
    await login(mobile, password);
  }

  Future<void> reloadMe() async {
    final data = await api.get('/users/me');
    me = Map<String, dynamic>.from(data as Map);
    if (mode == 'driver' && !isDriver) mode = 'rider';
    notifyListeners();
  }

  void switchMode(String newMode) {
    if (newMode == 'driver' && !isDriver) return;
    mode = newMode;
    notifyListeners();
  }

  Future<void> logout() async {
    final refresh = await api.tokens.readRefreshToken();
    if (refresh != null) {
      try {
        await api.post('/auth/logout', body: {'refresh_token': refresh});
      } on ApiException {
        // logging out locally is what matters
      }
    }
    await api.tokens.clear();
    me = null;
    mode = 'rider';
    notifyListeners();
  }

  void _expire() {
    if (me == null) return;
    me = null;
    notifyListeners();
  }
}
