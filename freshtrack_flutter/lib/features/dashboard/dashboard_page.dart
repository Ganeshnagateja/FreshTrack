import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:fl_chart/fl_chart.dart';
import '../../core/providers.dart';
import '../../core/theme/app_theme.dart';

class DashboardPage extends ConsumerWidget {
  const DashboardPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final session = ref.watch(sessionProvider);
    return session.when(
      loading: () => const Scaffold(body: Center(child: CircularProgressIndicator())),
      error: (e, _) => Scaffold(body: Center(child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 480),
        child: Padding(padding: const EdgeInsets.all(24), child: Column(
          mainAxisSize: MainAxisSize.min, children: [
            const Icon(Icons.lock_outline, size: 48, color: AppTheme.muted),
            const SizedBox(height: 16),
            const Text('Your FreshTrack session could not be loaded.', textAlign: TextAlign.center),
            const SizedBox(height: 8),
            Text(ref.read(apiClientProvider).readableError(e), textAlign: TextAlign.center),
            const SizedBox(height: 16),
            FilledButton(onPressed: () => ref.invalidate(sessionProvider), child: const Text('Retry')),
            TextButton(onPressed: () => context.go('/login'), child: const Text('Back to sign in')),
          ],
        )),
      ))),
      data: (data) {
        final user = Map<String, dynamic>.from(data['user'] as Map? ?? {});
        return _HomeShell(user: user);
      },
    );
  }
}

class _HomeShell extends ConsumerStatefulWidget {
  const _HomeShell({required this.user});
  final Map<String, dynamic> user;
  @override
  ConsumerState<_HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends ConsumerState<_HomeShell> {
  int selected = 0;

  List<_NavItem> get items {
    final role = widget.user['role']?.toString() ?? 'unassigned';
    if (role == 'restaurant') {
      return const [
        _NavItem('Overview', Icons.space_dashboard_outlined, 'overview'),
        _NavItem('Inventory', Icons.inventory_2_outlined, 'inventory'),
        _NavItem('Categories', Icons.category_outlined, 'categories'),
        _NavItem('Alerts', Icons.notifications_active_outlined, 'alerts'),
        _NavItem('Marketplace', Icons.volunteer_activism_outlined, 'marketplace'),
        _NavItem('Pickups', Icons.calendar_month_outlined, 'pickups'),
        _NavItem('Purchases', Icons.shopping_bag_outlined, 'purchases'),
        _NavItem('Forecasts', Icons.insights_outlined, 'analytics'),
        _NavItem('History', Icons.history_outlined, 'history'),
        _NavItem('Impact', Icons.public_outlined, 'impact'),
        _NavItem('Feedback', Icons.star_outline, 'feedback'),
        _NavItem('Workspace', Icons.business_outlined, 'workspace'),
        _NavItem('Notifications', Icons.notifications_none, 'notifications'),
      ];
    }
    if (role == 'ngo') {
      return const [
        _NavItem('Overview', Icons.space_dashboard_outlined, 'overview'),
        _NavItem('Food offers', Icons.volunteer_activism_outlined, 'marketplace'),
        _NavItem('Categories', Icons.category_outlined, 'categories'),
        _NavItem('Pickup calendar', Icons.calendar_month_outlined, 'pickups'),
        _NavItem('Food needs', Icons.playlist_add_check_outlined, 'needs'),
        _NavItem('Impact', Icons.public_outlined, 'impact'),
        _NavItem('Feedback', Icons.star_outline, 'feedback'),
        _NavItem('Workspace', Icons.business_outlined, 'workspace'),
        _NavItem('Notifications', Icons.notifications_none, 'notifications'),
      ];
    }
    if (role == 'admin') {
      return const [
        _NavItem('Platform overview', Icons.admin_panel_settings_outlined, 'admin'),
        _NavItem('Organizations', Icons.business_outlined, 'adminOrganizations'),
        _NavItem('Feedback moderation', Icons.fact_check_outlined, 'adminFeedback'),
        _NavItem('Impact', Icons.public_outlined, 'impact'),
        _NavItem('Notifications', Icons.notifications_none, 'notifications'),
      ];
    }
    return const [_NavItem('Workspace setup', Icons.business_outlined, 'workspace')];
  }

  @override
  Widget build(BuildContext context) {
    final nav = items;
    if (selected >= nav.length) selected = 0;
    final wide = MediaQuery.sizeOf(context).width >= 900;
    final current = nav[selected];
    final org = widget.user['organization'] as Map? ?? {};
    return Scaffold(
      drawer: wide ? null : Drawer(
        child: SafeArea(child: Column(children: [
          const ListTile(leading: Icon(Icons.eco, color: AppTheme.emerald), title: Text('FreshTrack', style: TextStyle(fontWeight: FontWeight.w800))),
          const Divider(),
          Expanded(child: ListView.builder(
            itemCount: nav.length,
            itemBuilder: (context, index) => ListTile(
              selected: selected == index,
              leading: Icon(nav[index].icon),
              title: Text(nav[index].label),
              onTap: () { setState(() => selected = index); Navigator.pop(context); },
            ),
          )),
          ListTile(leading: const Icon(Icons.logout), title: const Text('Sign out'), onTap: () async {
            try { await ref.read(authRepositoryProvider).logout(); } catch (_) {}
            ref.invalidate(sessionProvider);
            if (context.mounted) context.go('/login');
          }),
        ])),
      ),
      appBar: AppBar(
        title: Row(children: [
          const Icon(Icons.eco_rounded, color: AppTheme.emerald),
          const SizedBox(width: 9),
          const Text('FreshTrack'),
          const SizedBox(width: 14),
          if (wide) Container(width: 1, height: 24, color: Colors.black12),
          if (wide) ...[
            const SizedBox(width: 14),
            Text(current.label, style: const TextStyle(fontSize: 15, color: AppTheme.muted, fontWeight: FontWeight.w500)),
          ],
        ]),
        actions: [
          if (wide && org['name'] != null)
            Center(child: Text('${org['name']}', style: const TextStyle(color: AppTheme.muted, fontSize: 13))),
          const SizedBox(width: 12),
          PopupMenuButton<String>(
            tooltip: 'Account',
            onSelected: (value) async {
              if (value == 'logout') {
                try { await ref.read(authRepositoryProvider).logout(); } catch (_) {}
                ref.invalidate(sessionProvider);
                if (context.mounted) context.go('/login');
              }
            },
            itemBuilder: (_) => [
              PopupMenuItem(enabled: false, child: Text(widget.user['display_name']?.toString() ?? widget.user['username']?.toString() ?? 'Account')),
              const PopupMenuDivider(),
              const PopupMenuItem(value: 'logout', child: Row(children: [Icon(Icons.logout), SizedBox(width: 8), Text('Sign out')])),
            ],
            child: const Padding(padding: EdgeInsets.symmetric(horizontal: 16), child: CircleAvatar(
              radius: 17, backgroundColor: AppTheme.forest, child: Icon(Icons.person, color: Colors.white, size: 18))),
          ),
        ],
      ),
      body: Row(children: [
        if (wide)
          Container(
            width: 232,
            color: Colors.white,
            child: Column(children: [
              const Padding(
                padding: EdgeInsets.fromLTRB(20, 16, 16, 12),
                child: Align(alignment: Alignment.centerLeft,
                  child: Text('WORKSPACE', style: TextStyle(color: AppTheme.muted, fontSize: 11, fontWeight: FontWeight.w800, letterSpacing: 1.1))),
              ),
              Expanded(child: ListView.builder(
                padding: const EdgeInsets.symmetric(horizontal: 10),
                itemCount: nav.length,
                itemBuilder: (context, index) => Padding(
                  padding: const EdgeInsets.only(bottom: 3),
                  child: ListTile(
                    dense: true,
                    selected: selected == index,
                    selectedTileColor: const Color(0xFFE8F3ED),
                    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                    leading: Icon(nav[index].icon, color: selected == index ? AppTheme.emerald : AppTheme.muted),
                    title: Text(nav[index].label, style: TextStyle(
                      fontWeight: selected == index ? FontWeight.w700 : FontWeight.w500,
                      color: selected == index ? AppTheme.forest : AppTheme.ink)),
                    onTap: () => setState(() => selected = index),
                  ),
                ),
              )),
            ]),
          ),
        Expanded(child: FeaturePage(
          key: ValueKey(current.keyName),
          feature: current.keyName,
          role: widget.user['role']?.toString() ?? 'unassigned',
          user: widget.user,
        )),
      ]),
    );
  }
}

class _NavItem {
  const _NavItem(this.label, this.icon, this.keyName);
  final String label;
  final IconData icon;
  final String keyName;
}

class FeaturePage extends ConsumerStatefulWidget {
  const FeaturePage({super.key, required this.feature, required this.role, required this.user});
  final String feature;
  final String role;
  final Map<String, dynamic> user;
  @override
  ConsumerState<FeaturePage> createState() => _FeaturePageState();
}

class _FeaturePageState extends ConsumerState<FeaturePage> {
  bool loading = true;
  bool busy = false;
  String? error;
  dynamic payload;

