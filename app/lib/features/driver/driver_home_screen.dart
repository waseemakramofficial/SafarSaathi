import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:latlong2/latlong.dart';

import '../../core/config.dart';
import '../../core/errors.dart';
import '../../core/format.dart';
import '../../core/providers.dart';
import '../../shared/widgets.dart';
import '../ride/ride_common.dart';
import 'driver_trip_screen.dart';

/// S-12 Driver home (FR-DRV-01..03, 07..09, 13): go online, send location every 10 s,
/// poll for offers every 5 s, accept or decline within the countdown.
///
/// Where GPS is unavailable (e.g. Chrome without permission) the driver can tap the map
/// to set a test position – handy for demos on one laptop.
class DriverHomeScreen extends ConsumerStatefulWidget {
  const DriverHomeScreen({super.key});

  @override
  ConsumerState<DriverHomeScreen> createState() => _DriverHomeScreenState();
}

class _DriverHomeScreenState extends ConsumerState<DriverHomeScreen> {
  late final Poller _offerPoller = Poller(const Duration(seconds: 5), _pollOffer);
  late final Poller _locationPoller = Poller(const Duration(seconds: 10), _sendLocation);
  Timer? _countdown;
  final MapController _map = MapController();
  bool _mapReady = false;

  bool _loading = true;
  bool _online = false;
  bool _manualLocation = false; // true once the driver tapped the map
  LatLng? _position;
  DateTime? _lastSent;
  Map<String, dynamic>? _status;
  Map<String, dynamic>? _offer;
  int _secondsLeft = 0;
  String? _problem;
  bool _openingTrip = false;
  Object? _fittedOffer; // the map is fitted once per offer, so the driver can still pan

  @override
  void initState() {
    super.initState();
    _init();
  }

  @override
  void dispose() {
    _offerPoller.stop();
    _locationPoller.stop();
    _countdown?.cancel();
    super.dispose();
  }

