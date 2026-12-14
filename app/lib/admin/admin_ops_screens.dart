import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/errors.dart';
import '../core/format.dart';
import '../core/providers.dart';
import '../features/ride/ride_common.dart';
import '../shared/widgets.dart';

// ==================================================================== shared paging helper
/// Loads one page of a `{data, meta}` admin list endpoint and shows pager controls.
mixin _Paged<T extends ConsumerStatefulWidget> on ConsumerState<T> {
  static const pageSize = 20;
  int page = 1;
  int total = 0;
  bool loading = true;
  ApiException? error;
  List<Map<String, dynamic>> items = const [];

  String get endpoint;
  Map<String, dynamic> get filters;

  Future<void> load() async {
    setState(() => loading = true);
    try {
      final body = await ref.read(apiClientProvider).getPage(endpoint, query: {
        ...filters,
        'page': page,
        'page_size': pageSize,
      });
      if (!mounted) return;
      setState(() {
        items = [for (final i in body['data'] as List) Map<String, dynamic>.from(i as Map)];
        total = ((body['meta'] as Map)['total'] as num).toInt();
        error = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => error = e);
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  void refilter() {
    page = 1;
    load();
  }

  Widget pager() {
    final pages = (total / pageSize).ceil().clamp(1, 1 << 30);
    return Row(mainAxisAlignment: MainAxisAlignment.end, children: [
      Text('$total total · page $page of $pages'),
      IconButton(
          tooltip: 'Previous',
          onPressed: page > 1 && !loading
              ? () {
                  page--;
                  load();
                }
              : null,
          icon: const Icon(Icons.chevron_left)),
      IconButton(
          tooltip: 'Next',
          onPressed: page < pages && !loading
              ? () {
                  page++;
                  load();
                }
              : null,
          icon: const Icon(Icons.chevron_right)),
    ]);
  }

  Widget body(Widget Function() table, {String empty = 'Nothing here.'}) {
    if (error != null && items.isEmpty) {
      return Padding(padding: const EdgeInsets.all(16), child: ErrorBanner(message: error!.message, onRetry: load));
    }
    if (loading && items.isEmpty) return const LoadingView();
    if (items.isEmpty) return EmptyView(message: empty);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (loading) const LinearProgressIndicator(),
      Expanded(child: SingleChildScrollView(child: Card(child: SizedBox(width: double.infinity, child: table())))),
      pager(),
    ]);
  }
}

Widget _dropdown<V>(String label, V value, Map<V, String> options, ValueChanged<V> onChanged) => SizedBox(
      width: 200,
      child: DropdownButtonFormField<V>(
        value: value,
        decoration: InputDecoration(labelText: label, isDense: true),
        items: [for (final e in options.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
        onChanged: (v) => onChanged(v as V),
      ),
    );

// ==================================================================== users (FR-ADM-08, 09)
class AdminUsersScreen extends ConsumerStatefulWidget {
  const AdminUsersScreen({super.key});

  @override
  ConsumerState<AdminUsersScreen> createState() => _AdminUsersScreenState();
}

class _AdminUsersScreenState extends ConsumerState<AdminUsersScreen> with _Paged<AdminUsersScreen> {
  final _search = TextEditingController();
  String? _role;
  String? _status;

  @override
  String get endpoint => '/admin/users';

  @override
  Map<String, dynamic> get filters => {
        if (_search.text.trim().isNotEmpty) 'q': _search.text.trim(),
        if (_role != null) 'role': _role,
        if (_status != null) 'status': _status,
      };

  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Users')),
        body: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
              SizedBox(
                width: 280,
                child: TextField(
                  controller: _search,
                  decoration: const InputDecoration(labelText: 'Search name or mobile', isDense: true, prefixIcon: Icon(Icons.search)),
                  onSubmitted: (_) => refilter(),
                ),
              ),
              _dropdown<String?>('Role', _role, const {null: 'All roles', 'rider': 'Rider', 'driver': 'Driver', 'admin': 'Admin'},
                  (v) {
                        setState(() => _role = v);
                        refilter();
                      }),
              _dropdown<String?>('Status', _status, const {null: 'All', 'ACTIVE': 'Active', 'SUSPENDED': 'Suspended'},
                  (v) {
                        setState(() => _status = v);
                        refilter();
                      }),
              FilledButton.tonal(onPressed: refilter, child: const Text('Search')),
            ]),
            const SizedBox(height: 12),
            Expanded(
              child: body(() => DataTable(
                    showCheckboxColumn: false,
                    columns: const [
                      DataColumn(label: Text('Name')),
                      DataColumn(label: Text('Mobile')),
                      DataColumn(label: Text('Roles')),
                      DataColumn(label: Text('Driver')),
                      DataColumn(label: Text('Status')),
                      DataColumn(label: Text('Joined')),
                    ],
                    rows: [
                      for (final u in items)
                        DataRow(
                          onSelectChanged: (_) async {
                            await Navigator.of(context).push(MaterialPageRoute(
                                builder: (_) => AdminUserDetailScreen(userId: u['id'].toString())));
                            load();
                          },
                          cells: [
                            DataCell(Text(u['full_name'].toString())),
                            DataCell(Text(u['mobile_number'].toString())),
                            DataCell(Text((u['roles'] as List).join(', '))),
                            DataCell(u['driver_status'] == null ? const Text('—') : StatusChip(status: u['driver_status'].toString())),
                            DataCell(StatusChip(status: u['status'].toString())),
                            DataCell(Text(formatPkt(u['created_at'] as String?))),
                          ],
                        ),
                    ],
                  )),
            ),
          ]),
        ),
      );
}