  String get title {
    const labels = {
      'overview':'Workspace overview', 'inventory':'Inventory management', 'categories':'Food categories', 'alerts':'Expiry & stock alerts',
      'marketplace':'Surplus marketplace', 'pickups':'Pickup calendar', 'purchases':'Purchase commitments',
      'analytics':'Demand forecasts', 'history':'Historical data lab', 'impact':'Impact dashboard',
      'feedback':'Donation feedback', 'needs':'NGO food requirements', 'workspace':'Workspace profile',
      'notifications':'Notifications', 'admin':'Platform administration',
    };
    return labels[widget.feature] ?? 'FreshTrack';
  }

  String get endpoint {
    switch (widget.feature) {
      case 'inventory': return '/api/v1/flutter/inventory/';
      case 'categories': return '/api/v1/flutter/categories/';
      case 'alerts': return '/api/v1/flutter/alerts/';
      case 'marketplace': return '/api/v1/flutter/marketplace/';
      case 'pickups': return '/api/v1/flutter/pickups/';
      case 'purchases': return '/api/v1/flutter/purchases/';
      case 'analytics': return '/api/v1/flutter/analytics/';
      case 'history': return '/api/v1/flutter/historical/';
      case 'impact': return '/api/v1/portal/impact/?days=180';
      case 'feedback': return '/api/v1/flutter/feedback/';
      case 'needs': return '/api/v1/flutter/needs/';
      case 'workspace': return '/api/v1/flutter/workspace/';
      case 'notifications': return '/api/v1/flutter/notifications/';
      case 'admin': return '/api/v1/flutter/admin/';
      case 'adminOrganizations': return '/api/v1/flutter/admin/organizations/';
      case 'adminFeedback': return '/api/v1/flutter/admin/feedback/';
      default: return widget.role == 'ngo' ? '/api/v1/portal/ngo/' : '/api/v1/portal/business/';
    }
  }

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    setState(() { loading = true; error = null; });
    try {
      final api = ref.read(apiClientProvider);
      if (widget.feature == 'impact' || widget.feature == 'overview' || widget.feature == 'workspace' || widget.feature == 'admin') {
        payload = await api.getMap(endpoint);
      } else {
        payload = await api.getList(endpoint);
      }
    } catch (e) {
      error = ref.read(apiClientProvider).readableError(e);
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> act(String path, [Map<String, dynamic>? data]) async {
    setState(() => busy = true);
    try {
      await ref.read(apiClientProvider).post(path, data);
      await load();
      if (mounted) _toast('Updated successfully.');
    } catch (e) {
      if (mounted) _toast(ref.read(apiClientProvider).readableError(e), isError: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void _toast(String message, {bool isError = false}) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(
      content: Text(message), backgroundColor: isError ? Colors.red.shade700 : AppTheme.forest));
  }

  Future<void> createRecord() async {
    final fields = _fieldsFor(widget.feature);
    if (fields.isEmpty) return;
    final result = await _showEntryDialog(title: 'Add ${title.toLowerCase()}', fields: fields);
    if (result == null) return;
    String path = endpoint;
    if (widget.feature == 'inventory') path = '/api/v1/flutter/inventory/';
    if (widget.feature == 'marketplace') path = '/api/v1/flutter/marketplace/new/';
    if (widget.feature == 'needs') path = '/api/v1/flutter/needs/';
    if (widget.feature == 'purchases') path = '/api/v1/flutter/purchases/';
    if (widget.feature == 'history') path = '/api/v1/flutter/historical/';
    if (widget.feature == 'analytics') path = '/api/v1/flutter/analytics/generate/';
    if (widget.feature == 'feedback') path = '/api/v1/flutter/feedback/';
    try {
      setState(() => busy = true);
      if (widget.feature == 'workspace') {
        await ref.read(apiClientProvider).patch(path, result);
      } else {
        await ref.read(apiClientProvider).post(path, result);
      }
      await load();
      if (mounted) _toast('Created successfully.');
    } catch (e) {
      if (mounted) _toast(ref.read(apiClientProvider).readableError(e), isError: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<Map<String, dynamic>?> _showEntryDialog({
    required String title,
    required List<_FieldSpec> fields,
    Map<String, dynamic> initial = const {},
  }) async {
    final dropdownOptions = <String, List<Map<String, dynamic>>>{};
    try {
      final api = ref.read(apiClientProvider);
      final categoryKeys = fields.where((field) => ['category', 'category_id'].contains(field.keyName))
          .map((field) => field.keyName).toList();
      if (categoryKeys.isNotEmpty) {
        final categories = await api.getList('/api/v1/flutter/categories/');
        final options = categories.whereType<Map>().map((row) => <String, dynamic>{
          'value': row['id'], 'label': row['name'],
        }).toList();
        for (final key in categoryKeys) { dropdownOptions[key] = options; }
      }
      if (fields.any((field) => field.keyName == 'item_id')) {
        final inventory = await api.getList('/api/v1/flutter/inventory/');
        dropdownOptions['item_id'] = inventory.whereType<Map>().map((row) => <String, dynamic>{
          'value': row['id'],
          'label': '${row['name']}  ·  ${row['quantity']} ${row['unit']}',
        }).toList();
      }
      if (fields.any((field) => field.keyName == 'listing_id')) {
        final listings = await api.getList('/api/v1/flutter/marketplace/');
        dropdownOptions['listing_id'] = listings.whereType<Map>()
            .where((row) => row['status'] == 'completed').map((row) => <String, dynamic>{
          'value': row['id'], 'label': '${row['food']}  ·  ${row['donor'] ?? 'Donor'}',
        }).toList();
      }
    } catch (e) {
      if (mounted) _toast(ref.read(apiClientProvider).readableError(e), isError: true);
      return null;
    }
    if (!mounted) return null;
    return showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => _EntryDialog(
        title: title, fields: fields, initial: initial, dropdownOptions: dropdownOptions,
      ),
    );
  }

  List<_FieldSpec> _fieldsFor(String feature) {
    switch (feature) {
      case 'inventory':
        return const [
          _FieldSpec('name','Food item'), _FieldSpec('category','Food category'),
          _FieldSpec('quantity','Quantity'), _FieldSpec('unit','Unit (kg/g/pcs)'),
          _FieldSpec('reorder_level','Reorder level', optional: true),
          _FieldSpec('expiry_date','Expiry date (YYYY-MM-DD)', optional: true),
          _FieldSpec('sku','SKU', optional: true), _FieldSpec('barcode','Barcode', optional: true),
        ];
      case 'marketplace':
        return const [
          _FieldSpec('item_id','Inventory item'), _FieldSpec('quantity','Offer quantity'),
          _FieldSpec('pickup_location','Pickup address'), _FieldSpec('available_from','Available from (ISO date-time)'),
          _FieldSpec('available_until','Available until (ISO date-time)'), _FieldSpec('note','Pickup notes', optional: true),
        ];
      case 'needs':
        return const [
          _FieldSpec('category_id','Food category'), _FieldSpec('food_keywords','Food keywords'),
          _FieldSpec('min_quantity','Minimum quantity'), _FieldSpec('max_quantity','Maximum quantity', optional: true),
          _FieldSpec('unit','Unit'), _FieldSpec('radius_km','Search radius (km)', optional: true),
          _FieldSpec('priority','Priority 1-5', optional: true), _FieldSpec('notes','Notes', optional: true),
        ];
      case 'purchases':
        return const [
          _FieldSpec('item_id','Inventory item'), _FieldSpec('quantity','Quantity'),
          _FieldSpec('expected_delivery_date','Expected delivery (YYYY-MM-DD)'),
          _FieldSpec('reference','Reference', optional: true), _FieldSpec('note','Note', optional: true),
        ];
      case 'history':
        return const [
          _FieldSpec('item_id','Inventory item'), _FieldSpec('record_type','Type (sale/purchase/waste)'),
          _FieldSpec('record_date','Date (YYYY-MM-DD)'), _FieldSpec('quantity','Quantity'),
          _FieldSpec('unit','Unit'), _FieldSpec('reference','Reference', optional: true),
          _FieldSpec('waste_reason','Waste reason', optional: true), _FieldSpec('notes','Notes', optional: true),
        ];
      case 'analytics':
        return const [
          _FieldSpec('item_id','Inventory item'), _FieldSpec('horizon_days','Horizon (7/14/28)'),
          _FieldSpec('model','Model (auto/lagged_gradient_boosting/seasonal_naive)', optional: true),
        ];
      case 'feedback':
        return const [
          _FieldSpec('listing_id','Completed donation ID'),
          _FieldSpec('food_condition_rating','Food condition (1-5)'),
          _FieldSpec('taste_rating','Taste (1-5)'), _FieldSpec('packaging_rating','Packaging (1-5)'),
          _FieldSpec('pickup_experience_rating','Pickup (1-5)'), _FieldSpec('overall_rating','Overall (1-5)'),
          _FieldSpec('comment','Comment', optional: true),
        ];
      case 'workspace':
        return [
          _FieldSpec('name','Workspace name'),
          _FieldSpec('address','Address'), _FieldSpec('city','City'),
          _FieldSpec('state','State'), _FieldSpec('postal_code','Postal code'),
          _FieldSpec('contact_phone','Contact phone'),
          _FieldSpec('latitude','Latitude', optional: true),
          _FieldSpec('longitude','Longitude', optional: true),
        ];
      default: return const [];
    }
  }

  Future<void> rowAction(Map<String, dynamic> row, String action) async {
    final id = row['id'];
    switch (widget.feature) {
      case 'inventory':
        if (action == 'edit') {
          final result = await _showEntryDialog(
            title: 'Edit inventory item', fields: _fieldsFor('inventory'), initial: row);
          if (result != null) {
            try {
              setState(() => busy = true);
              await ref.read(apiClientProvider).patch('/api/v1/flutter/inventory/$id/', result);
              await load();
              if (mounted) _toast('Inventory item updated.');
            } catch (e) {
              if (mounted) _toast(ref.read(apiClientProvider).readableError(e), isError: true);
            } finally {
              if (mounted) setState(() => busy = false);
            }
          }
        } else if (action == 'adjust') {
          final result = await showDialog<Map<String, dynamic>>(context: context,
            builder: (_) => const _EntryDialog(title: 'Adjust stock', fields: [
              _FieldSpec('action','Action (received/used/wasted)'),
              _FieldSpec('quantity','Quantity'), _FieldSpec('note','Reason', optional: true),
            ]));
          if (result != null) await act('/api/v1/flutter/inventory/$id/adjust/', result);
        } else if (action == 'discard') {
          final confirmed = await showDialog<bool>(context: context, builder: (context) => AlertDialog(
            title: const Text('Archive inventory item?'),
            content: const Text('This sets the recorded quantity to zero and archives the item.'),
            actions: [
              TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Keep item')),
              FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Archive')),
            ],
          ));
          if (confirmed == true) {
            try {
              setState(() => busy = true);
              await ref.read(apiClientProvider).delete('/api/v1/flutter/inventory/$id/');
              await load();
              if (mounted) _toast('Inventory item archived.');
            } catch (e) {
              if (mounted) _toast(ref.read(apiClientProvider).readableError(e), isError: true);
            } finally {
              if (mounted) setState(() => busy = false);
            }
          }
        }
        break;
      case 'marketplace':
        await act('/api/v1/flutter/marketplace/$id/$action/');
        break;
      case 'pickups':
        await act('/api/v1/flutter/pickups/$id/$action/');
        break;
      case 'purchases':
        await act('/api/v1/flutter/purchases/$id/$action/');
        break;
      case 'needs':
        await act('/api/v1/flutter/needs/$id/toggle/');
        break;
      case 'notifications':
        await act('/api/v1/flutter/notifications/', {'id': id});
        break;
      case 'adminFeedback':
        await act('/api/v1/flutter/admin/feedback/$id/moderate/', {'action': action});
        break;
      case 'adminOrganizations':
        if (action == 'delete') {
          final controller = TextEditingController();
          final confirmation = await showDialog<String>(context: context, builder: (dialogContext) => AlertDialog(
            title: const Text('Delete organization permanently?'),
            content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('This permanently removes ${row['name']} and its associated workspace data.'),
              const SizedBox(height: 12),
              TextField(controller: controller, decoration: const InputDecoration(labelText: 'Type the organization name to confirm')),
            ]),
            actions: [
              TextButton(onPressed: () => Navigator.pop(dialogContext), child: const Text('Cancel')),
              FilledButton(onPressed: () => Navigator.pop(dialogContext, controller.text.trim()),
                style: FilledButton.styleFrom(backgroundColor: Colors.red.shade700), child: const Text('Delete permanently')),
            ],
          ));
          controller.dispose();
          if (confirmation == row['name']) {
            await act('/api/v1/flutter/admin/organizations/$id/delete/', {'confirm_name': confirmation});
          } else if (confirmation != null && mounted) {
            _toast('Organization name did not match. Nothing was deleted.', isError: true);
          }
        }
        break;
    }
  }

  Future<void> proposePickup(Map<String, dynamic> listing) async {
    final start = DateTime.now().add(const Duration(hours: 1));
    final result = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => _PickupProposalDialog(initialStart: start, initialEnd: start.add(const Duration(hours: 1))),
    );
    if (result != null) {
      await act('/api/v1/flutter/pickups/listing/${listing['id']}/propose/', result);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(22, 18, 22, 20),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Container(
          width: double.infinity,
          padding: const EdgeInsets.fromLTRB(22, 20, 18, 20),
          decoration: BoxDecoration(
            gradient: const LinearGradient(
              colors: [AppTheme.forest, Color(0xFF205D4B)],
              begin: Alignment.topLeft, end: Alignment.bottomRight,
            ),
            borderRadius: BorderRadius.circular(20),
            boxShadow: [BoxShadow(color: AppTheme.forest.withValues(alpha: .12), blurRadius: 22, offset: const Offset(0, 8))],
          ),
          child: Row(children: [
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('FRESHTRACK  /  OPERATIONS', style: TextStyle(
                color: AppTheme.lime, fontSize: 10, fontWeight: FontWeight.w800, letterSpacing: 1.4)),
              const SizedBox(height: 8),
              Text(title, style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                fontWeight: FontWeight.w800, color: Colors.white)),
              const SizedBox(height: 5),
              Text(_subtitle, style: const TextStyle(color: Color(0xFFD4E4DD))),
            ])),
            if (_canCreate)
              FilledButton.icon(
                style: FilledButton.styleFrom(backgroundColor: AppTheme.lime, foregroundColor: AppTheme.forest),
                onPressed: busy ? null : createRecord,
                icon: const Icon(Icons.add), label: const Text('Add new'),
              ),
            const SizedBox(width: 6),
            IconButton(
              style: IconButton.styleFrom(foregroundColor: Colors.white),
              onPressed: loading ? null : load, tooltip: 'Refresh', icon: const Icon(Icons.refresh),
            ),
          ]),
        ),
        const SizedBox(height: 18),
        Expanded(child: loading
          ? const Center(child: CircularProgressIndicator())
          : error != null
            ? _ErrorPanel(message: error!, onRetry: load)
            : _content()),
      ]),
    );
  }

  String get _subtitle {
    switch (widget.feature) {
      case 'inventory': return 'Track stock levels, expiry dates and storage details.';
      case 'marketplace': return 'Coordinate surplus food offers and redistribution.';
      case 'pickups': return 'Shared pickup proposals, confirmations and event history.';
      case 'impact': return 'Completed donations and transparent planning estimates.';
      case 'analytics': return 'Explore demand predictions, risk signals and reorder guidance.';
      case 'adminOrganizations': return 'Review registered workspaces and manage platform records.';
      case 'adminFeedback': return 'Review NGO feedback before it appears in published ratings.';
      default: return 'Live data from your existing FreshTrack workspace.';
    }
  }

  bool get _canCreate {
    if (widget.feature == 'workspace') return true;
    if (widget.feature == 'marketplace') return widget.role == 'restaurant';
    if (widget.feature == 'needs' || widget.feature == 'feedback') return widget.role == 'ngo';
    return widget.role == 'restaurant' && ['inventory','purchases','history','analytics'].contains(widget.feature);
  }

  Widget _content() {
    if (widget.feature == 'overview') return _overview();
    if (widget.feature == 'impact') return _impact();
    if (widget.feature == 'workspace') return _workspace();
    if (widget.feature == 'admin') return _admin();
    if (payload is! List) return _ErrorPanel(message: 'The server returned an unexpected response.', onRetry: load);
    final rows = (payload as List).whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList();
    if (rows.isEmpty) return const _EmptyState();
    return ListView.separated(
      itemCount: rows.length,
      separatorBuilder: (_, __) => const SizedBox(height: 10),
      itemBuilder: (context, index) => _rowCard(rows[index]),
    );
  }

  Widget _overview() {
    final data = Map<String, dynamic>.from(payload as Map);
    final summary = Map<String, dynamic>.from(data['summary'] as Map? ?? {});
    final metrics = summary.entries.toList();
    final extra = widget.role == 'ngo' ? (data['matches'] as List? ?? []) : (data['stock_health'] as List? ?? []);
    return ListView(children: [
      Wrap(spacing: 12, runSpacing: 12, children: [
        for (final e in metrics)
          SizedBox(width: 175, child: _MetricCard(label: e.key.replaceAll('_',' '), value: '${e.value}')),
      ]),
      const SizedBox(height: 22),
      Text(widget.role == 'ngo' ? 'Recommended food offers' : 'Stock health', style: Theme.of(context).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700)),
      const SizedBox(height: 10),
      if (extra.isEmpty) const _EmptyState()
      else for (final raw in extra.take(8))
        Card(child: ListTile(
          leading: const CircleAvatar(backgroundColor: Color(0xFFE6F4EC), child: Icon(Icons.eco, color: AppTheme.emerald)),
          title: Text('${raw['food'] ?? raw['name'] ?? 'Food item'}'),
          subtitle: Text(widget.role == 'ngo'
            ? 'Donor: ${raw['donor'] ?? '—'} · ${raw['quantity'] ?? ''} ${raw['unit'] ?? ''}'
            : 'Stock: ${raw['quantity'] ?? ''} ${raw['unit'] ?? ''} · Expiry: ${raw['expiry'] ?? 'Not set'}'),
        )),
    ]);
  }

  Widget _forecastCard(Map<String, dynamic> row) {
    final points = (row['points'] as List? ?? []).whereType<Map>().map((p) => Map<String, dynamic>.from(p)).toList();
    final spots = <FlSpot>[];
    for (var i = 0; i < points.length; i++) {
      final value = (points[i]['predicted'] as num?)?.toDouble();
      if (value != null) spots.add(FlSpot(i.toDouble(), value));
    }
    final metrics = Map<String, dynamic>.from(row['metrics'] as Map? ?? {});
    final risk = Map<String, dynamic>.from(row['risk'] as Map? ?? {});
    final reorder = Map<String, dynamic>.from(row['reorder'] as Map? ?? {});
    final horizon = row['horizon_days'] ?? points.length;
    final model = (row['model'] ?? 'Forecast').toString().replaceAll('_', ' ');
    final values = spots.map((e) => e.y).toList();
    final highest = values.isEmpty ? 1.0 : values.reduce((a, b) => a > b ? a : b);
    return Card(
      clipBehavior: Clip.antiAlias,
      child: Padding(padding: const EdgeInsets.all(18), child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [
            const CircleAvatar(backgroundColor: Color(0xFFE4F3EC), child: Icon(Icons.query_stats, color: AppTheme.emerald)),
            const SizedBox(width: 12),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${row['item'] ?? 'Inventory item'}', style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800)),
              Text('$model  ·  $horizon-day horizon', style: const TextStyle(color: AppTheme.muted, fontSize: 12)),
            ])),
            if (risk['risk_level'] != null) _StatusPill(value: 'Risk: ${risk['risk_level']}'),
          ]),
          if (spots.length > 1) ...[
            const SizedBox(height: 18),
            SizedBox(height: 170, child: LineChart(LineChartData(
              minY: 0,
              maxY: highest <= 0 ? 1 : highest * 1.2,
              gridData: FlGridData(show: true, drawVerticalLine: false),
              borderData: FlBorderData(show: false),
              titlesData: FlTitlesData(
                topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                leftTitles: AxisTitles(sideTitles: SideTitles(showTitles: true, reservedSize: 38,
                  getTitlesWidget: (value, meta) => Text(value.toStringAsFixed(0), style: const TextStyle(fontSize: 10, color: AppTheme.muted)))),
                bottomTitles: AxisTitles(sideTitles: SideTitles(showTitles: true, interval: (spots.length / 4).clamp(1, 7).toDouble(),
                  getTitlesWidget: (value, meta) => Text('D${value.toInt() + 1}', style: const TextStyle(fontSize: 10, color: AppTheme.muted)))),
              ),
              lineBarsData: [LineChartBarData(
                spots: spots, isCurved: true, barWidth: 3,
                color: AppTheme.emerald,
                dotData: FlDotData(show: false),
                belowBarData: BarAreaData(show: true, color: AppTheme.emerald.withValues(alpha: .10)),
              )],
            ))),
          ] else if (points.isEmpty)
            const Padding(padding: EdgeInsets.only(top: 14), child: Text('No forecast points were returned for this run.')),
          const SizedBox(height: 12),
          Wrap(spacing: 18, runSpacing: 8, children: [
            if (metrics['mae'] != null) Text('MAE: ${metrics['mae']}'),
            if (metrics['wape'] != null) Text('WAPE: ${metrics['wape']}'),
            if (risk['projected_surplus_quantity'] != null) Text('Projected surplus: ${risk['projected_surplus_quantity']}'),
            if (reorder['suggested_quantity'] != null) Text('Suggested reorder: ${reorder['suggested_quantity']}'),
          ].map((child) => DefaultTextStyle.merge(style: const TextStyle(color: AppTheme.muted, fontSize: 12), child: child)).toList()),
        ],
      )),
    );
  }

  Widget _impact() {
    final data = Map<String, dynamic>.from(payload as Map);
    final keys = ['donations_completed','food_kg_diverted','estimated_meals','estimated_co2e_kg','participating_donors','recipient_organizations','unconverted_donations'];
    return ListView(children: [
      Wrap(spacing: 12, runSpacing: 12, children: [
        for (final key in keys)
          SizedBox(width: 185, child: _MetricCard(label: key.replaceAll('_',' '), value: '${data[key] ?? 0}')),
      ]),
      const SizedBox(height: 18),
      Card(child: Padding(padding: const EdgeInsets.all(18), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('How estimates are calculated', style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
        const SizedBox(height: 8),
        Text('${(data['methodology'] as Map?)?['food_weight'] ?? ''}'),
        const SizedBox(height: 8),
        Text('${(data['methodology'] as Map?)?['meals'] ?? ''}'),
        const SizedBox(height: 8),
        Text('${(data['methodology'] as Map?)?['co2e'] ?? ''}'),
      ]))),
    ]);
  }

  Widget _workspace() {
    final org = Map<String, dynamic>.from(payload as Map);
    final entries = org.entries.where((e) => e.value != null && e.value.toString().isNotEmpty).toList();
    return ListView(children: [
      Card(child: Column(children: [
        for (final e in entries)
          ListTile(title: Text(e.key.replaceAll('_',' ').toUpperCase(), style: const TextStyle(fontSize: 11, color: AppTheme.muted)),
            subtitle: Text('${e.value}', style: const TextStyle(fontSize: 16))),
      ])),
      const SizedBox(height: 12),
      const Text('Workspace address and location details are shared with the web portal.'),
    ]);
  }

  Widget _admin() {
    final data = Map<String, dynamic>.from(payload as Map);
    return Wrap(spacing: 12, runSpacing: 12, children: [
      for (final e in data.entries)
        SizedBox(width: 190, child: _MetricCard(label: e.key.replaceAll('_',' '), value: '${e.value}')),
    ]);
  }

  Widget _rowCard(Map<String, dynamic> row) {
    if (widget.feature == 'analytics') return _forecastCard(row);
    final feature = widget.feature;
    final titleText = row['food'] ?? row['item'] ?? row['name'] ?? row['title'] ?? 'Record #${row['id'] ?? ''}';
    final subtitleParts = <String>[];
    for (final key in ['category_name','category','quantity','unit','status','expiry_date','expected_delivery_date','record_date','starts_at','donor','recipient','pickup_location','moderation_status','users_count','items_count','listing_count','city','state','overall_rating']) {
      final value = row[key];
      if (value != null && value.toString().isNotEmpty) subtitleParts.add('$key: $value');
    }
    final actions = <Widget>[];
    if (feature == 'inventory') {
      actions.add(TextButton(onPressed: busy ? null : () => rowAction(row, 'adjust'), child: const Text('Adjust stock')));
      actions.add(TextButton(onPressed: busy ? null : () => rowAction(row, 'discard'), child: const Text('Archive')));
    } else if (feature == 'marketplace') {
      final status = row['status'];
      if (widget.role == 'ngo' && status == 'available') actions.add(FilledButton.tonal(onPressed: busy ? null : () => rowAction(row, 'request'), child: const Text('Request')));
      if (widget.role == 'ngo' && status == 'requested') actions.add(TextButton(onPressed: busy ? null : () => rowAction(row, 'withdraw'), child: const Text('Withdraw')));
      if (widget.role == 'restaurant' && status == 'requested') actions.add(FilledButton.tonal(onPressed: busy ? null : () => rowAction(row, 'accept'), child: const Text('Accept')));
      if (widget.role == 'restaurant' && status == 'accepted') {
        actions.add(TextButton(onPressed: busy ? null : () => proposePickup(row), child: const Text('Schedule pickup')));
        actions.add(FilledButton.tonal(onPressed: busy ? null : () => rowAction(row, 'complete'), child: const Text('Complete')));
      }
      if (widget.role == 'restaurant' && ['available','requested','accepted'].contains(status)) actions.add(TextButton(onPressed: busy ? null : () => rowAction(row, 'cancel'), child: const Text('Cancel')));
    } else if (feature == 'pickups') {
      if (row['status'] == 'proposed') actions.add(FilledButton.tonal(onPressed: busy ? null : () => rowAction(row, 'confirm'), child: const Text('Confirm')));
      if (['proposed','confirmed','cancelled'].contains(row['status']) && row['listing_id'] != null) {
        actions.add(TextButton(onPressed: busy ? null : () => proposePickup({'id': row['listing_id']}), child: const Text('Reschedule')));
      }
      if (['proposed','confirmed'].contains(row['status'])) actions.add(TextButton(onPressed: busy ? null : () => rowAction(row, 'cancel'), child: const Text('Cancel')));
    } else if (feature == 'purchases') {
      if (row['status'] == 'pending') {
        actions.add(FilledButton.tonal(onPressed: busy ? null : () => rowAction(row, 'receive'), child: const Text('Mark received')));
        actions.add(TextButton(onPressed: busy ? null : () => rowAction(row, 'cancel'), child: const Text('Cancel')));
      }
    } else if (feature == 'needs') {
      actions.add(TextButton(onPressed: busy ? null : () => rowAction(row, 'toggle'), child: Text(row['is_active'] == true ? 'Pause' : 'Activate')));
    } else if (feature == 'notifications' && row['read'] != true) {
      actions.add(TextButton(onPressed: busy ? null : () => rowAction(row, 'read'), child: const Text('Mark read')));
    } else if (feature == 'adminFeedback') {
      if (row['moderation_status'] != 'published') {
        actions.add(FilledButton.tonal(onPressed: busy ? null : () => rowAction(row, 'publish'), child: const Text('Publish')));
      }
      if (row['moderation_status'] != 'hidden') {
        actions.add(TextButton(onPressed: busy ? null : () => rowAction(row, 'hide'), child: const Text('Hide')));
      }
    } else if (feature == 'adminOrganizations') {
      actions.add(TextButton(
        onPressed: busy ? null : () => rowAction(row, 'delete'),
        style: TextButton.styleFrom(foregroundColor: Colors.red.shade700),
        child: const Text('Delete workspace'),
      ));
    }
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 7),
        child: Column(children: [
          ListTile(
            leading: CircleAvatar(backgroundColor: const Color(0xFFE6F4EC), child: Icon(_iconFor(feature), color: AppTheme.emerald)),
            title: Text('$titleText  ·  #${row['id'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w700)),
            subtitle: Text(subtitleParts.isEmpty ? (row['message']?.toString() ?? '') : subtitleParts.join('  •  '), maxLines: 3, overflow: TextOverflow.ellipsis),
            trailing: row['status'] != null ? _StatusPill(value: '${row['status']}') : null,
          ),
          if (feature == 'marketplace' && row['note'] != null && row['note'].toString().isNotEmpty)
            Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Align(alignment: Alignment.centerLeft, child: Text('${row['note']}'))),
          if (actions.isNotEmpty)
            Padding(padding: const EdgeInsets.fromLTRB(12, 0, 12, 8), child: Align(
              alignment: Alignment.centerRight, child: Wrap(spacing: 6, children: actions))),
        ]),
      ),
    );
  }

  IconData _iconFor(String feature) {
    switch (feature) {
      case 'inventory': return Icons.inventory_2_outlined;
      case 'marketplace': return Icons.volunteer_activism_outlined;
      case 'pickups': return Icons.calendar_month_outlined;
      case 'purchases': return Icons.shopping_bag_outlined;
      case 'notifications': return Icons.notifications_none;
      case 'analytics': return Icons.insights_outlined;
      default: return Icons.eco_outlined;
    }
  }
}

