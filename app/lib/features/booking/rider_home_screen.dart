import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';
import 'package:latlong2/latlong.dart';

import '../../core/config.dart';
import '../../core/errors.dart';
import '../../core/format.dart';
import '../../core/polyline.dart';
import '../../core/providers.dart';
import '../../shared/widgets.dart';
import '../ride/rider_trip_screen.dart';
import 'place_search_screen.dart';

enum _Which { pickup, destination }

/// A chosen pickup or destination: map point plus what to show in its field.
class _Stop {
  const _Stop(this.point, this.title, [this.subtitle]);

  final LatLng point;
  final String title;
  final String? subtitle;

  String get addressForApi => [title, if (subtitle != null && subtitle!.isNotEmpty) subtitle].join(', ');
}

/// S-03 Rider home (map) + S-05 Fare estimate (FR-BKG-01..08, UI-05, UI-06).
///
/// * Pickup / destination fields open a search screen with suggestions as you type
///   (backend `GET /places/search`), "Use my current location" and "Choose on map".
/// * Tapping the map drops a pin; its address is looked up (`GET /places/reverse`).
/// * As soon as both points are set, the road route is drawn and the fare shown
///   (backend `POST /rides/estimate`, OSRM or Google route).
/// Map tiles: OpenStreetMap via flutter_map (no API key). The SDD names the Google Maps SDK
/// (FR-BKG-04); this widget is the only place to change to swap back.
class RiderHomeScreen extends ConsumerStatefulWidget {
  const RiderHomeScreen({super.key, this.onOpenDocuments});

  final VoidCallback? onOpenDocuments;

  @override
  ConsumerState<RiderHomeScreen> createState() => _RiderHomeScreenState();
}

class _RiderHomeScreenState extends ConsumerState<RiderHomeScreen> {
  static const _islamabad = LatLng(AppConfig.defaultLatitude, AppConfig.defaultLongitude);
  static const _routeColor = Color(0xFF1A73E8); // Google-style route blue

  final MapController _map = MapController();
  bool _mapReady = false;
  Size _mapSize = Size.zero;

  _Stop? _pickup;
  _Stop? _destination;
  _Which? _tapSets; // which pin the next map tap places ("Choose on map")
  int _version = 0; // bumps on every change; stale async results are ignored
  bool _locating = false;
  bool _estimating = false;
  List<LatLng> _route = const [];
  Map<String, dynamic>? _estimate;
  ApiException? _error;

  @override
  void initState() {
    super.initState();
    _resumeActiveRide();
  }

  /// If the app was closed during a ride, reopen the trip screen (FR-BKG-11).
  Future<void> _resumeActiveRide() async {
    try {
      final data = await ref.read(apiClientProvider).get('/rides/active');
      if (!mounted || data is! Map || data['viewer_role'] != 'rider') return;
      await _openTrip(Map<String, dynamic>.from(data));
    } on ApiException {
      // nothing to resume
    }
  }

  Future<void> _openTrip(Map<String, dynamic> ride) async {
    final bookAgain = await Navigator.of(context).push<bool>(MaterialPageRoute(
      builder: (_) => RiderTripScreen(rideId: ride['id'].toString(), initial: ride),
    ));
    if (!mounted) return;
    if (bookAgain != true) _reset(); // "Book again" keeps the same points and fare
  }

