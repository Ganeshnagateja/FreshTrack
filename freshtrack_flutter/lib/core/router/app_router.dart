import 'package:go_router/go_router.dart';
import '../../features/auth/login_page.dart';
import '../../features/auth/register_page.dart';
import '../../features/dashboard/dashboard_page.dart';

final appRouter = GoRouter(
  initialLocation: '/login',
  routes: [
    GoRoute(path: '/login', builder: (context, state) => const LoginPage()),
    GoRoute(path: '/register/:kind', builder: (context, state) =>
      RegisterPage(kind: state.pathParameters['kind'] ?? 'restaurant')),
    GoRoute(path: '/', builder: (context, state) => const DashboardPage()),
  ],
);
