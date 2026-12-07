import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'api/api_client.dart';
import 'auth/auth_repository.dart';

final apiClientProvider = Provider<ApiClient>((ref) => ApiClient());
final authRepositoryProvider = Provider<AuthRepository>(
  (ref) => AuthRepository(ref.watch(apiClientProvider)),
);
final sessionProvider = FutureProvider<Map<String, dynamic>>(
  (ref) => ref.watch(authRepositoryProvider).session(),
);
