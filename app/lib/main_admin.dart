import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'admin/admin_app.dart';
import 'core/config.dart';
import 'core/providers.dart';
import 'core/token_storage.dart';

/// Admin dashboard (Flutter Web).
/// Run:  flutter run -d chrome --web-port 5000 -t lib/main_admin.dart
/// Build: flutter build web -t lib/main_admin.dart --dart-define=API_BASE_URL=https://api.example.com/api/v1
void main() {
  runApp(ProviderScope(
    overrides: [
      apiBaseUrlProvider.overrideWithValue(AppConfig.adminApiBaseUrl),
      // Tokens in memory only on the web (SDD §18.1); reloading the page asks for login again.
      tokenStorageProvider.overrideWithValue(MemoryTokenStorage()),
    ],
    child: const AdminApp(),
  ));
}
