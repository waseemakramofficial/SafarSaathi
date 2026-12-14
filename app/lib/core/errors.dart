/// Maps backend error envelopes (SDD §17.1, §19.2) to plain-language messages (NFR-USA-03).
class ApiException implements Exception {
  ApiException({
    required this.code,
    required this.message,
    this.statusCode,
    Map<String, String>? fieldErrors,
  }) : fieldErrors = fieldErrors ?? const {};

  final String code;
  final String message;
  final int? statusCode;
  final Map<String, String> fieldErrors;

  bool get isNetwork => code == 'NETWORK_ERROR';
  bool get canRetry => isNetwork || (statusCode != null && statusCode! >= 500);

  /// Parses `{"error": {"code", "message", "details": [{"field","message"}]}}`.
  factory ApiException.fromEnvelope(int? statusCode, dynamic body) {
    if (body is Map && body['error'] is Map) {
      final err = body['error'] as Map;
      final code = (err['code'] ?? 'UNKNOWN').toString();
      final fields = <String, String>{};
      final details = err['details'];
      if (details is List) {
        for (final d in details) {
          if (d is Map && d['field'] != null) {
            fields[d['field'].toString()] = (d['message'] ?? '').toString();
          }
        }
      }
      return ApiException(
        code: code,
        message: friendlyMessage(code, (err['message'] ?? '').toString()),
        statusCode: statusCode,
        fieldErrors: fields,
      );
    }
    return ApiException(
      code: statusCode != null && statusCode >= 500 ? 'INTERNAL_ERROR' : 'UNKNOWN',
      message: 'Something went wrong. Please try again.',
      statusCode: statusCode,
    );
  }

  /// [detail] is appended in debug builds only, to show which address failed and why.
  factory ApiException.network({String? detail}) => ApiException(
        code: 'NETWORK_ERROR',
        message: "Can't reach SafarSaathi. Check your internet connection and try again."
            '${detail == null ? '' : '\n\n[debug] $detail'}',
      );

  @override
  String toString() => message;
}

/// Server messages are already user-facing; a few codes get app-specific wording.
String friendlyMessage(String code, String serverMessage) {
  switch (code) {
    case 'TOKEN_EXPIRED':
    case 'TOKEN_INVALID':
      return 'Your session has ended. Please log in again.';
    case 'MAPS_UNAVAILABLE':
      return 'Maps are not responding right now. Please try again in a moment.';
    case 'INTERNAL_ERROR':
      return 'Something went wrong on our side. Please try again.';
    case 'TOO_MANY_REQUESTS':
      return 'Too many attempts. Please wait a few minutes and try again.';
    default:
      return serverMessage.isNotEmpty ? serverMessage : 'Something went wrong. Please try again.';
  }
}
