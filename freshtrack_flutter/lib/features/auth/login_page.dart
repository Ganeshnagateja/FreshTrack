import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/providers.dart';
import '../../core/theme/app_theme.dart';

class LoginPage extends ConsumerStatefulWidget {
  const LoginPage({super.key});
  @override
  ConsumerState<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends ConsumerState<LoginPage> {
  final username = TextEditingController();
  final password = TextEditingController();
  bool busy = false;
  bool obscure = true;
  String? error;

  @override
  void dispose() {
    username.dispose();
    password.dispose();
    super.dispose();
  }

  Future<void> submit() async {
    if (username.text.trim().isEmpty || password.text.isEmpty) {
      setState(() => error = 'Enter your username and password.');
      return;
    }
    setState(() { busy = true; error = null; });
    try {
      await ref.read(authRepositoryProvider).login(username.text, password.text);
      ref.invalidate(sessionProvider);
      if (mounted) context.go('/');
    } catch (e) {
      if (mounted) setState(() => error = ref.read(apiClientProvider).readableError(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final wide = MediaQuery.sizeOf(context).width > 760;
    return Scaffold(
      body: Row(children: [
        if (wide)
          Expanded(
            child: Container(
              color: AppTheme.forest,
              padding: const EdgeInsets.all(56),
              child: const Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(Icons.eco_rounded, color: AppTheme.lime, size: 54),
                  SizedBox(height: 24),
                  Text('Smarter food systems.\nLess waste. More impact.',
                    style: TextStyle(color: Colors.white, fontSize: 42, height: 1.15, fontWeight: FontWeight.w800)),
                  SizedBox(height: 18),
                  Text('Manage inventory, predict demand and connect surplus food with communities.',
                    style: TextStyle(color: Colors.white70, fontSize: 17, height: 1.5)),
                ],
              ),
            ),
          ),
        Expanded(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 440),
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Card(
                  child: Padding(
                    padding: const EdgeInsets.all(30),
                    child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      const Row(children: [
                        Icon(Icons.eco_rounded, color: AppTheme.emerald, size: 30),
                        SizedBox(width: 10),
                        Text('FRESHTRACK', style: TextStyle(letterSpacing: 2, fontWeight: FontWeight.w900, color: AppTheme.forest)),
                      ]),
                      const SizedBox(height: 28),
                      Text('Welcome back', style: Theme.of(context).textTheme.headlineMedium?.copyWith(fontWeight: FontWeight.w800)),
                      const SizedBox(height: 8),
                      const Text('Sign in to your existing workspace.'),
                      const SizedBox(height: 24),
                      TextField(controller: username, textInputAction: TextInputAction.next,
                        decoration: const InputDecoration(labelText: 'Username', prefixIcon: Icon(Icons.person_outline))),
                      const SizedBox(height: 14),
                      TextField(controller: password, obscureText: obscure,
                        onSubmitted: (_) => submit(),
                        decoration: InputDecoration(labelText: 'Password', prefixIcon: const Icon(Icons.lock_outline),
                          suffixIcon: IconButton(onPressed: () => setState(() => obscure = !obscure),
                            icon: Icon(obscure ? Icons.visibility_outlined : Icons.visibility_off_outlined)))),
                      if (error != null) ...[
                        const SizedBox(height: 14),
                        Text(error!, style: const TextStyle(color: Colors.red)),
                      ],
                      const SizedBox(height: 22),
                      FilledButton(onPressed: busy ? null : submit,
                        child: busy ? const SizedBox(height: 20, width: 20, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                          : const Text('Sign in')),
                      const SizedBox(height: 14),
                      const Text('Use the same credentials as the FreshTrack web application.',
                        textAlign: TextAlign.center, style: TextStyle(color: AppTheme.muted, fontSize: 12)),
                      const SizedBox(height: 12),
                      Wrap(alignment: WrapAlignment.center, children: [
                        TextButton(onPressed: () => context.go('/register/restaurant'), child: const Text('Register restaurant')),
                        TextButton(onPressed: () => context.go('/register/ngo'), child: const Text('Register NGO')),
                      ]),
                    ]),
                  ),
                ),
              ),
            ),
          ),
        ),
      ]),
    );
  }
}