class AdminUserDetailScreen extends ConsumerStatefulWidget {
  const AdminUserDetailScreen({super.key, required this.userId});

  final String userId;

  @override
  ConsumerState<AdminUserDetailScreen> createState() => _AdminUserDetailScreenState();
}

class _AdminUserDetailScreenState extends ConsumerState<AdminUserDetailScreen> {
  Map<String, dynamic>? _user;
  ApiException? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final data = await ref.read(apiClientProvider).get('/admin/users/${widget.userId}');
      if (mounted) setState(() => _user = Map<String, dynamic>.from(data as Map));
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _setStatus(String status) async {
    String? reason;
    if (status == 'SUSPENDED') {
      final controller = TextEditingController();
      final ok = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Suspend this user?'),
          content: SizedBox(
            width: 400,
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              const Text('They will be signed out everywhere and cannot use the app until reactivated.'),
              const SizedBox(height: 12),
              TextField(controller: controller, maxLength: 500, decoration: const InputDecoration(labelText: 'Reason (required)')),
            ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: Theme.of(ctx).colorScheme.error),
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Suspend'),
            ),
          ],
        ),
      );
      reason = controller.text.trim();
      controller.dispose();
      if (ok != true) return;
    } else if (!mounted ||
        !await confirmDialog(context, title: 'Reactivate this user?', message: 'They will be able to log in again.',
            confirmLabel: 'Reactivate')) {
      return;
    }
    try {
      await ref.read(apiClientProvider).patch('/admin/users/${widget.userId}/status',
          body: {'status': status, if (reason != null && reason.isNotEmpty) 'reason': reason});
      await _load();
      if (mounted) showSnack(context, status == 'SUSPENDED' ? 'User suspended.' : 'User reactivated.');
    } on ApiException catch (e) {
      if (mounted) showSnack(context, e.fieldErrors['reason'] ?? e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final u = _user;
    final me = ref.watch(sessionProvider).me;
    return Scaffold(
      appBar: AppBar(title: Text(u?['full_name']?.toString() ?? 'User')),
      body: u == null
          ? (_error == null ? const LoadingView() : Padding(padding: const EdgeInsets.all(16), child: ErrorBanner(message: _error!.message, onRetry: _load)))
          : ListView(padding: const EdgeInsets.all(24), children: [
              Card(
                child: ListTile(
                  leading: CircleAvatar(
                    radius: 28,
                    backgroundImage: u['photo_url'] == null ? null : NetworkImage(u['photo_url'].toString()),
                    child: u['photo_url'] == null ? const Icon(Icons.person) : null,
                  ),
                  title: Text('${u['full_name']} · ${u['mobile_number']}'),
                  subtitle: Text('${u['email'] ?? 'No email'} · roles: ${(u['roles'] as List).join(', ')}\n'
                      'Joined ${formatPkt(u['created_at'] as String?)} · last login ${formatPkt(u['last_login_at'] as String?)}'
                      ' · rating ${ratingText(u['rating'] as Map?)}'),
                  isThreeLine: true,
                  trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                    StatusChip(status: u['status'].toString()),
                    const SizedBox(width: 12),
                    if (u['id'] != me?['id'])
                      u['status'] == 'ACTIVE'
                          ? OutlinedButton(onPressed: () => _setStatus('SUSPENDED'), child: const Text('Suspend'))
                          : FilledButton(onPressed: () => _setStatus('ACTIVE'), child: const Text('Reactivate')),
                  ]),
                ),
              ),
              if (u['driver'] != null)
                Card(
                  child: ListTile(
                    leading: const Icon(Icons.drive_eta),
                    title: Text('Driver · ${(u['driver'] as Map)['is_available'] == true ? 'online' : 'offline'}'),
                    subtitle: Text((u['driver'] as Map)['vehicle'] == null
                        ? 'No vehicle'
                        : '${((u['driver'] as Map)['vehicle'] as Map)['make']} ${((u['driver'] as Map)['vehicle'] as Map)['model']}'
                            ' · ${((u['driver'] as Map)['vehicle'] as Map)['registration_number']}'),
                    trailing: StatusChip(status: (u['driver'] as Map)['status'].toString()),
                  ),
                ),
              const SizedBox(height: 16),
              Text('Documents', style: Theme.of(context).textTheme.titleMedium),
              Card(
                child: Column(children: [
                  for (final d in (u['documents'] as List).cast<Map>())
                    ListTile(
                      dense: true,
                      title: Text(documentLabel(d['document_type'].toString())),
                      subtitle: Text('Submitted ${formatPkt(d['submitted_at'] as String?)}${d['is_latest'] == true ? '' : ' · superseded'}'),
                      trailing: StatusChip(status: d['status'].toString()),
                    ),
                  if ((u['documents'] as List).isEmpty) const ListTile(title: Text('No documents')),
                ]),
              ),
              const SizedBox(height: 16),
              Text('Rides: ${(u['rides'] as Map)['as_rider']} as rider · ${(u['rides'] as Map)['as_driver']} as driver',
                  style: Theme.of(context).textTheme.titleMedium),
              Card(
                child: Column(children: [
                  for (final r in ((u['rides'] as Map)['recent'] as List).cast<Map>())
                    ListTile(
                      dense: true,
                      title: Text(statusLabel(r['status'].toString())),
                      subtitle: Text(formatPkt(r['requested_at'] as String?)),
                      trailing: Text(formatPkr(r['fare_total'] as num)),
                      onTap: () => Navigator.of(context).push(
                          MaterialPageRoute(builder: (_) => AdminRideDetailScreen(rideId: r['id'].toString()))),
                    ),
                ]),
              ),
            ]),
    );
  }
}

