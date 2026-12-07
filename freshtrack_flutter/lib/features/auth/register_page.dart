import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/providers.dart';
import '../../core/theme/app_theme.dart';

class RegisterPage extends ConsumerStatefulWidget {
  const RegisterPage({super.key, required this.kind});
  final String kind;
  @override
  ConsumerState<RegisterPage> createState() => _RegisterPageState();
}

class _RegisterPageState extends ConsumerState<RegisterPage> {
  final fields = <String, TextEditingController>{
    for (final key in ['username','first_name','email','organization_name','address','city','state','postal_code','contact_phone','latitude','longitude','password1','password2'])
      key: TextEditingController(),
  };
  bool busy = false;
  bool hidePassword = true;
  String? error;

  @override
  void dispose() {
    for (final controller in fields.values) { controller.dispose(); }
    super.dispose();
  }

  Future<void> submit() async {
    setState(() { busy = true; error = null; });
    try {
      final data = <String, dynamic>{};
      for (final entry in fields.entries) {
        final value = entry.value.text.trim();
        if (value.isNotEmpty) data[entry.key] = value;
      }
      await ref.read(authRepositoryProvider).register(widget.kind, data);
      ref.invalidate(sessionProvider);
      if (mounted) context.go('/');
    } catch (e) {
      if (mounted) setState(() => error = ref.read(apiClientProvider).readableError(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget field(String key, String label, {bool password = false, TextInputType? keyboard}) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: TextField(
        controller: fields[key],
        obscureText: password && hidePassword,
        keyboardType: keyboard,
        decoration: InputDecoration(
          labelText: label,
          suffixIcon: password ? IconButton(
            onPressed: () => setState(() => hidePassword = !hidePassword),
            icon: Icon(hidePassword ? Icons.visibility_outlined : Icons.visibility_off_outlined),
          ) : null,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final ngo = widget.kind == 'ngo';
    return Scaffold(
      appBar: AppBar(title: const Text('Create workspace'), leading: IconButton(
        onPressed: () => context.go('/login'), icon: const Icon(Icons.arrow_back))),
      body: Center(child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 620),
        child: Card(margin: const EdgeInsets.all(20), child: Padding(
          padding: const EdgeInsets.all(24),
          child: ListView(shrinkWrap: true, children: [
            const Icon(Icons.eco, size: 40, color: AppTheme.emerald),
            const SizedBox(height: 10),
            Text(ngo ? 'Register an NGO workspace' : 'Register a restaurant workspace',
              style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800)),
            const SizedBox(height: 8),
            const Text('Your account will connect to the same FreshTrack platform and PostgreSQL database.'),
            const SizedBox(height: 22),
            field('organization_name', ngo ? 'NGO / community kitchen name' : 'Restaurant / business name'),
            field('first_name', 'Your name'),
            field('username', 'Username'),
            field('email', 'Email address', keyboard: TextInputType.emailAddress),
            field('password1', 'Password (at least 8 characters)', password: true),
            field('password2', 'Confirm password', password: true),
            const Divider(height: 26),
            Text('Workspace location (optional)', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 12),
            field('address', 'Address'),
            field('city', 'City'),
            field('state', 'State'),
            field('postal_code', 'Postal code'),
            field('contact_phone', 'Contact phone', keyboard: TextInputType.phone),
            field('latitude', 'Latitude (optional)', keyboard: const TextInputType.numberWithOptions(decimal: true, signed: true)),
            field('longitude', 'Longitude (optional)', keyboard: const TextInputType.numberWithOptions(decimal: true, signed: true)),
            if (error != null) Padding(padding: const EdgeInsets.only(bottom: 12),
              child: Text(error!, style: const TextStyle(color: Colors.red))),
            FilledButton(onPressed: busy ? null : submit,
              child: busy ? const SizedBox(height: 20, width: 20, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                : const Text('Create account')),
            TextButton(onPressed: () => context.go('/login'), child: const Text('Already registered? Sign in')),
          ]),
        )),
      )),
    );
  }
}