  // ------------------------------------------------------------------ booking (FR-BKG-09)
  Future<void> _book() async {
    final pickup = _pickup, destination = _destination;
    if (pickup == null || destination == null) return;
    try {
      final data = await ref.read(apiClientProvider).post('/rides', body: {
        'pickup': {
          'latitude': pickup.point.latitude,
          'longitude': pickup.point.longitude,
          'address': pickup.addressForApi,
        },
        'destination': {
          'latitude': destination.point.latitude,
          'longitude': destination.point.longitude,
          'address': destination.addressForApi,
        },
      });
      if (!mounted) return;
      await _openTrip(Map<String, dynamic>.from(data as Map));
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.code == 'ACTIVE_RIDE_EXISTS') {
        await _resumeActiveRide();
      } else {
        showSnack(context, e.message, error: true);
      }
    }
  }

  // ------------------------------------------------------------------ setting points
  void _set(_Which which, _Stop stop, {bool lookUpAddress = false}) {
    setState(() {
      if (which == _Which.pickup) {
        _pickup = stop;
      } else {
        _destination = stop;
      }
      _version++;
      _route = const [];
      _estimate = null;
      _error = null;
      _tapSets = null;
    });
    if (lookUpAddress) _reverseGeocode(which, stop.point);
    if (_pickup != null && _destination != null) {
      _getEstimate();
    } else if (_mapReady) {
      _map.move(stop.point, 15);
    }
  }

  Future<void> _reverseGeocode(_Which which, LatLng point) async {
    try {
      final data = await ref.read(apiClientProvider).get('/places/reverse',
          query: {'lat': point.latitude, 'lng': point.longitude});
      if (!mounted || data == null) return;
      final current = which == _Which.pickup ? _pickup : _destination;
      if (current == null || current.point != point) return; // moved since
      final place = Map<String, dynamic>.from(data as Map);
      setState(() {
        final stop = _Stop(point, place['name']?.toString() ?? 'Dropped pin', place['address']?.toString());
        if (which == _Which.pickup) {
          _pickup = stop;
        } else {
          _destination = stop;
        }
      });
    } on ApiException {
      // keep "Dropped pin" – the address is only a convenience
    }
  }

  void _onMapTap(LatLng point) {
    final which = _tapSets ?? (_pickup == null ? _Which.pickup : _Which.destination);
    _set(which, _Stop(point, 'Dropped pin'), lookUpAddress: true);
  }

  Future<void> _openSearch(_Which which) async {
    final current = which == _Which.pickup ? _pickup : _destination;
    final near = _pickup?.point ?? (_mapReady ? _map.camera.center : _islamabad);
    final choice = await Navigator.of(context).push<PlaceChoice>(MaterialPageRoute(
      builder: (_) => PlaceSearchScreen(
        isPickup: which == _Which.pickup,
        nearLat: near.latitude,
        nearLng: near.longitude,
        initialText: current == null || current.title == 'Dropped pin' ? null : current.title,
      ),
    ));
    if (choice == null || !mounted) return;
    switch (choice.kind) {
      case 'place':
        _set(which, _Stop(LatLng(choice.latitude!, choice.longitude!), choice.name!, choice.address));
      case 'my_location':
        await _useMyLocation();
      case 'on_map':
        setState(() => _tapSets = which);
        showSnack(context, 'Tap the map to set the ${which == _Which.pickup ? 'pickup' : 'destination'}.');
    }
  }

  void _swap() {
    final p = _pickup, d = _destination;
    if (p == null || d == null) return;
    setState(() => _pickup = d);
    _set(_Which.destination, p);
  }

  void _reset() => setState(() {
        _pickup = null;
        _destination = null;
        _version++;
        _route = const [];
        _estimate = null;
        _error = null;
        _tapSets = null;
      });

  // ------------------------------------------------------------------ GPS (UI-05)
  Future<void> _useMyLocation() async {
    setState(() => _locating = true);
    try {
      if (!await Geolocator.isLocationServiceEnabled()) {
        if (mounted) showSnack(context, 'Turn on location, or search / tap the map to set your pickup.');
        return;
      }
      var permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        if (!mounted) return;
        final ok = await confirmDialog(context,
            title: 'Use your location?',
            message: 'SafarSaathi uses your location only to set the pickup point. '
                'You can also search or tap the map instead.',
            confirmLabel: 'Allow');
        if (!ok) return;
        permission = await Geolocator.requestPermission();
      }
      if (permission == LocationPermission.denied || permission == LocationPermission.deniedForever) {
        if (mounted) showSnack(context, 'Location permission is off. Search or tap the map to set your pickup.');
        return;
      }
      final pos = await Geolocator.getCurrentPosition();
      if (!mounted) return;
      _set(_Which.pickup, _Stop(LatLng(pos.latitude, pos.longitude), 'Current location'), lookUpAddress: true);
    } catch (_) {
      if (mounted) showSnack(context, 'Could not get your location. Search or tap the map instead.');
    } finally {
      if (mounted) setState(() => _locating = false);
    }
  }

  // ------------------------------------------------------------------ route + fare
  Future<void> _getEstimate() async {
    final pickup = _pickup, destination = _destination;
    if (pickup == null || destination == null) return;
    final version = _version;
    setState(() {
      _estimating = true;
      _error = null;
    });
    try {
      final data = await ref.read(apiClientProvider).post('/rides/estimate', body: {
        'pickup': {
          'latitude': pickup.point.latitude,
          'longitude': pickup.point.longitude,
          'address': pickup.addressForApi,
        },
        'destination': {
          'latitude': destination.point.latitude,
          'longitude': destination.point.longitude,
          'address': destination.addressForApi,
        },
      });
      if (!mounted || version != _version) return; // points changed while waiting
      final estimate = Map<String, dynamic>.from(data as Map);
      final encoded = (estimate['route'] as Map)['polyline'] as String;
      final points = decodePolyline(encoded).map((p) => LatLng(p[0], p[1])).toList();
      setState(() {
        _estimate = estimate;
        _route = points;
      });
      _fitRoute();
    } on ApiException catch (e) {
      if (mounted && version == _version) setState(() => _error = e);
    } finally {
      if (mounted && version == _version) setState(() => _estimating = false);
    }
  }

  void _fitRoute() {
    final all = [..._route, if (_pickup != null) _pickup!.point, if (_destination != null) _destination!.point];
    if (all.length < 2 || !_mapReady) return;
    // Keep the route clear of the cards drawn over the map (scaled to the screen height).
    final h = _mapSize.height == 0 ? 700.0 : _mapSize.height;
    _map.fitCamera(CameraFit.bounds(
      bounds: LatLngBounds.fromPoints(all),
      padding: EdgeInsets.fromLTRB(40, (h * 0.24).clamp(120.0, 180.0).toDouble(), 40, (h * 0.46).clamp(200.0, 360.0).toDouble()),
      maxZoom: 16,
    ));
  }

  // ------------------------------------------------------------------ UI
  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    return Scaffold(
      appBar: AppBar(
        title: Text(session.firstName.isEmpty ? 'Where to?' : 'Where to, ${session.firstName}?'),
        actions: [
          if (_pickup != null || _destination != null)
            IconButton(tooltip: 'Clear', onPressed: _reset, icon: const Icon(Icons.clear_all)),
        ],
      ),
      body: LayoutBuilder(builder: (context, constraints) {
        _mapSize = constraints.biggest;
        return Stack(children: [
          FlutterMap(
            mapController: _map,
            options: MapOptions(
              initialCenter: _islamabad,
              initialZoom: 12,
              minZoom: 9,
              maxZoom: 18,
              onMapReady: () => _mapReady = true,
              onTap: (_, point) => _onMapTap(point),
            ),
            children: [
              TileLayer(
                urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                userAgentPackageName: 'com.example.safarsaathi',
              ),
              if (_route.length >= 2)
                PolylineLayer(polylines: [
                  Polyline(
                    points: _route,
                    strokeWidth: 6,
                    color: _routeColor,
                    borderStrokeWidth: 2,
                    borderColor: Colors.white,
                  ),
                ]),
              MarkerLayer(markers: [
                if (_pickup != null) _pickupMarker(_pickup!.point),
                if (_destination != null) _destinationMarker(_destination!.point),
              ]),
              const SimpleAttributionWidget(source: Text('OpenStreetMap contributors')),
            ],
          ),
          Positioned(left: 12, right: 12, top: 12, child: _fieldsCard()),
          Positioned(left: 12, right: 12, bottom: 12, child: _bottomPanel()),
        ]);
      }),
    );
  }

  Marker _pickupMarker(LatLng point) => Marker(
        point: point,
        width: 26,
        height: 26,
        child: Container(
          decoration: BoxDecoration(
            color: Colors.white,
            shape: BoxShape.circle,
            border: Border.all(color: Colors.green.shade700, width: 7),
            boxShadow: const [BoxShadow(blurRadius: 4, color: Colors.black26)],
          ),
        ),
      );

  Marker _destinationMarker(LatLng point) => Marker(
        point: point,
        width: 46,
        height: 46,
        alignment: Alignment.topCenter, // the tip of the pin sits on the point
        child: Icon(Icons.location_on, color: Colors.red.shade700, size: 46,
            shadows: const [Shadow(blurRadius: 4, color: Colors.black38)]),
      );

  Widget _fieldsCard() {
    Widget field(_Which which) {
      final stop = which == _Which.pickup ? _pickup : _destination;
      final isPickup = which == _Which.pickup;
      final waitingForTap = _tapSets == which;
      final subtitle = stop?.subtitle;
      return InkWell(
        onTap: () => _openSearch(which),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 4, 10),
          child: Row(children: [
            Icon(isPickup ? Icons.trip_origin : Icons.location_on,
                color: isPickup ? Colors.green.shade700 : Colors.red.shade700, size: 22),
            const SizedBox(width: 12),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(
                  waitingForTap
                      ? 'Tap the map to set ${isPickup ? 'pickup' : 'destination'}'
                      : stop?.title ?? (isPickup ? 'Pickup location' : 'Where to?'),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: stop == null ? FontWeight.normal : FontWeight.w600,
                    color: stop == null && !waitingForTap ? Theme.of(context).hintColor : null,
                  ),
                ),
                if (subtitle != null && subtitle.isNotEmpty && !waitingForTap)
                  Text(subtitle, maxLines: 1, overflow: TextOverflow.ellipsis,
                      style: Theme.of(context).textTheme.bodySmall),
              ]),
            ),
            if (isPickup)
              IconButton(
                tooltip: 'Use my location',
                onPressed: _locating ? null : _useMyLocation,
                icon: _locating
                    ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.my_location),
              )
            else
              IconButton(
                tooltip: 'Swap pickup and destination',
                onPressed: _pickup != null && _destination != null ? _swap : null,
                icon: const Icon(Icons.swap_vert),
              ),
          ]),
        ),
      );
    }

    return Card(
      elevation: 3,
      clipBehavior: Clip.antiAlias,
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        field(_Which.pickup),
        const Divider(height: 1, indent: 46),
        field(_Which.destination),
      ]),
    );
  }

  Widget _bottomPanel() {
    if (_estimating) {
      return const Card(
        elevation: 3,
        child: Padding(
          padding: EdgeInsets.all(20),
          child: Row(children: [
            SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5)),
            SizedBox(width: 16),
            Text('Finding the best route…'),
          ]),
        ),
      );
    }
    if (_error != null) {
      final cnicProblem = _error!.code == 'CNIC_NOT_APPROVED';
      return Card(
        elevation: 3,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
            ErrorBanner(message: _error!.message, onRetry: _getEstimate),
            if (cnicProblem && widget.onOpenDocuments != null)
              TextButton(onPressed: widget.onOpenDocuments, child: const Text('Go to Documents')),
          ]),
        ),
      );
    }
    if (_estimate != null) return _EstimateCard(estimate: _estimate!, onConfirm: _book);
    final hint = _pickup == null ? 'Search or tap the map to set your pickup' : 'Now choose where you are going';
    return Card(
      elevation: 3,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Row(children: [
          const Icon(Icons.info_outline),
          const SizedBox(width: 12),
          Expanded(child: Text(hint)),
        ]),
      ),
    );
  }
}