// ==================================================================== rides (FR-ADM-10, 11)
class AdminRidesScreen extends ConsumerStatefulWidget {
  const AdminRidesScreen({super.key});

  @override
  ConsumerState<AdminRidesScreen> createState() => _AdminRidesScreenState();
}

class _AdminRidesScreenState extends ConsumerState<AdminRidesScreen> with _Paged<AdminRidesScreen> {
  String? _status;
  DateTimeRange? _range;

  @override
  String get endpoint => '/admin/rides';

  String _day(DateTime d) => '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

  @override
  Map<String, dynamic> get filters => {
        if (_status != null) 'status': _status,
        if (_range != null) 'from_date': _day(_range!.start),
        if (_range != null) 'to_date': _day(_range!.end),
      };

  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Rides'), actions: [
          IconButton(tooltip: 'Refresh', onPressed: load, icon: const Icon(Icons.refresh)),
        ]),
        body: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
              _dropdown<String?>('Status', _status, {
                null: 'All statuses',
                for (final s in const ['REQUESTED', 'ACCEPTED', 'ARRIVED', 'STARTED', 'COMPLETED', 'CANCELLED', 'NO_DRIVER_FOUND'])
                  s: statusLabel(s),
              }, (v) {
                    setState(() => _status = v);
                    refilter();
                  }),
              OutlinedButton.icon(
                onPressed: () async {
                  final now = DateTime.now();
                  final picked = await showDateRangePicker(
                      context: context, firstDate: DateTime(2025), lastDate: now, initialDateRange: _range);
                  if (picked != null) {
                    setState(() => _range = picked);
                    refilter();
                  }
                },
                icon: const Icon(Icons.date_range),
                label: Text(_range == null ? 'Any date' : '${_day(_range!.start)} → ${_day(_range!.end)}'),
              ),
              if (_range != null)
                TextButton(
                    onPressed: () {
                      setState(() => _range = null);
                      refilter();
                    },
                    child: const Text('Clear dates')),
            ]),
            const SizedBox(height: 12),
            Expanded(
              child: body(() => DataTable(
                    showCheckboxColumn: false,
                    columns: const [
                      DataColumn(label: Text('Requested')),
                      DataColumn(label: Text('Rider')),
                      DataColumn(label: Text('Driver')),
                      DataColumn(label: Text('Route')),
                      DataColumn(label: Text('Fare'), numeric: true),
                      DataColumn(label: Text('Status')),
                    ],
                    rows: [
                      for (final r in items)
                        DataRow(
                          onSelectChanged: (_) => Navigator.of(context)
                              .push(MaterialPageRoute(builder: (_) => AdminRideDetailScreen(rideId: r['id'].toString()))),
                          cells: [
                            DataCell(Text(formatPkt(r['requested_at'] as String?))),
                            DataCell(Text(r['rider_name']?.toString() ?? '—')),
                            DataCell(Text(r['driver_name']?.toString() ?? '—')),
                            DataCell(SizedBox(
                              width: 280,
                              child: Text('${r['pickup_address'] ?? 'Pickup'} → ${r['destination_address'] ?? 'Destination'}',
                                  maxLines: 2, overflow: TextOverflow.ellipsis),
                            )),
                            DataCell(Text(formatPkr(r['fare_total'] as num))),
                            DataCell(Text(statusLabel(r['status'].toString()),
                                style: TextStyle(color: statusColor(r['status'].toString()), fontWeight: FontWeight.w600))),
                          ],
                        ),
                    ],
                  ), empty: 'No rides match these filters.'),
            ),
          ]),
        ),
      );
}