class _MetricCard extends StatelessWidget {
  const _MetricCard({required this.label, required this.value});
  final String label;
  final String value;
  @override
  Widget build(BuildContext context) => Card(child: Padding(
    padding: const EdgeInsets.all(18),
    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(label.toUpperCase(), style: const TextStyle(color: AppTheme.muted, fontSize: 11, fontWeight: FontWeight.w700, letterSpacing: .7)),
      const SizedBox(height: 10),
      Text(value, style: const TextStyle(color: AppTheme.forest, fontSize: 27, fontWeight: FontWeight.w800)),
    ]),
  ));
}

class _StatusPill extends StatelessWidget {
  const _StatusPill({required this.value});
  final String value;
  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
    decoration: BoxDecoration(color: const Color(0xFFE8F3ED), borderRadius: BorderRadius.circular(30)),
    child: Text(value, style: const TextStyle(color: AppTheme.forest, fontSize: 11, fontWeight: FontWeight.w700)),
  );
}

class _EmptyState extends StatelessWidget {
  const _EmptyState();
  @override
  Widget build(BuildContext context) => Center(child: Padding(
    padding: const EdgeInsets.all(40),
    child: Column(mainAxisSize: MainAxisSize.min, children: [
      const Icon(Icons.inbox_outlined, size: 46, color: AppTheme.muted),
      const SizedBox(height: 12),
      Text('Nothing here yet', style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
      const SizedBox(height: 5),
      const Text('Records from your FreshTrack workspace will appear here.', textAlign: TextAlign.center, style: TextStyle(color: AppTheme.muted)),
    ]),
  ));
}

class _ErrorPanel extends StatelessWidget {
  const _ErrorPanel({required this.message, required this.onRetry});
  final String message;
  final VoidCallback onRetry;
  @override
  Widget build(BuildContext context) => Center(child: ConstrainedBox(
    constraints: const BoxConstraints(maxWidth: 520),
    child: Card(child: Padding(padding: const EdgeInsets.all(24), child: Column(
      mainAxisSize: MainAxisSize.min, children: [
        const Icon(Icons.cloud_off_outlined, size: 40, color: AppTheme.muted),
        const SizedBox(height: 12),
        Text(message, textAlign: TextAlign.center),
        const SizedBox(height: 16),
        OutlinedButton.icon(onPressed: onRetry, icon: const Icon(Icons.refresh), label: const Text('Try again')),
      ],
    ))),
  ));
}

class _PickupProposalDialog extends StatefulWidget {
  const _PickupProposalDialog({required this.initialStart, required this.initialEnd});
  final DateTime initialStart;
  final DateTime initialEnd;
  @override
  State<_PickupProposalDialog> createState() => _PickupProposalDialogState();
}

class _PickupProposalDialogState extends State<_PickupProposalDialog> {
  late DateTime start;
  late DateTime end;
  final note = TextEditingController();