/// S-05: distance, duration and itemised fare (FR-BKG-08); Confirm books the ride.
class _EstimateCard extends StatelessWidget {
  const _EstimateCard({required this.estimate, required this.onConfirm});

  final Map<String, dynamic> estimate;
  final Future<void> Function() onConfirm;

  @override
  Widget build(BuildContext context) {
    final route = estimate['route'] as Map;
    final fare = estimate['fare'] as Map;
    final theme = Theme.of(context);
    Widget line(String label, num value, {bool bold = false}) => Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: Row(children: [
            Expanded(child: Text(label, style: bold ? theme.textTheme.titleMedium : null)),
            Text(formatPkr(value), style: bold ? theme.textTheme.titleMedium : null),
          ]),
        );
    return Card(
      elevation: 3,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            const Icon(Icons.route, color: Color(0xFF1A73E8)),
            const SizedBox(width: 8),
            Text(formatDistance(route['distance_meters'] as num), style: theme.textTheme.titleMedium),
            const SizedBox(width: 16),
            const Icon(Icons.schedule),
            const SizedBox(width: 8),
            Text(formatDuration(route['duration_seconds'] as num), style: theme.textTheme.titleMedium),
          ]),
          const Divider(),
          line('Base fare', fare['base'] as num),
          line('Distance charge', fare['distance_charge'] as num),
          line('Time charge', fare['time_charge'] as num),
          const Divider(),
          line('Estimated fare (cash)', fare['total'] as num, bold: true),
          const SizedBox(height: 12),
          BusyButton(label: 'Confirm booking', icon: Icons.local_taxi, onPressed: onConfirm),
          const SizedBox(height: 4),
          Text('Pay the driver in cash at the end of the trip.', textAlign: TextAlign.center,
              style: theme.textTheme.bodySmall),
        ]),
      ),
    );
  }
}
