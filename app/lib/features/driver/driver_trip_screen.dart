import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:latlong2/latlong.dart';

import '../../core/errors.dart';
import '../../core/providers.dart';
import '../../shared/widgets.dart';
import '../ride/ride_common.dart';

/// S-13 Driver trip: arrived → start → complete, cancel before start, SOS, rate the rider
/// (FR-RST-03..05). Polls the ride every 5 s so a rider cancellation shows up.
class DriverTripScreen extends ConsumerStatefulWidget {
  const DriverTripScreen({super.key, required this.rideId, this.initial, this.position});

  final String rideId;
  final Map<String, dynamic>? initial;

  /// Current driver position (kept fresh by the driver home screen).
  final LatLng? Function()? position;

  @override
  ConsumerState<DriverTripScreen> createState() => _DriverTripScreenState();
}

class _DriverTripScreenState extends ConsumerState<DriverTripScreen> {
  late final Poller _poller = Poller(const Duration(seconds: 5), _load);
  Map<String, dynamic>? _ride;
  ApiException? _error;
  bool _askedRating = false;

  static const _terminal = {'COMPLETED', 'CANCELLED', 'NO_DRIVER_FOUND'};
  static const _next = {
    'ACCEPTED': ('arrived', 'I have arrived', Icons.place),
    'ARRIVED': ('start', 'Start trip', Icons.play_arrow),
    'STARTED': ('complete', 'Complete trip', Icons.flag),
  };

  @override
  void initState() {
    super.initState();
    _ride = widget.initial;
    _poller.start();
  }

  @override
  void dispose() {
    _poller.stop();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final data = await ref.read(apiClientProvider).get('/rides/${widget.rideId}');
      if (!mounted) return;
      _apply(Map<String, dynamic>.from(data as Map));
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  void _apply(Map<String, dynamic> ride) {
    setState(() {
      _ride = ride;
      _error = null;
    });
    if (_terminal.contains(ride['status'])) {
      _poller.stop();
      if (ride['status'] == 'COMPLETED' && ride['my_rating'] == null && !_askedRating) {
        _askedRating = true;
        WidgetsBinding.instance.addPostFrameCallback((_) async {
          if (mounted && await showRatingDialog(context, ref.read(apiClientProvider), widget.rideId, 'rider')) {
            await _load();
          }
        });
      }
    }
  }

  Future<void> _step(String action) async {
    try {
      final data = await ref.read(apiClientProvider).post('/rides/${widget.rideId}/$action');
      if (mounted) _apply(Map<String, dynamic>.from(data as Map));
    } on ApiException catch (e) {
      if (mounted) showSnack(context, e.message, error: true);
      await _load();
    }
  }

  Future<void> _cancel() async {
    final reason = await askCancelReason(context);
    if (reason == null || !mounted) return;
    try {
      final data = await ref.read(apiClientProvider).post('/rides/${widget.rideId}/cancel',
          body: {if (reason.isNotEmpty) 'reason': reason});
      if (mounted) _apply(Map<String, dynamic>.from(data as Map));
    } on ApiException catch (e) {
      if (mounted) showSnack(context, e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final ride = _ride;
    if (ride == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Current trip')),
        body: _error == null ? const LoadingView() : Center(child: ErrorBanner(message: _error!.message, onRetry: _load)),
      );
    }
    final status = ride['status'].toString();
    final active = !_terminal.contains(status);
    final next = _next[status];
    final rider = ride['rider'] as Map?;
    final cancellation = ride['cancellation'] as Map?;
    final extra = status == 'CANCELLED' && cancellation != null
        ? 'Cancelled by ${cancellation['cancelled_by_role'] ?? 'someone'}'
            '${cancellation['reason'] == null ? '' : ': ${cancellation['reason']}'}'
        : null;

    return PopScope(
      canPop: !active,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) showSnack(context, 'Finish or cancel the trip first.');
      },
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Current trip'),
          automaticallyImplyLeading: !active,
          actions: [
            if (active && status != 'REQUESTED')
              Padding(
                padding: const EdgeInsets.only(right: 8),
                child: FilledButton.icon(
                  style: FilledButton.styleFrom(backgroundColor: Theme.of(context).colorScheme.error),
                  onPressed: () => raiseSos(context, ref.read(apiClientProvider), widget.rideId),
                  icon: const Icon(Icons.sos),
                  label: const Text('SOS'),
                ),
              ),
          ],
        ),
        body: Stack(children: [
          Positioned.fill(child: TripMap(ride: ride, driver: widget.position?.call(), bottomPadding: 300)),
          Positioned(left: 12, right: 12, top: 12, child: StatusBanner(status: status, asDriver: true, extra: extra)),
          Positioned(
            left: 12,
            right: 12,
            bottom: 12,
            child: Card(
              elevation: 3,
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  if (rider != null) ...[PersonCard(person: rider, label: 'Rider'), const Divider(height: 24)],
                  if (status == 'COMPLETED') ...[
                    FareReceipt(fare: ride['fare'] as Map),
                    const SizedBox(height: 8),
                    Text('Collect ${((ride['fare'] as Map)['total'] as num).round()} PKR in cash.',
                        textAlign: TextAlign.center, style: Theme.of(context).textTheme.titleMedium),
                  ] else
                    TripSummary(ride: ride),
                  const SizedBox(height: 12),
                  if (next != null) BusyButton(label: next.$2, icon: next.$3, onPressed: () => _step(next.$1)),
                  if (status == 'ACCEPTED' || status == 'ARRIVED') ...[
                    const SizedBox(height: 8),
                    TextButton(
                      style: TextButton.styleFrom(foregroundColor: Theme.of(context).colorScheme.error),
                      onPressed: _cancel,
                      child: const Text('Cancel ride'),
                    ),
                  ],
                  if (!active)
                    FilledButton(
                      style: FilledButton.styleFrom(minimumSize: const Size(64, 48)),
                      onPressed: () => Navigator.pop(context),
                      child: const Text('Back to driving'),
                    ),
                ]),
              ),
            ),
          ),
        ]),
      ),
    );
  }
}
