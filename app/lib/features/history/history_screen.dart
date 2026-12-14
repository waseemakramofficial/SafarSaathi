import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors.dart';
import '../../core/format.dart';
import '../../core/providers.dart';
import '../../shared/widgets.dart';
import '../ride/ride_common.dart';

/// S-08 Ride history (FR-HST-01..05): newest first, filter by status, paged by 20.
class HistoryScreen extends ConsumerStatefulWidget {
  const HistoryScreen({super.key});

  @override
  ConsumerState<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends ConsumerState<HistoryScreen> {
  static const _pageSize = 20;
  String _role = 'rider';
  String? _status;
  final List<Map<String, dynamic>> _items = [];
  int _page = 1;
  int _total = 0;
  bool _loading = false;
  ApiException? _error;

  @override
  void initState() {
    super.initState();
    _role = ref.read(sessionProvider).mode == 'driver' ? 'driver' : 'rider';
    _reload();
  }

  Future<void> _reload() async {
    _items.clear();
    _page = 1;
    await _fetch();
  }

  Future<void> _fetch() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final body = await ref.read(apiClientProvider).getPage('/rides/history', query: {
        'role': _role,
        if (_status != null) 'status': _status,
        'page': _page,
        'page_size': _pageSize,
      });
      if (!mounted) return;
      setState(() {
        _items.addAll((body['data'] as List).map((e) => Map<String, dynamic>.from(e as Map)));
        _total = ((body['meta'] as Map)['total'] as num).toInt();
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Trips')),
      body: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (session.isDriver)
              SegmentedButton<String>(
                segments: const [
                  ButtonSegment(value: 'rider', label: Text('As rider'), icon: Icon(Icons.person_pin_circle)),
                  ButtonSegment(value: 'driver', label: Text('As driver'), icon: Icon(Icons.drive_eta)),
                ],
                selected: {_role},
                onSelectionChanged: (s) {
                  setState(() => _role = s.first);
                  _reload();
                },
              ),
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(children: [
                for (final s in const [null, 'COMPLETED', 'CANCELLED', 'NO_DRIVER_FOUND'])
                  Padding(
                    padding: const EdgeInsets.only(right: 8, top: 8),
                    child: ChoiceChip(
                      label: Text(s == null ? 'All' : statusLabel(s)),
                      selected: _status == s,
                      onSelected: (_) {
                        setState(() => _status = s);
                        _reload();
                      },
                    ),
                  ),
              ]),
            ),
          ]),
        ),
        Expanded(child: _list()),
      ]),
    );
  }

  Widget _list() {
    if (_error != null && _items.isEmpty) {
      return Center(child: Padding(padding: const EdgeInsets.all(16), child: ErrorBanner(message: _error!.message, onRetry: _reload)));
    }
    if (_loading && _items.isEmpty) return const LoadingView();
    if (_items.isEmpty) {
      return RefreshIndicator(
        onRefresh: _reload,
        child: ListView(children: const [SizedBox(height: 80), EmptyView(message: 'No trips yet.', icon: Icons.receipt_long)]),
      );
    }
    final more = _items.length < _total;
    return RefreshIndicator(
      onRefresh: _reload,
      child: ListView.separated(
        padding: const EdgeInsets.all(12),
        itemCount: _items.length + (more ? 1 : 0),
        separatorBuilder: (_, __) => const SizedBox(height: 8),
        itemBuilder: (context, i) {
          if (i == _items.length) {
            return Center(
              child: TextButton(
                onPressed: _loading
                    ? null
                    : () {
                        _page++;
                        _fetch();
                      },
                child: Text(_loading ? 'Loading…' : 'Load more'),
              ),
            );
          }
          final r = _items[i];
          final status = r['status'].toString();
          return Card(
            child: ListTile(
              onTap: () async {
                await Navigator.of(context).push(MaterialPageRoute(builder: (_) => RideDetailScreen(rideId: r['id'].toString())));
              },
              title: Text('${r['pickup_address'] ?? 'Pickup'} → ${r['destination_address'] ?? 'Destination'}',
                  maxLines: 2, overflow: TextOverflow.ellipsis),
              subtitle: Text('${formatPkt(r['requested_at'] as String?)}'
                  '${r['counterpart_name'] == null ? '' : ' · ${r['counterpart_name']}'}\n'
                  '${formatDistance(r['distance_meters'] as num)} · ${statusLabel(status)}'),
              isThreeLine: true,
              trailing: Text(formatPkr(r['fare_total'] as num),
                  style: TextStyle(fontWeight: FontWeight.w700, color: statusColor(status))),
            ),
          );
        },
      ),
    );
  }
}

