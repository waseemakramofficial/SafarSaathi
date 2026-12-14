import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/errors.dart';
import '../core/format.dart';
import '../core/providers.dart';
import '../shared/widgets.dart';

/// S-16 Admin home: summary counters (FR-ADM-02).
class AdminHomeScreen extends ConsumerStatefulWidget {
  const AdminHomeScreen({super.key, this.onOpenQueue, this.onOpenSos});

  final VoidCallback? onOpenQueue;
  final VoidCallback? onOpenSos;

  @override
  ConsumerState<AdminHomeScreen> createState() => _AdminHomeScreenState();
}

class _AdminHomeScreenState extends ConsumerState<AdminHomeScreen> {
  Map<String, dynamic>? _summary;
  Map<String, dynamic>? _analytics;
  ApiException? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final api = ref.read(apiClientProvider);
      final data = await api.get('/admin/dashboard/summary');
      final analytics = await api.get('/admin/analytics', query: {'days': 14});
      if (mounted) {
        setState(() {
          _summary = Map<String, dynamic>.from(data as Map);
          _analytics = Map<String, dynamic>.from(analytics as Map);
          _error = null;
        });
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = _summary;
    return Scaffold(
      appBar: AppBar(title: const Text('Dashboard'), actions: [
        IconButton(tooltip: 'Refresh', onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: s == null
          ? (_error == null
              ? const LoadingView()
              : Padding(padding: const EdgeInsets.all(16), child: ErrorBanner(message: _error!.message, onRetry: _load)))
          : ListView(padding: const EdgeInsets.all(24), children: [
              if (_error != null) ErrorBanner(message: _error!.message, onRetry: _load),
              Wrap(spacing: 16, runSpacing: 16, children: [
                _Counter('Total users', s['total_users'], Icons.people),
                _Counter('Riders', s['total_riders'], Icons.person_pin_circle),
                _Counter('Drivers', s['total_drivers'], Icons.drive_eta),
                _Counter('Verified drivers', s['verified_drivers'], Icons.verified),
                _Counter('Pending documents', s['pending_documents'], Icons.pending_actions,
                    highlight: (s['pending_documents'] as num? ?? 0) > 0, onTap: widget.onOpenQueue),
                _Counter('Rides today', s['rides_today'], Icons.today),
                if (_analytics != null) ...[
                  _Counter('Drivers online', _analytics!['drivers_online'], Icons.wifi_tethering),
                  _Counter('Open SOS alerts', _analytics!['open_sos'], Icons.sos,
                      highlight: (_analytics!['open_sos'] as num? ?? 0) > 0, onTap: widget.onOpenSos),
                ],
              ]),
              if (_analytics != null) ...[
                const SizedBox(height: 32),
                Text('Last 14 days', style: Theme.of(context).textTheme.titleLarge),
                const SizedBox(height: 8),
                _AnalyticsPanel(a: _analytics!),
              ],
              const SizedBox(height: 32),
              Text('Rides by status', style: Theme.of(context).textTheme.titleLarge),
              const SizedBox(height: 8),
              Card(
                child: DataTable(
                  columns: const [DataColumn(label: Text('Status')), DataColumn(label: Text('Rides'), numeric: true)],
                  rows: [
                    for (final e in (s['rides_by_status'] as Map).entries)
                      DataRow(cells: [DataCell(Text(e.key.toString())), DataCell(Text(e.value.toString()))]),
                  ],
                ),
              ),
            ]),
    );
  }
}

class _Counter extends StatelessWidget {
  const _Counter(this.label, this.value, this.icon, {this.highlight = false, this.onTap});

  final String label;
  final Object? value;
  final IconData icon;
  final bool highlight;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return SizedBox(
      width: 220,
      child: Card(
        color: highlight ? scheme.primaryContainer : null,
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(12),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(children: [
              Icon(icon, size: 32, color: scheme.primary),
              const SizedBox(width: 16),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${value ?? 0}', style: Theme.of(context).textTheme.headlineSmall),
                  Text(label),
                ]),
              ),
            ]),
          ),
        ),
      ),
    );
  }
}


/// Rides per day (stacked: completed / cancelled / other) plus headline rates.
class _AnalyticsPanel extends StatelessWidget {
  const _AnalyticsPanel({required this.a});

  final Map<String, dynamic> a;

  String _pct(Object? v) => v == null ? '—' : '${(v as num).toStringAsFixed(1)}%';

  @override
  Widget build(BuildContext context) {
    final days = (a['rides_per_day'] as List).cast<Map>();
    final maxTotal = days.fold<num>(1, (m, d) => (d['total'] as num) > m ? d['total'] as num : m);
    final theme = Theme.of(context);
    Widget stat(String label, String value) => Padding(
          padding: const EdgeInsets.only(right: 32),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(value, style: theme.textTheme.titleLarge),
            Text(label, style: theme.textTheme.bodySmall),
          ]),
        );
    Widget legend(Color c, String label) => Row(mainAxisSize: MainAxisSize.min, children: [
          Container(width: 12, height: 12, color: c),
          const SizedBox(width: 6),
          Text(label),
          const SizedBox(width: 16),
        ]);
    final completed = Colors.green.shade600, cancelled = Colors.red.shade400, other = Colors.blueGrey.shade300;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(runSpacing: 12, children: [
            stat('Rides', '${a['total_rides']}'),
            stat('Completion rate', _pct(a['completion_rate'])),
            stat('Cancellation rate', _pct(a['cancellation_rate'])),
            stat('No driver found', _pct(a['no_driver_rate'])),
            stat('Average fare', a['average_fare'] == null ? '—' : formatPkr(a['average_fare'] as num)),
            stat('Completed fares', formatPkr(a['revenue_completed'] as num)),
          ]),
          const SizedBox(height: 24),
          SizedBox(
            height: 180,
            child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
              for (final d in days)
                Expanded(
                  child: Tooltip(
                    message: '${d['date']}: ${d['total']} rides (${d['completed']} completed, ${d['cancelled']} cancelled)',
                    child: Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 3),
                      child: Column(mainAxisAlignment: MainAxisAlignment.end, children: [
                        Text('${d['total']}', style: theme.textTheme.labelSmall),
                        const SizedBox(height: 2),
                        _bar(150 * ((d['total'] as num) - (d['completed'] as num) - (d['cancelled'] as num)) / maxTotal, other),
                        _bar(150 * (d['cancelled'] as num) / maxTotal, cancelled),
                        _bar(150 * (d['completed'] as num) / maxTotal, completed),
                      ]),
                    ),
                  ),
                ),
            ]),
          ),
          const Divider(height: 1),
          const SizedBox(height: 4),
          Row(children: [
            for (final d in days)
              Expanded(
                child: Text(d['date'].toString().substring(8), textAlign: TextAlign.center, style: theme.textTheme.labelSmall),
              ),
          ]),
          const SizedBox(height: 12),
          Wrap(children: [legend(completed, 'Completed'), legend(cancelled, 'Cancelled'), legend(other, 'Other')]),
        ]),
      ),
    );
  }

  Widget _bar(num height, Color color) => Container(height: height.toDouble(), color: color);
}
