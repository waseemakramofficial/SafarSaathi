import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import 'errors.dart';
import 'token_storage.dart';

/// The only way the apps talk to the backend (SDD §14.2). Attaches the access token and,
/// on a 401, refreshes once and retries (WF-01 step 5). Concurrent 401s share one refresh.
class ApiClient {
  ApiClient({required String baseUrl, required this.tokens})
      : _dio = Dio(BaseOptions(
          baseUrl: baseUrl,
          connectTimeout: const Duration(seconds: 10),
          receiveTimeout: const Duration(seconds: 30),
          sendTimeout: const Duration(seconds: 60),
          headers: {'Accept': 'application/json'},
        )),
        _refreshDio = Dio(BaseOptions(
          baseUrl: baseUrl,
          connectTimeout: const Duration(seconds: 10),
          receiveTimeout: const Duration(seconds: 20),
        )) {
    _dio.interceptors.add(InterceptorsWrapper(onRequest: (options, handler) {
      final token = tokens.accessToken;
      if (token != null && options.extra['skipAuth'] != true) {
        options.headers['Authorization'] = 'Bearer $token';
      }
      handler.next(options);
    }));
  }

  final Dio _dio;
  final Dio _refreshDio;
  final TokenStorage tokens;

  /// Called when the refresh token is no longer usable – the app returns to login.
  void Function()? onSessionExpired;
  Completer<bool>? _refreshing;

  // ------------------------------------------------------------------ public helpers
  /// Returns the `data` member of the success envelope.
  Future<dynamic> get(String path, {Map<String, dynamic>? query}) =>
      _send(() => _dio.get(path, queryParameters: query));

  /// Returns the whole success envelope (`data` + `meta`) – for paginated lists.
  Future<Map<String, dynamic>> getPage(String path, {Map<String, dynamic>? query}) async {
    final body = await _send(() => _dio.get(path, queryParameters: query), unwrap: false);
    return Map<String, dynamic>.from(body as Map);
  }

  Future<dynamic> post(String path, {Object? body, bool auth = true}) => _send(
      () => _dio.post(path, data: body ?? const <String, dynamic>{}, options: Options(extra: {'skipAuth': !auth})),
      retry: auth);

  Future<dynamic> patch(String path, {Object? body}) => _send(() => _dio.patch(path, data: body));

  Future<dynamic> put(String path, {Object? body}) =>
      _send(() => _dio.put(path, data: body ?? const <String, dynamic>{}));

  Future<dynamic> delete(String path) => _send(() => _dio.delete(path));

  Future<dynamic> putMultipart(String path, FormData Function() build) => _send(() => _dio.put(path, data: build()));

  /// Multipart upload. [build] is called again for the retry because a FormData can be
  /// sent only once.
  Future<dynamic> postMultipart(String path, FormData Function() build) =>
      _send(() => _dio.post(path, data: build()));

  // ------------------------------------------------------------------ auth helpers
  Future<void> saveTokens(Map<String, dynamic> data) => tokens.save(
        accessToken: data['access_token'] as String,
        refreshToken: data['refresh_token'] as String,
      );

  /// Uses the stored refresh token to obtain a new pair. Returns false if not possible.
  Future<bool> refreshTokens() async {
    final pending = _refreshing;
    if (pending != null) return pending.future;
    final completer = Completer<bool>();
    _refreshing = completer;
    try {
      final refresh = await tokens.readRefreshToken();
      if (refresh == null) {
        completer.complete(false);
      } else {
        final r = await _refreshDio.post('/auth/refresh', data: {'refresh_token': refresh});
        await saveTokens(Map<String, dynamic>.from(r.data['data'] as Map));
        completer.complete(true);
      }
    } on DioException catch (e) {
      // Network trouble is not a logout; a 401/403 from refresh is.
      final status = e.response?.statusCode;
      if (status == 401 || status == 403) await tokens.clear();
      completer.complete(false);
    } catch (_) {
      completer.complete(false);
    } finally {
      _refreshing = null;
    }
    return completer.future;
  }

  // ------------------------------------------------------------------ core
  Future<dynamic> _send(Future<Response<dynamic>> Function() call, {bool retry = true, bool unwrap = true}) async {
    try {
      final response = await call();
      final body = response.data;
      if (!unwrap) return body;
      return body is Map ? body['data'] : body;
    } on DioException catch (e) {
      // A 401 with a credentials code (e.g. wrong current password) is not an expired session.
      final data = e.response?.data;
      final code = data is Map && data['error'] is Map ? (data['error'] as Map)['code'] : null;
      if (e.response?.statusCode == 401 && retry && code != 'AUTH_INVALID_CREDENTIALS') {
        if (await refreshTokens()) {
          return _send(call, retry: false, unwrap: unwrap);
        }
        onSessionExpired?.call();
      }
      throw _toApiException(e);
    }
  }

  ApiException _toApiException(DioException e) {
    final response = e.response;
    if (response == null) {
      return ApiException.network(
        detail: kDebugMode ? '${e.type.name} – ${e.requestOptions.uri}\n${e.error ?? e.message ?? ''}' : null,
      );
    }
    return ApiException.fromEnvelope(response.statusCode, response.data);
  }
}