/// S-09 Ride receipt: route, people, itemised fare, timeline, rating (FR-HST-03).
class RideDetailScreen extends ConsumerStatefulWidget {
  const RideDetailScreen({super.key, required this.rideId});

  final String rideId;

  @override
  ConsumerState<RideDetailScreen> createState() => _RideDetailScreenState();
}

class _RideDetailScreenState extends ConsumerState<RideDetailScreen> {
  Map<String, dynamic>? _ride;
  ApiException? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final data = await ref.read(apiClientProvider).get('/rides/${widget.rideId}');
      if (mounted) setState(() => _ride = Map<String, dynamic>.from(data as Map));
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final ride = _ride;
    return Scaffold(
      appBar: AppBar(title: const Text('Trip details')),
      body: ride == null
          ? (_error == null ? const LoadingView() : Center(child: ErrorBanner(message: _error!.message, onRetry: _load)))
          : ListView(children: [
              SizedBox(height: 220, child: TripMap(ride: ride, bottomPadding: 30)),
              Padding(
                padding: const EdgeInsets.all(16),
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Row(children: [
                    Expanded(child: Text(statusLabel(ride['status'].toString()), style: Theme.of(context).textTheme.titleLarge)),
                    Text(formatPkt((ride['timestamps'] as Map)['requested_at'] as String?)),
                  ]),
                  const SizedBox(height: 12),
                  TripSummary(ride: ride),
                  const Divider(height: 32),
                  if (ride['viewer_role'] == 'rider' && ride['driver'] != null)
                    PersonCard(person: ride['driver'] as Map, label: 'Driver'),
                  if (ride['viewer_role'] == 'driver' && ride['rider'] != null)
                    PersonCard(person: ride['rider'] as Map, label: 'Rider'),
                  const SizedBox(height: 16),
                  FareReceipt(fare: ride['fare'] as Map),
                  if (ride['cancellation'] != null) ...[
                    const SizedBox(height: 12),
                    Text('Cancelled by ${(ride['cancellation'] as Map)['cancelled_by_role'] ?? '—'}'
                        '${(ride['cancellation'] as Map)['reason'] == null ? '' : ': ${(ride['cancellation'] as Map)['reason']}'}'),
                  ],
                  const Divider(height: 32),
                  Text('Timeline', style: Theme.of(context).textTheme.titleMedium),
                  RideTimeline(history: (ride['status_history'] as List?) ?? const []),
                  if (ride['status'] == 'COMPLETED') ...[
                    const SizedBox(height: 8),
                    if (ride['my_rating'] != null)
                      Text('Your rating: ${(ride['my_rating'] as Map)['stars']} ★')
                    else
                      OutlinedButton.icon(
                        onPressed: () async {
                          final who = ride['viewer_role'] == 'driver' ? 'rider' : 'driver';
                          if (await showRatingDialog(context, ref.read(apiClientProvider), widget.rideId, who)) {
                            await _load();
                          }
                        },
                        icon: const Icon(Icons.star_border),
                        label: const Text('Rate this trip'),
                      ),
                  ],
                ]),
              ),
            ]),
    );
  }
}
