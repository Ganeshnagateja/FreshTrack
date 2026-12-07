class AppConfig {
  // Override at build time: flutter build web --dart-define=API_BASE_URL=http://localhost:8000
  static const apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://localhost:8000',
  );
}