class AdminRideDetailScreen extends ConsumerStatefulWidget {
  const AdminRideDetailScreen({super.key, required this.rideId});

  final String rideId;

  @override
  ConsumerState<AdminRideDetailScreen> createState() => _AdminRideDetailScreenState();
}

class _AdminRideDetailScreenState extends ConsumerState<AdminRideDetailScreen> {
  Map<String, dynamic>? _ride;
  ApiException? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final data = await ref.read(apiClientProvider).get('/admin/rides/${widget.rideId}');
      if (mounted) setState(() => _ride = Map<String, dynamic>.from(data as Map));
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final r = _ride;
    return Scaffold(
      appBar: AppBar(title: const Text('Ride details')),
      body: r == null
          ? (_error == null ? const LoadingView() : Padding(padding: const EdgeInsets.all(16), child: ErrorBanner(message: _error!.message, onRetry: _load)))
          : Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Expanded(flex: 3, child: TripMap(ride: r, bottomPadding: 40)),
              Expanded(
                flex: 2,
                child: ListView(padding: const EdgeInsets.all(20), children: [
                  Text(statusLabel(r['status'].toString()),
                      style: Theme.of(context).textTheme.headlineSmall?.copyWith(color: statusColor(r['status'].toString()))),
                  const SizedBox(height: 8),
                  TripSummary(ride: r),
                  const Divider(height: 28),
                  if (r['rider'] != null) PersonCard(person: r['rider'] as Map, label: 'Rider'),
                  const SizedBox(height: 12),
                  if (r['driver'] != null) PersonCard(person: r['driver'] as Map, label: 'Driver'),
                  if (r['cancellation'] != null) ...[
                    const SizedBox(height: 12),
                    Text('Cancelled by ${(r['cancellation'] as Map)['cancelled_by_role'] ?? '—'}'
                        '${(r['cancellation'] as Map)['reason'] == null ? '' : ': ${(r['cancellation'] as Map)['reason']}'}'),
                  ],
                  const Divider(height: 28),
                  FareReceipt(fare: r['fare'] as Map),
                  const Divider(height: 28),
                  Text('Status history', style: Theme.of(context).textTheme.titleMedium),
                  RideTimeline(history: (r['status_history'] as List?) ?? const []),
                  const Divider(height: 28),
                  Text('Driver offers', style: Theme.of(context).textTheme.titleMedium),
                  if ((r['offers'] as List).isEmpty) const Text('No driver was offered this ride.'),
                  for (final o in (r['offers'] as List).cast<Map>())
                    ListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      leading: CircleAvatar(radius: 14, child: Text('${o['sequence_no']}')),
                      title: Text('${o['driver_name']} · ${formatDistance(o['distance_to_pickup_m'] as num)} from pickup'),
                      subtitle: Text('Offered ${formatPkt(o['offered_at'] as String?)}'
                          '${o['responded_at'] == null ? '' : ' · answered ${formatPkt(o['responded_at'] as String?)}'}'),
                      trailing: Text(o['status'].toString()),
                    ),
                ]),
              ),
            ]),
    );
  }
}

