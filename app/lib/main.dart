import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'core/config.dart';
import 'core/providers.dart';
import 'core/token_storage.dart';
import 'features/home/home_shell.dart';
import 'shared/widgets.dart';

/// Android app: rider and driver modes in one codebase (SDD §1.4, UI-02).
/// Run:  flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(ProviderScope(
    overrides: [
      apiBaseUrlProvider.overrideWithValue(AppConfig.mobileApiBaseUrl),
      tokenStorageProvider.overrideWithValue(SecureTokenStorage()),
    ],
    child: const SafarSaathiApp(),
  ));
}

class SafarSaathiApp extends StatelessWidget {
  const SafarSaathiApp({super.key});

  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'SafarSaathi',
        debugShowCheckedModeBanner: false,
        theme: safarTheme(),
        home: const AuthGate(),
      );
}