  Future<void> _init() async {
    final api = ref.read(apiClientProvider);
    try {
      final active = await api.get('/rides/active');
      if (active is Map && active['viewer_role'] == 'driver') {
        _openTrip(Map<String, dynamic>.from(active));
      }
      final status = Map<String, dynamic>.from(await api.get('/driver/status') as Map);
      if (!mounted) return;
      setState(() {
        _status = status;
        _online = status['is_available'] == true;
      });
      if (_online) _startLoops();
    } on ApiException catch (e) {
      if (mounted && e.statusCode != 403) setState(() => _problem = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _startLoops() {
    _locationPoller.start();
    _offerPoller.start();
  }

  void _stopLoops() {
    _offerPoller.stop();
    _locationPoller.stop();
    _countdown?.cancel();
  }

  // ------------------------------------------------------------------ online / offline
  Future<void> _toggle(bool value) async {
    final api = ref.read(apiClientProvider);
    try {
      if (value) {
        _position ??= await currentPosition();
        await api.put('/driver/availability', body: {'is_available': true});
        if (!mounted) return;
        setState(() {
          _online = true;
          _problem = _position == null ? 'Location is off. Tap the map to set your position.' : null;
        });
        _startLoops();
      } else {
        _stopLoops();
        await api.put('/driver/availability', body: {'is_available': false});
        if (!mounted) return;
        setState(() {
          _online = false;
          _offer = null;
        });
      }
    } on ApiException catch (e) {
      if (mounted) showSnack(context, e.message, error: true);
    }
  }

  // ------------------------------------------------------------------ location (FR-DRV-03)
  Future<void> _sendLocation() async {
    if (!_manualLocation) {
      final gps = await currentPosition();
      if (gps != null) _position = gps;
    }
    final p = _position;
    if (p == null) return;
    try {
      await ref.read(apiClientProvider).put('/driver/location', body: {'latitude': p.latitude, 'longitude': p.longitude});
      if (mounted) {
        setState(() {
          _lastSent = DateTime.now();
          if (_problem?.startsWith('Location') ?? false) _problem = null;
        });
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _problem = e.message);
    }
  }

  void _onMapTap(LatLng point) {
    setState(() {
      _position = point;
      _manualLocation = true;
    });
    if (_online) _sendLocation();
  }

  // ------------------------------------------------------------------ offers (FR-DRV-07..09)
  Future<void> _pollOffer() async {
    final data = await ref.read(apiClientProvider).get('/driver/offers/current');
    if (!mounted) return;
    final offer = data == null ? null : Map<String, dynamic>.from(data as Map);
    final changed = offer?['offer_id'] != _offer?['offer_id'];
    setState(() => _offer = offer);
    if (offer != null && changed) {
      _secondsLeft = (offer['seconds_remaining'] as num).toInt();
      _countdown?.cancel();
      _countdown = Timer.periodic(const Duration(seconds: 1), (t) {
        if (!mounted) {
          t.cancel();
          return;
        }
        setState(() => _secondsLeft = (_secondsLeft - 1).clamp(0, 999));
        if (_secondsLeft == 0) {
          t.cancel();
          setState(() => _offer = null); // the server moves it on at the next poll
        }
      });
    }
    if (offer == null) _countdown?.cancel();
  }

  Future<void> _accept() async {
    final offer = _offer;
    if (offer == null) return;
    try {
      final ride = await ref.read(apiClientProvider).post('/driver/offers/${offer['offer_id']}/accept');
      _countdown?.cancel();
      if (!mounted) return;
      setState(() => _offer = null);
      _openTrip(Map<String, dynamic>.from(ride as Map));
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _offer = null);
      showSnack(context, e.message, error: true);
    }
  }

  Future<void> _decline() async {
    final offer = _offer;
    if (offer == null) return;
    _countdown?.cancel();
    setState(() => _offer = null);
    try {
      await ref.read(apiClientProvider).post('/driver/offers/${offer['offer_id']}/reject');
    } on ApiException catch (e) {
      if (mounted) showSnack(context, e.message, error: true);
    }
  }

  Future<void> _openTrip(Map<String, dynamic> ride) async {
    if (_openingTrip) return;
    _openingTrip = true;
    _offerPoller.stop(); // one ride at a time; location keeps flowing during the trip
    _locationPoller.start();
    await Navigator.of(context).push(MaterialPageRoute(
      builder: (_) => DriverTripScreen(rideId: ride['id'].toString(), initial: ride, position: () => _position),
    ));
    _openingTrip = false;
    if (!mounted) return;
    // after the trip the driver stays online (still available) unless they went offline
    try {
      final status = Map<String, dynamic>.from(await ref.read(apiClientProvider).get('/driver/status') as Map);
      if (!mounted) return;
      setState(() {
        _status = status;
        _online = status['is_available'] == true;
      });
    } on ApiException {
      // keep the previous state
    }
    if (_online) {
      _startLoops();
    } else {
      _stopLoops();
    }
  }

  // ------------------------------------------------------------------ UI
  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    final driver = session.me?['driver'] as Map?;
    final verificationStatus = (driver?['status'] ?? 'NOT_SUBMITTED').toString();
    final verified = verificationStatus == 'VERIFIED';
    if (_loading) return const Scaffold(body: LoadingView());

    if (!verified) {
      return Scaffold(
        appBar: AppBar(title: const Text('Drive')),
        body: RefreshIndicator(
          onRefresh: () => session.reloadMe(),
          child: ListView(padding: const EdgeInsets.all(16), children: [
            Card(
              child: ListTile(
                leading: const Icon(Icons.pending_actions),
                title: const Text('Driver status'),
                subtitle: const Text('Only verified drivers can go online. Open Documents to finish verification.'),
                trailing: StatusChip(status: verificationStatus),
              ),
            ),
          ]),
        ),
      );
    }

    final center = _position ?? const LatLng(AppConfig.defaultLatitude, AppConfig.defaultLongitude);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Drive'),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: 12),
            child: Center(child: Text(ratingText(_status?['rating'] as Map?), style: TextStyle(color: Colors.amber.shade900))),
          ),
        ],
      ),
      body: Stack(children: [
        Positioned.fill(
          child: FlutterMap(
            mapController: _map,
            options: MapOptions(
              initialCenter: center,
              initialZoom: 14,
              onMapReady: () => _mapReady = true,
              onTap: (_, p) => _onMapTap(p),
            ),
            children: [
              TileLayer(
                urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                userAgentPackageName: 'com.example.safarsaathi',
              ),
              if (_offer != null) ..._offerLayers(_offer!),
              MarkerLayer(markers: [
                if (_position != null)
                  Marker(
                    point: _position!,
                    width: 40,
                    height: 40,
                    child: Container(
                      decoration: BoxDecoration(
                        color: _online ? Colors.green.shade700 : Colors.grey.shade700,
                        shape: BoxShape.circle,
                        border: Border.all(color: Colors.white, width: 3),
                        boxShadow: const [BoxShadow(blurRadius: 4, color: Colors.black38)],
                      ),
                      child: const Icon(Icons.local_taxi, color: Colors.white, size: 20),
                    ),
                  ),
              ]),
              const SimpleAttributionWidget(source: Text('OpenStreetMap contributors')),
            ],
          ),
        ),
        Positioned(left: 12, right: 12, top: 12, child: _onlineCard()),
        Positioned(left: 12, right: 12, bottom: 12, child: _offer != null ? _offerCard(_offer!) : _idleCard()),
      ]),
    );
  }

  List<Widget> _offerLayers(Map offer) {
    final pickup = pointOf(offer['pickup'] as Map);
    final destination = pointOf(offer['destination'] as Map);
    final route = routeOf({'route': {'polyline': offer['route_polyline']}});
    if (_mapReady && _fittedOffer != offer['offer_id']) {
      _fittedOffer = offer['offer_id'];
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        _map.fitCamera(CameraFit.bounds(
          bounds: LatLngBounds.fromPoints([pickup, destination, ...route, if (_position != null) _position!]),
          padding: const EdgeInsets.fromLTRB(40, 140, 40, 330),
          maxZoom: 16,
        ));
      });
    }
    return [
      if (route.length >= 2)
        PolylineLayer(polylines: [
          Polyline(points: route, strokeWidth: 5, color: routeBlue, borderStrokeWidth: 2, borderColor: Colors.white),
        ]),
      MarkerLayer(markers: [
        Marker(point: pickup, width: 34, height: 34, child: Icon(Icons.trip_origin, color: Colors.green.shade700, size: 30)),
        Marker(
          point: destination,
          width: 42,
          height: 42,
          alignment: Alignment.topCenter,
          child: Icon(Icons.location_on, color: Colors.red.shade700, size: 42),
        ),
      ]),
    ];
  }

  Widget _onlineCard() {
    final since = _lastSent == null ? null : DateTime.now().difference(_lastSent!).inSeconds;
    return Card(
      elevation: 3,
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        SwitchListTile(
          value: _online,
          onChanged: _toggle,
          secondary: Icon(_online ? Icons.wifi_tethering : Icons.wifi_tethering_off,
              color: _online ? Colors.green.shade700 : null),
          title: Text(_online ? 'You are online' : 'You are offline',
              style: const TextStyle(fontWeight: FontWeight.w600)),
          subtitle: Text(_online
              ? (since == null ? 'Waiting for your location…' : 'Location sent ${since}s ago')
              : 'Go online to receive ride requests'),
        ),
        if (_problem != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
            child: Text(_problem!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ),
      ]),
    );
  }

  Widget _idleCard() => Card(
        elevation: 3,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(children: [
            Icon(_online ? Icons.hourglass_top : Icons.info_outline),
            const SizedBox(width: 12),
            Expanded(
              child: Text(_online
                  ? 'Looking for nearby ride requests… Keep the app open.'
                  : 'Tap the map to set your position if GPS is unavailable.'),
            ),
          ]),
        ),
      );

  Widget _offerCard(Map offer) {
    const timeout = 30.0;
    return Card(
      elevation: 6,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            Expanded(child: Text('New ride request', style: Theme.of(context).textTheme.titleLarge)),
            Stack(alignment: Alignment.center, children: [
              SizedBox(
                width: 44,
                height: 44,
                child: CircularProgressIndicator(value: (_secondsLeft / timeout).clamp(0.0, 1.0), strokeWidth: 4),
              ),
              Text('$_secondsLeft', style: const TextStyle(fontWeight: FontWeight.w700)),
            ]),
          ]),
          const SizedBox(height: 8),
          Text('${offer['rider_first_name'] ?? 'Rider'} · ${ratingText(offer['rider_rating'] as Map?)}'),
          const SizedBox(height: 4),
          Text('Pickup ${formatDistance(offer['distance_to_pickup_m'] as num)} away'),
          const SizedBox(height: 8),
          TripSummary(ride: {
            'pickup': offer['pickup'],
            'destination': offer['destination'],
            'route': {'distance_meters': offer['trip_distance_m'], 'duration_seconds': offer['trip_duration_s']},
            'fare': {'total': offer['fare_total']},
          }),
          const SizedBox(height: 12),
          Row(children: [
            Expanded(
              child: OutlinedButton(
                style: OutlinedButton.styleFrom(minimumSize: const Size(64, 48)),
                onPressed: _decline,
                child: const Text('Decline'),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(flex: 2, child: BusyButton(label: 'Accept', icon: Icons.check, onPressed: _accept)),
          ]),
        ]),
      ),
    );
  }
}