// ==================================================================== SOS
class AdminSosScreen extends ConsumerStatefulWidget {
  const AdminSosScreen({super.key});

  @override
  ConsumerState<AdminSosScreen> createState() => _AdminSosScreenState();
}

class _AdminSosScreenState extends ConsumerState<AdminSosScreen> with _Paged<AdminSosScreen> {
  String? _status = 'OPEN';

  @override
  String get endpoint => '/admin/sos';

  @override
  Map<String, dynamic> get filters => {if (_status != null) 'status': _status};

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> _resolve(Map e) async {
    final controller = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Resolve alert'),
        content: SizedBox(
          width: 400,
          child: TextField(controller: controller, maxLength: 500, maxLines: 3,
              decoration: const InputDecoration(labelText: 'What was done?')),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Mark resolved')),
        ],
      ),
    );
    final note = controller.text.trim();
    controller.dispose();
    if (ok != true) return;
    try {
      await ref.read(apiClientProvider).post('/admin/sos/${e['id']}/resolve', body: {'note': note});
      await load();
      if (mounted) showSnack(context, 'Alert resolved.');
    } on ApiException catch (err) {
      if (mounted) showSnack(context, err.fieldErrors['note'] ?? err.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('SOS alerts'), actions: [
          IconButton(tooltip: 'Refresh', onPressed: load, icon: const Icon(Icons.refresh)),
        ]),
        body: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Align(
              alignment: Alignment.centerLeft,
              child: _dropdown<String?>('Show', _status, const {'OPEN': 'Open', 'RESOLVED': 'Resolved', null: 'All'},
                  (v) {
                        setState(() => _status = v);
                        refilter();
                      }),
            ),
            const SizedBox(height: 12),
            Expanded(
              child: body(() => DataTable(
                    columns: const [
                      DataColumn(label: Text('Raised')),
                      DataColumn(label: Text('By')),
                      DataColumn(label: Text('Mobile')),
                      DataColumn(label: Text('Ride')),
                      DataColumn(label: Text('Location')),
                      DataColumn(label: Text('Status / note')),
                      DataColumn(label: Text('')),
                    ],
                    rows: [
                      for (final e in items)
                        DataRow(cells: [
                          DataCell(Text(formatPkt(e['created_at'] as String?))),
                          DataCell(Text('${e['user_name'] ?? '—'} (${e['raised_by_role'] ?? '?'})')),
                          DataCell(Text(e['user_mobile']?.toString() ?? '—')),
                          DataCell(
                            e['ride_id'] == null
                                ? const Text('—')
                                : TextButton(
                                    onPressed: () => Navigator.of(context).push(MaterialPageRoute(
                                        builder: (_) => AdminRideDetailScreen(rideId: e['ride_id'].toString()))),
                                    child: Text(statusLabel(e['ride_status']?.toString() ?? '')),
                                  ),
                          ),
                          DataCell(SelectableText(e['location'] == null
                              ? '—'
                              : '${((e['location'] as Map)['latitude'] as num).toStringAsFixed(5)}, '
                                  '${((e['location'] as Map)['longitude'] as num).toStringAsFixed(5)}')),
                          DataCell(SizedBox(
                            width: 220,
                            child: Text(e['status'] == 'OPEN' ? 'OPEN' : 'Resolved: ${e['note'] ?? ''}',
                                maxLines: 2, overflow: TextOverflow.ellipsis,
                                style: TextStyle(
                                    color: e['status'] == 'OPEN' ? Theme.of(context).colorScheme.error : null,
                                    fontWeight: e['status'] == 'OPEN' ? FontWeight.w700 : null)),
                          )),
                          DataCell(e['status'] == 'OPEN'
                              ? FilledButton.tonal(onPressed: () => _resolve(e), child: const Text('Resolve'))
                              : const SizedBox.shrink()),
                        ]),
                    ],
                  ), empty: 'No alerts.'),
            ),
          ]),
        ),
      );
}

// ==================================================================== fares and settings (FR-ADM-12)
class AdminFaresScreen extends ConsumerStatefulWidget {
  const AdminFaresScreen({super.key});

