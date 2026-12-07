import '../api/api_client.dart';

class AuthRepository {
  AuthRepository(this.api);
  final ApiClient api;

  Future<Map<String, dynamic>> session() async =>
      api.getMap('/api/v1/auth/session/');

  Future<Map<String, dynamic>> login(String username, String password) async {
    return api.post('/api/v1/auth/login/', {
      'username': username.trim(),
      'password': password,
    });
  }

  Future<Map<String, dynamic>> register(String kind, Map<String, dynamic> data) async {
    return api.post('/api/v1/auth/register/$kind/', data);
  }

  Future<void> logout() async {
    await api.post('/api/v1/auth/logout/');
    api.csrfToken = null;
  }
}
