import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:latlong2/latlong.dart';

import '../../core/errors.dart';
import '../../core/format.dart';
import '../../core/providers.dart';
import '../../shared/widgets.dart';
import 'ride_common.dart';

/// S-06/S-07 Rider trip: searching → driver assigned → arrived → on trip → receipt
/// (FR-BKG-11/12, FR-RST-06, FR-HST-03). Polls GET /rides/{id} every 5 s.
class RiderTripScreen extends ConsumerStatefulWidget {
  const RiderTripScreen({super.key, required this.rideId, this.initial});

  final String rideId;
  final Map<String, dynamic>? initial;

  @override
  ConsumerState<RiderTripScreen> createState() => _RiderTripScreenState();
}

class _RiderTripScreenState extends ConsumerState<RiderTripScreen> {
  late final Poller _poller = Poller(const Duration(seconds: 5), _load);
  Map<String, dynamic>? _ride;
  ApiException? _error;
  bool _askedRating = false;

  static const _terminal = {'COMPLETED', 'CANCELLED', 'NO_DRIVER_FOUND'};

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
      final ride = Map<String, dynamic>.from(data as Map);
      setState(() {
        _ride = ride;
        _error = null;
      });
      if (_terminal.contains(ride['status'])) {
        _poller.stop();
        _maybeAskRating(ride);
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  void _maybeAskRating(Map ride) {
    if (_askedRating || ride['status'] != 'COMPLETED' || ride['my_rating'] != null) return;
    _askedRating = true;
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      if (!mounted) return;
      if (await showRatingDialog(context, ref.read(apiClientProvider), widget.rideId, 'driver')) {
        if (mounted) showSnack(context, 'Thanks for your rating!');
        await _load();
      }
    });
  }

  Future<void> _cancel() async {
    final reason = await askCancelReason(context);
    if (reason == null || !mounted) return;
    try {
      final data = await ref.read(apiClientProvider).post('/rides/${widget.rideId}/cancel',
          body: {if (reason.isNotEmpty) 'reason': reason});
      if (!mounted) return;
      _poller.stop();
      setState(() => _ride = Map<String, dynamic>.from(data as Map));
    } on ApiException catch (e) {
      if (mounted) showSnack(context, e.message, error: true);
      await _load();
    }
  }

  @override
  Widget build(BuildContext context) {
    final ride = _ride;
    if (ride == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Your ride')),
        body: _error == null ? const LoadingView() : Center(child: ErrorBanner(message: _error!.message, onRetry: _load)),
      );
    }
    final status = ride['status'].toString();
    final driver = ride['driver'] as Map?;
    final loc = driver?['location'] as Map?;
    final LatLng? driverPoint = loc == null ? null : pointOf(loc);
    final active = !_terminal.contains(status);
    final canCancel = const {'REQUESTED', 'ACCEPTED', 'ARRIVED'}.contains(status);
    final canSos = const {'ACCEPTED', 'ARRIVED', 'STARTED'}.contains(status);
    final cancellation = ride['cancellation'] as Map?;
    String? extra;
    if (status == 'CANCELLED' && cancellation != null) {
      extra = 'Cancelled by ${cancellation['cancelled_by_role'] ?? 'someone'}'
          '${cancellation['reason'] == null ? '' : ': ${cancellation['reason']}'}';
    }

    return PopScope(
      canPop: !active,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) showSnack(context, 'Your ride is in progress. Cancel it first to leave this screen.');
      },
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Your ride'),
          automaticallyImplyLeading: !active,
          actions: [
            if (canSos)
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
          Positioned.fill(child: TripMap(ride: ride, driver: driverPoint, bottomPadding: 320)),
          Positioned(left: 12, right: 12, top: 12, child: StatusBanner(status: status, asDriver: false, extra: extra)),
          Positioned(
            left: 12,
            right: 12,
            bottom: 12,
            child: Card(
              elevation: 3,
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  if (_error != null && active) ...[
                    Text('Connection problem – retrying…', style: TextStyle(color: Theme.of(context).colorScheme.error)),
                    const SizedBox(height: 8),
                  ],
                  if (driver != null) ...[PersonCard(person: driver, label: 'Your driver'), const Divider(height: 24)],
                  if (status == 'COMPLETED') ...[
                    FareReceipt(fare: ride['fare'] as Map),
                    const SizedBox(height: 8),
                    if (ride['my_rating'] != null)
                      Text('You rated ${(ride['my_rating'] as Map)['stars']} ★', textAlign: TextAlign.center)
                    else
                      OutlinedButton.icon(
                        onPressed: () async {
                          if (await showRatingDialog(context, ref.read(apiClientProvider), widget.rideId, 'driver')) {
                            await _load();
                          }
                        },
                        icon: const Icon(Icons.star_border),
                        label: const Text('Rate your driver'),
                      ),
                  ] else
                    TripSummary(ride: ride),
                  const SizedBox(height: 12),
                  if (canCancel)
                    OutlinedButton.icon(
                      style: OutlinedButton.styleFrom(
                          foregroundColor: Theme.of(context).colorScheme.error, minimumSize: const Size(64, 48)),
                      onPressed: _cancel,
                      icon: const Icon(Icons.close),
                      label: const Text('Cancel ride'),
                    ),
                  if (!active)
                    FilledButton(
                      style: FilledButton.styleFrom(minimumSize: const Size(64, 48)),
                      onPressed: () => Navigator.pop(context, status != 'COMPLETED'),
                      child: Text(status == 'COMPLETED' ? 'Done' : 'Book again'),
                    ),
                  if (status == 'REQUESTED')
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text('Requested ${formatPkt((ride['timestamps'] as Map)['requested_at'] as String?)}',
                          textAlign: TextAlign.center, style: Theme.of(context).textTheme.bodySmall),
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
