import 'package:dio/dio.dart';
import 'package:dio/browser.dart';
import '../config/app_config.dart';

class ApiClient {
  ApiClient() : dio = Dio(BaseOptions(
    baseUrl: AppConfig.apiBaseUrl,
    connectTimeout: const Duration(seconds: 15),
    receiveTimeout: const Duration(seconds: 30),
    sendTimeout: const Duration(seconds: 30),
    headers: {'Accept': 'application/json'},
  )) {
    final adapter = BrowserHttpClientAdapter()..withCredentials = true;
    dio.httpClientAdapter = adapter;
    dio.interceptors.add(InterceptorsWrapper(
      onRequest: (options, handler) {
        if (csrfToken != null && ['POST', 'PATCH', 'PUT', 'DELETE'].contains(options.method.toUpperCase())) {
          options.headers['X-CSRFToken'] = csrfToken;
        }
        handler.next(options);
      },
    ));
  }

  final Dio dio;
  String? csrfToken;

  // Refresh before every unsafe request. Django rotates the CSRF secret
  // during authentication; reusing a token cached before login can cause 403s.
  Future<void> ensureCsrf() async {
    final response = await dio.get('/api/v1/auth/csrf/');
    final data = Map<String, dynamic>.from(response.data as Map);
    final token = data['csrf_token']?.toString();
    if (token == null || token.isEmpty) {
      throw const FormatException('The server did not return a CSRF token.');
    }
    csrfToken = token;
  }

  Future<Map<String, dynamic>> getMap(String path, {Map<String, dynamic>? query}) async {
    final response = await dio.get(path, queryParameters: query);
    return Map<String, dynamic>.from(response.data as Map);
  }

  Future<List<dynamic>> getList(String path, {Map<String, dynamic>? query}) async {
    final response = await dio.get(path, queryParameters: query);
    final data = response.data;
    if (data is List) return data;
    if (data is Map && data['results'] is List) return data['results'] as List;
    throw const FormatException('Unexpected list response from server.');
  }

  Future<Map<String, dynamic>> post(String path, [Map<String, dynamic>? data]) async {
    await ensureCsrf();
    final response = await dio.post(path, data: data ?? <String, dynamic>{});
    if (response.data is Map) return Map<String, dynamic>.from(response.data as Map);
    return {'data': response.data};
  }

  Future<Map<String, dynamic>> patch(String path, Map<String, dynamic> data) async {
    await ensureCsrf();
    final response = await dio.patch(path, data: data);
    return Map<String, dynamic>.from(response.data as Map);
  }

  Future<void> delete(String path) async {
    await ensureCsrf();
    await dio.delete(path);
  }

  String readableError(Object error) {
    if (error is DioException) {
      final data = error.response?.data;
      if (data is Map && data['error'] != null) return data['error'].toString();
      if (error.response?.statusCode == 401) return 'Your session has expired. Please sign in again.';
      if (error.response?.statusCode == 403) return 'You do not have permission to perform this action.';
      if (error.type == DioExceptionType.connectionTimeout ||
          error.type == DioExceptionType.connectionError) {
        return 'Cannot connect to FreshTrack. Check the API URL and make sure the Django server is running.';
      }
      return 'Request failed (${error.response?.statusCode ?? 'network'}). Please try again.';
    }
    return error.toString();
  }
}