  @override
  void initState() {
    super.initState();
    start = widget.initialStart;
    end = widget.initialEnd;
  }

  @override
  void dispose() {
    note.dispose();
    super.dispose();
  }

  Future<DateTime?> _choose(DateTime current) async {
    final date = await showDatePicker(
      context: context, initialDate: current, firstDate: DateTime.now(),
      lastDate: DateTime.now().add(const Duration(days: 180)),
    );
    if (date == null || !mounted) return null;
    final time = await showTimePicker(context: context, initialTime: TimeOfDay.fromDateTime(current));
    if (time == null) return null;
    return DateTime(date.year, date.month, date.day, time.hour, time.minute);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Propose a pickup slot'),
    content: SizedBox(width: 460, child: Column(mainAxisSize: MainAxisSize.min, children: [
      ListTile(
        contentPadding: EdgeInsets.zero,
        leading: const Icon(Icons.event_available_outlined),
        title: const Text('Pickup starts'),
        subtitle: Text('${MaterialLocalizations.of(context).formatMediumDate(start)}  ·  ${TimeOfDay.fromDateTime(start).format(context)}'),
        onTap: () async { final value = await _choose(start); if (value != null) setState(() => start = value); },
      ),
      ListTile(
        contentPadding: EdgeInsets.zero,
        leading: const Icon(Icons.event_outlined),
        title: const Text('Pickup ends'),
        subtitle: Text('${MaterialLocalizations.of(context).formatMediumDate(end)}  ·  ${TimeOfDay.fromDateTime(end).format(context)}'),
        onTap: () async { final value = await _choose(end); if (value != null) setState(() => end = value); },
      ),
      TextField(controller: note, maxLines: 2, decoration: const InputDecoration(labelText: 'Pickup note (optional)')),
      if (!end.isAfter(start) || !start.isAfter(DateTime.now()))
        const Padding(padding: EdgeInsets.only(top: 8), child: Text('Choose a future start time and an end time after it.', style: TextStyle(color: Colors.red))),
    ])),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(onPressed: end.isAfter(start) && start.isAfter(DateTime.now()) ? () => Navigator.pop(context, {
        'starts_at': start.toIso8601String(), 'ends_at': end.toIso8601String(), 'note': note.text.trim(),
      }) : null, child: const Text('Send proposal')),
    ],
  );
}

