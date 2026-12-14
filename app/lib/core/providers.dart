import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'api_client.dart';
import 'session.dart';
import 'token_storage.dart';

/// Overridden in main.dart (mobile) and main_admin.dart (web).
final apiBaseUrlProvider = Provider<String>((ref) => throw UnimplementedError('apiBaseUrlProvider'));
final tokenStorageProvider = Provider<TokenStorage>((ref) => throw UnimplementedError('tokenStorageProvider'));

final apiClientProvider = Provider<ApiClient>(
  (ref) => ApiClient(baseUrl: ref.watch(apiBaseUrlProvider), tokens: ref.watch(tokenStorageProvider)),
);

final sessionProvider = ChangeNotifierProvider<Session>((ref) => Session(ref.watch(apiClientProvider)));
