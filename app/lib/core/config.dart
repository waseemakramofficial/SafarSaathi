/// Build-time configuration. Override with --dart-define, e.g.
///   flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8000/api/v1
class AppConfig {
  /// Android emulator reaches the host machine at 10.0.2.2.
  static const mobileApiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000/api/v1',
  );

  static const adminApiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://localhost:8000/api/v1',
  );

  /// Centre of Islamabad – used when GPS is unavailable or denied (UI-05).
  static const defaultLatitude = 33.6844;
  static const defaultLongitude = 73.0479;

  static const maxImageBytes = 5 * 1024 * 1024; // FR-VER-04
}