class _FieldSpec {
  const _FieldSpec(this.keyName, this.label, {this.optional = false});
  final String keyName;
  final String label;
  final bool optional;
}

class _EntryDialog extends StatefulWidget {
  const _EntryDialog({required this.title, required this.fields, this.initial = const {}, this.dropdownOptions = const {}});
  final String title;
  final List<_FieldSpec> fields;
  final Map<String, dynamic> initial;
  final Map<String, List<Map<String, dynamic>>> dropdownOptions;
  @override
  State<_EntryDialog> createState() => _EntryDialogState();
}

class _EntryDialogState extends State<_EntryDialog> {
  final Map<String, TextEditingController> controllers = {};
  final Map<String, int?> dropdownValues = {};
  @override
  void initState() {
    super.initState();
    for (final field in widget.fields) {
      controllers[field.keyName] = TextEditingController(text: widget.initial[field.keyName]?.toString() ?? '');
      if (widget.dropdownOptions.containsKey(field.keyName)) {
        dropdownValues[field.keyName] = int.tryParse(widget.initial[field.keyName]?.toString() ?? '');
      }
    }
  }
  @override
  void dispose() {
    for (final c in controllers.values) { c.dispose(); }
    super.dispose();
  }
  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: SizedBox(width: 460, child: SingleChildScrollView(child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        for (final field in widget.fields) ...[
          if (widget.dropdownOptions.containsKey(field.keyName))
            DropdownButtonFormField<int>(
              value: dropdownValues[field.keyName],
              decoration: InputDecoration(labelText: field.label),
              items: widget.dropdownOptions[field.keyName]!.map((option) => DropdownMenuItem<int>(
                value: int.tryParse(option['value'].toString()),
                child: Text(option['label'].toString()),
              )).where((item) => item.value != null).toList(),
              onChanged: (value) => setState(() => dropdownValues[field.keyName] = value),
              validator: (value) => value == null ? 'Select a category' : null,
            )
          else
            TextField(
              controller: controllers[field.keyName],
              decoration: InputDecoration(labelText: field.label, hintText: field.optional ? 'Optional' : null),
            ),
          const SizedBox(height: 12),
        ],
      ],
    ))),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(onPressed: () {
        final missingSelection = widget.dropdownOptions.keys.any((key) => dropdownValues[key] == null);
        if (missingSelection) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Please select a value in each dropdown field.')),
          );
          return;
        }
        final result = <String, dynamic>{};
        for (final field in widget.fields) {
          if (widget.dropdownOptions.containsKey(field.keyName)) {
            final selected = dropdownValues[field.keyName];
            if (selected != null) result[field.keyName] = selected;
            continue;
          }
          final value = controllers[field.keyName]!.text.trim();
          if (value.isNotEmpty) {
            if (['category','category_id','item_id','radius_km','priority','lead_time_days'].contains(field.keyName)) {
              result[field.keyName] = int.tryParse(value) ?? value;
            } else if (['quantity','reorder_level','min_quantity','max_quantity','latitude','longitude','pickup_latitude','pickup_longitude'].contains(field.keyName)) {
              result[field.keyName] = num.tryParse(value) ?? value;
            } else {
              result[field.keyName] = value;
            }
          }
        }
        Navigator.pop(context, result);
      }, child: const Text('Save')),
    ],
  );
}