  @override
  ConsumerState<AdminFaresScreen> createState() => _AdminFaresScreenState();
}

class _AdminFaresScreenState extends ConsumerState<AdminFaresScreen> {
  Map<String, dynamic>? _fares;
  Map<String, dynamic>? _settings;
  ApiException? _error;
  final _base = TextEditingController();
  final _km = TextEditingController();
  final _minute = TextEditingController();
  final _minimum = TextEditingController();
  final Map<String, TextEditingController> _settingFields = {};
  Map<String, String> _fareErrors = const {};
  Map<String, String> _settingErrors = const {};

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    for (final c in [_base, _km, _minute, _minimum, ..._settingFields.values]) {
      c.dispose();
    }
    super.dispose();
  }

  String _num(Object? v) => v == null ? '' : ((v as num) == v.roundToDouble() ? v.round().toString() : v.toString());

  Future<void> _load() async {
    try {
      final api = ref.read(apiClientProvider);
      final fares = Map<String, dynamic>.from(await api.get('/admin/fare-config') as Map);
      final settings = Map<String, dynamic>.from(await api.get('/admin/settings') as Map);
      if (!mounted) return;
      final active = fares['active'] as Map?;
      _base.text = _num(active?['base_fare']);
      _km.text = _num(active?['per_km_rate']);
      _minute.text = _num(active?['per_minute_rate']);
      _minimum.text = _num(active?['minimum_fare']);
      for (final s in (settings['editable'] as List).cast<Map>()) {
        (_settingFields[s['key'].toString()] ??= TextEditingController()).text = s['value'].toString();
      }
      setState(() {
        _fares = fares;
        _settings = settings;
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _saveFare() async {
    double? parse(TextEditingController c) => double.tryParse(c.text.trim());
    if (!await confirmDialog(context,
        title: 'Apply new fares?',
        message: 'New bookings will use these rates. Rides already booked keep their fare.',
        confirmLabel: 'Apply')) {
      return;
    }
    try {
      await ref.read(apiClientProvider).put('/admin/fare-config', body: {
        'base_fare': parse(_base),
        'per_km_rate': parse(_km),
        'per_minute_rate': parse(_minute),
        'minimum_fare': _minimum.text.trim().isEmpty ? null : parse(_minimum),
      });
      setState(() => _fareErrors = const {});
      await _load();
      if (mounted) showSnack(context, 'Fares updated.');
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _fareErrors = e.fieldErrors);
        showSnack(context, e.message, error: true);
      }
    }
  }

  Future<void> _saveSettings() async {
    final changes = <String, int>{};
    for (final e in _settingFields.entries) {
      final v = int.tryParse(e.value.text.trim());
      if (v == null) {
        setState(() => _settingErrors = {e.key: 'Enter a whole number'});
        return;
      }
      changes[e.key] = v;
    }
    try {
      await ref.read(apiClientProvider).put('/admin/settings', body: {'settings': changes});
      setState(() => _settingErrors = const {});
      await _load();
      if (mounted) showSnack(context, 'Settings saved.');
    } on ApiException catch (e) {
      if (mounted) {
        setState(() => _settingErrors = e.fieldErrors);
        showSnack(context, e.message, error: true);
      }
    }
  }

  Widget _field(TextEditingController c, String label, {String? error, String? suffix}) => SizedBox(
        width: 200,
        child: TextField(
          controller: c,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: InputDecoration(labelText: label, errorText: error, suffixText: suffix, isDense: true),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final fares = _fares, settings = _settings;
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Fares & settings')),
      body: fares == null || settings == null
          ? (_error == null ? const LoadingView() : Padding(padding: const EdgeInsets.all(16), child: ErrorBanner(message: _error!.message, onRetry: _load)))
          : ListView(padding: const EdgeInsets.all(24), children: [
              Text('Fare rates (PKR)', style: theme.textTheme.titleLarge),
              const SizedBox(height: 4),
              const Text('Fare = base + per-km × distance + per-minute × duration, rounded to whole rupees.'),
              const SizedBox(height: 16),
              Wrap(spacing: 16, runSpacing: 16, children: [
                _field(_base, 'Base fare', error: _fareErrors['base_fare'], suffix: 'PKR'),
                _field(_km, 'Per km', error: _fareErrors['per_km_rate'], suffix: 'PKR'),
                _field(_minute, 'Per minute', error: _fareErrors['per_minute_rate'], suffix: 'PKR'),
                _field(_minimum, 'Minimum fare (optional)', error: _fareErrors['minimum_fare'], suffix: 'PKR'),
              ]),
              const SizedBox(height: 12),
              Align(alignment: Alignment.centerLeft, child: SizedBox(width: 200, child: BusyButton(label: 'Apply fares', onPressed: _saveFare))),
              const SizedBox(height: 12),
              ExpansionTile(
                tilePadding: EdgeInsets.zero,
                title: const Text('Fare history'),
                children: [
                  for (final f in (fares['history'] as List).cast<Map>())
                    ListTile(
                      dense: true,
                      title: Text('Base ${_num(f['base_fare'])} · ${_num(f['per_km_rate'])}/km · ${_num(f['per_minute_rate'])}/min'
                          '${f['minimum_fare'] == null ? '' : ' · min ${_num(f['minimum_fare'])}'}'),
                      subtitle: Text(formatPkt(f['created_at'] as String?)),
                      trailing: f['is_active'] == true ? const StatusChip(status: 'ACTIVE') : null,
                    ),
                ],
              ),
              const Divider(height: 48),
              Text('Dispatch settings', style: theme.textTheme.titleLarge),
              const SizedBox(height: 16),
              Wrap(spacing: 16, runSpacing: 16, children: [
                for (final s in (settings['editable'] as List).cast<Map>())
                  SizedBox(
                    width: 260,
                    child: TextField(
                      controller: _settingFields[s['key'].toString()],
                      keyboardType: TextInputType.number,
                      decoration: InputDecoration(
                        labelText: s['label'].toString(),
                        helperText: '${s['min']} – ${s['max']}',
                        errorText: _settingErrors[s['key'].toString()],
                        isDense: true,
                      ),
                    ),
                  ),
              ]),
              const SizedBox(height: 12),
              Align(alignment: Alignment.centerLeft, child: SizedBox(width: 200, child: BusyButton(label: 'Save settings', onPressed: _saveSettings))),
              const SizedBox(height: 16),
              Text('Service area: lat ${(settings['service_area'] as Map)['min_lat']}–${(settings['service_area'] as Map)['max_lat']}, '
                  'lng ${(settings['service_area'] as Map)['min_lng']}–${(settings['service_area'] as Map)['max_lng']} '
                  '(Islamabad & Rawalpindi)', style: theme.textTheme.bodySmall),
            ]),
    );
  }
}

// ==================================================================== audit log (FR-ADM-13)
class AdminAuditScreen extends ConsumerStatefulWidget {
  const AdminAuditScreen({super.key});

  @override
  ConsumerState<AdminAuditScreen> createState() => _AdminAuditScreenState();
}

class _AdminAuditScreenState extends ConsumerState<AdminAuditScreen> with _Paged<AdminAuditScreen> {
  @override
  String get endpoint => '/admin/audit-logs';

  @override
  Map<String, dynamic> get filters => const {};

  @override
  void initState() {
    super.initState();
    load();
  }

  String _details(Object? d) {
    if (d is! Map || d.isEmpty) return '';
    return d.entries.map((e) => '${e.key}: ${e.value}').join(' · ');
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Audit log'), actions: [
          IconButton(tooltip: 'Refresh', onPressed: load, icon: const Icon(Icons.refresh)),
        ]),
        body: Padding(
          padding: const EdgeInsets.all(16),
          child: body(() => DataTable(
                columns: const [
                  DataColumn(label: Text('When')),
                  DataColumn(label: Text('Admin')),
                  DataColumn(label: Text('Action')),
                  DataColumn(label: Text('Target')),
                  DataColumn(label: Text('Details')),
                ],
                rows: [
                  for (final a in items)
                    DataRow(cells: [
                      DataCell(Text(formatPkt(a['created_at'] as String?))),
                      DataCell(Text(a['admin_name']?.toString() ?? '—')),
                      DataCell(Text(a['action'].toString().replaceAll('_', ' '))),
                      DataCell(Text('${a['target_type'] ?? ''}')),
                      DataCell(SizedBox(
                        width: 420,
                        child: Tooltip(
                          message: _details(a['details']),
                          child: Text(_details(a['details']), maxLines: 2, overflow: TextOverflow.ellipsis),
                        ),
                      )),
                    ]),
                ],
              ), empty: 'No admin actions yet.'),
        ),
      );
}
