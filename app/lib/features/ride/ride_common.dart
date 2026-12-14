import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:geolocator/geolocator.dart';
import 'package:latlong2/latlong.dart';

import '../../core/api_client.dart';
import '../../core/errors.dart';
import '../../core/format.dart';
import '../../core/polyline.dart';
import '../../shared/widgets.dart';

const routeBlue = Color(0xFF1A73E8);

/// Runs [task] every [every], never two at once (polling instead of WebSockets, SDD §9.6).
class Poller {
  Poller(this.every, this.task);

  final Duration every;
  final Future<void> Function() task;
  Timer? _timer;
  bool _running = false;

  void start({bool now = true}) {
    stop();
    _timer = Timer.periodic(every, (_) => _tick());
    if (now) _tick();
  }

  Future<void> _tick() async {
    if (_running) return;
    _running = true;
    try {
      await task();
    } catch (_) {
      // a missed poll is retried on the next tick
    } finally {
      _running = false;
    }
  }

  void stop() {
    _timer?.cancel();
    _timer = null;
  }
}

/// GPS position, or null when location is off/denied (callers fall back to the map).
Future<LatLng?> currentPosition() async {
  try {
    if (!await Geolocator.isLocationServiceEnabled()) return null;
    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) permission = await Geolocator.requestPermission();
    if (permission == LocationPermission.denied || permission == LocationPermission.deniedForever) return null;
    final pos = await Geolocator.getCurrentPosition();
    return LatLng(pos.latitude, pos.longitude);
  } catch (_) {
    return null;
  }
}

LatLng pointOf(Map p) => LatLng((p['latitude'] as num).toDouble(), (p['longitude'] as num).toDouble());

List<LatLng> routeOf(Map ride) {
  final encoded = (ride['route'] as Map?)?['polyline'] as String?;
  if (encoded == null || encoded.isEmpty) return const [];
  return decodePolyline(encoded).map((p) => LatLng(p[0], p[1])).toList();
}

/// Title, explanation and colour for each ride status (FR-RST-01).
({String title, String subtitle, IconData icon, Color color}) statusInfo(String status, {required bool asDriver}) {
  switch (status) {
    case 'REQUESTED':
      return (
        title: 'Finding you a driver…',
        subtitle: 'We are asking the nearest drivers one at a time.',
        icon: Icons.search,
        color: Colors.blue.shade700
      );
    case 'ACCEPTED':
      return (
        title: asDriver ? 'Head to the pickup' : 'Driver is on the way',
        subtitle: asDriver ? 'Tap "I have arrived" when you reach the rider.' : 'Your driver accepted the ride.',
        icon: Icons.directions_car,
        color: Colors.teal.shade700
      );
    case 'ARRIVED':
      return (
        title: asDriver ? 'Waiting for the rider' : 'Your driver has arrived',
        subtitle: asDriver ? 'Start the trip when the rider is in the car.' : 'Please meet your driver at the pickup.',
        icon: Icons.place,
        color: Colors.orange.shade800
      );
    case 'STARTED':
      return (
        title: 'On the way to the destination',
        subtitle: asDriver ? 'Complete the trip at the destination.' : 'Enjoy your ride.',
        icon: Icons.navigation,
        color: routeBlue
      );
    case 'COMPLETED':
      return (
        title: 'Trip completed',
        subtitle: 'Please pay the fare in cash.',
        icon: Icons.check_circle,
        color: Colors.green.shade700
      );
    case 'CANCELLED':
      return (title: 'Ride cancelled', subtitle: '', icon: Icons.cancel, color: Colors.red.shade700);
    case 'NO_DRIVER_FOUND':
      return (
        title: 'No driver available',
        subtitle: 'No nearby driver accepted. Please try again in a few minutes.',
        icon: Icons.person_off,
        color: Colors.red.shade700
      );
    default:
      return (title: status, subtitle: '', icon: Icons.info_outline, color: Colors.grey);
  }
}

String statusLabel(String status) => const {
      'REQUESTED': 'Requested',
      'ACCEPTED': 'Accepted',
      'ARRIVED': 'Driver arrived',
      'STARTED': 'Started',
      'COMPLETED': 'Completed',
      'CANCELLED': 'Cancelled',
      'NO_DRIVER_FOUND': 'No driver found',
    }[status] ??
    status;

Color statusColor(String status) => switch (status) {
      'COMPLETED' => Colors.green.shade700,
      'CANCELLED' || 'NO_DRIVER_FOUND' => Colors.red.shade700,
      _ => routeBlue,
    };

/// Map with the road route, pickup, destination and (optionally) the driver's car.
class TripMap extends StatefulWidget {
  const TripMap({super.key, required this.ride, this.driver, this.bottomPadding = 260});

  final Map ride;
  final LatLng? driver;
  final double bottomPadding;

  @override
  State<TripMap> createState() => _TripMapState();
}

class _TripMapState extends State<TripMap> {
  final _map = MapController();
  bool _ready = false;
  bool _fitted = false;

  void _fit() {
    if (!_ready || _fitted) return;
    final pts = [
      ...routeOf(widget.ride),
      pointOf(widget.ride['pickup'] as Map),
      pointOf(widget.ride['destination'] as Map),
      if (widget.driver != null) widget.driver!,
    ];
    _map.fitCamera(CameraFit.bounds(
      bounds: LatLngBounds.fromPoints(pts),
      padding: EdgeInsets.fromLTRB(40, 110, 40, widget.bottomPadding),
      maxZoom: 16,
    ));
    _fitted = true;
  }

  @override
  Widget build(BuildContext context) {
    final route = routeOf(widget.ride);
    final pickup = pointOf(widget.ride['pickup'] as Map);
    final destination = pointOf(widget.ride['destination'] as Map);
    return FlutterMap(
      mapController: _map,
      options: MapOptions(
        initialCenter: pickup,
        initialZoom: 13,
        minZoom: 9,
        maxZoom: 18,
        onMapReady: () {
          _ready = true;
          _fit();
        },
      ),
      children: [
        TileLayer(
          urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
          userAgentPackageName: 'com.example.safarsaathi',
        ),
        if (route.length >= 2)
          PolylineLayer(polylines: [
            Polyline(points: route, strokeWidth: 6, color: routeBlue, borderStrokeWidth: 2, borderColor: Colors.white),
          ]),
        MarkerLayer(markers: [
          Marker(
            point: pickup,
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
          ),
          Marker(
            point: destination,
            width: 46,
            height: 46,
            alignment: Alignment.topCenter,
            child: Icon(Icons.location_on, color: Colors.red.shade700, size: 46,
                shadows: const [Shadow(blurRadius: 4, color: Colors.black38)]),
          ),
          if (widget.driver != null)
            Marker(
              point: widget.driver!,
              width: 40,
              height: 40,
              child: Container(
                decoration: BoxDecoration(
                  color: Colors.black87,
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
    );
  }
}

/// Coloured banner at the top of a trip screen.
class StatusBanner extends StatelessWidget {
  const StatusBanner({super.key, required this.status, required this.asDriver, this.extra});

  final String status;
  final bool asDriver;
  final String? extra;

  @override
  Widget build(BuildContext context) {
    final info = statusInfo(status, asDriver: asDriver);
    final subtitle = [if (info.subtitle.isNotEmpty) info.subtitle, if (extra != null) extra!].join('\n');
    return Card(
      elevation: 3,
      color: info.color,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Row(children: [
          if (status == 'REQUESTED')
            const SizedBox(width: 26, height: 26, child: CircularProgressIndicator(color: Colors.white, strokeWidth: 3))
          else
            Icon(info.icon, color: Colors.white, size: 28),
          const SizedBox(width: 14),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(info.title, style: const TextStyle(color: Colors.white, fontSize: 17, fontWeight: FontWeight.w700)),
              if (subtitle.isNotEmpty)
                Text(subtitle, style: const TextStyle(color: Colors.white, fontSize: 13)),
            ]),
          ),
        ]),
      ),
    );
  }
}

String ratingText(Map? rating) {
  final avg = rating?['average'];
  final count = (rating?['count'] as num?) ?? 0;
  if (avg == null || count == 0) return 'New';
  return '★ ${(avg as num).toStringAsFixed(1)} ($count)';
}

/// Name, photo, rating and vehicle of the other person (no phone or CNIC – AC-DRV-06).
class PersonCard extends StatelessWidget {
  const PersonCard({super.key, required this.person, this.label});

  final Map person;
  final String? label;

  @override
  Widget build(BuildContext context) {
    final vehicle = person['vehicle'] as Map?;
    final photo = person['photo_url'] as String?;
    final name = (person['name'] ?? '').toString();
    return Row(children: [
      CircleAvatar(
        radius: 26,
        backgroundImage: photo == null ? null : NetworkImage(photo),
        child: photo == null ? Text(name.isEmpty ? '?' : name[0], style: const TextStyle(fontSize: 20)) : null,
      ),
      const SizedBox(width: 12),
      Expanded(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (label != null) Text(label!, style: Theme.of(context).textTheme.labelSmall),
          Text(name, style: Theme.of(context).textTheme.titleMedium),
          Text(ratingText(person['rating'] as Map?), style: TextStyle(color: Colors.amber.shade900)),
          if (vehicle != null)
            Text('${vehicle['color']} ${vehicle['make']} ${vehicle['model']}',
                style: Theme.of(context).textTheme.bodySmall),
        ]),
      ),
      if (vehicle != null)
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
          decoration: BoxDecoration(
            border: Border.all(color: Colors.black87, width: 1.5),
            borderRadius: BorderRadius.circular(6),
            color: Colors.white,
          ),
          child: Text(vehicle['registration_number'].toString(),
              style: const TextStyle(fontWeight: FontWeight.w800, letterSpacing: 1, color: Colors.black)),
        ),
    ]);
  }
}

/// Pickup → destination with distance and duration.
class TripSummary extends StatelessWidget {
  const TripSummary({super.key, required this.ride});

  final Map ride;

  @override
  Widget build(BuildContext context) {
    final route = ride['route'] as Map;
    Widget stop(IconData icon, Color color, Map p, String fallback) => Row(children: [
          Icon(icon, color: color, size: 18),
          const SizedBox(width: 8),
          Expanded(child: Text((p['address'] ?? fallback).toString(), maxLines: 1, overflow: TextOverflow.ellipsis)),
        ]);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      stop(Icons.trip_origin, Colors.green.shade700, ride['pickup'] as Map, 'Pickup point'),
      const SizedBox(height: 4),
      stop(Icons.location_on, Colors.red.shade700, ride['destination'] as Map, 'Destination'),
      const SizedBox(height: 6),
      Text('${formatDistance(route['distance_meters'] as num)} · ${formatDuration(route['duration_seconds'] as num)}'
          ' · ${formatPkr((ride['fare'] as Map)['total'] as num)} cash',
          style: Theme.of(context).textTheme.bodySmall),
    ]);
  }
}

/// Itemised fare receipt (FR-HST-03).
class FareReceipt extends StatelessWidget {
  const FareReceipt({super.key, required this.fare});

  final Map fare;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    Widget line(String label, num value, {bool bold = false}) => Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: Row(children: [
            Expanded(child: Text(label, style: bold ? theme.textTheme.titleMedium : null)),
            Text(formatPkr(value), style: bold ? theme.textTheme.titleMedium : null),
          ]),
        );
    return Column(children: [
      line('Base fare', fare['base'] as num),
      line('Distance charge', fare['distance_charge'] as num),
      line('Time charge', fare['time_charge'] as num),
      const Divider(),
      line('Total (cash)', fare['total'] as num, bold: true),
    ]);
  }
}

/// Status history with Pakistan times (FR-HST-03).
class RideTimeline extends StatelessWidget {
  const RideTimeline({super.key, required this.history});

  final List history;

  @override
  Widget build(BuildContext context) => Column(
        children: [
          for (final h in history)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: Icon(Icons.circle, size: 12, color: statusColor((h as Map)['to'].toString())),
              title: Text(statusLabel(h['to'].toString())),
              subtitle: Text('${formatPkt(h['at'] as String?)}'
                  '${h['by_role'] == null || h['by_role'] == 'other' ? '' : ' · by ${h['by_role']}'}'),
            ),
        ],
      );
}

/// Asks for 1–5 stars and an optional comment; returns true when saved.
Future<bool> showRatingDialog(BuildContext context, ApiClient api, String rideId, String who) async {
  final saved = await showDialog<bool>(context: context, builder: (_) => _RatingDialog(api: api, rideId: rideId, who: who));
  return saved ?? false;
}

class _RatingDialog extends StatefulWidget {
  const _RatingDialog({required this.api, required this.rideId, required this.who});

  final ApiClient api;
  final String rideId;
  final String who;

  @override
  State<_RatingDialog> createState() => _RatingDialogState();
}

class _RatingDialogState extends State<_RatingDialog> {
  int _stars = 5;
  final _comment = TextEditingController();
  String? _error;

  @override
  void dispose() {
    _comment.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    try {
      await widget.api.post('/rides/${widget.rideId}/rating', body: {
        'stars': _stars,
        if (_comment.text.trim().isNotEmpty) 'comment': _comment.text.trim(),
      });
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text('Rate your ${widget.who}'),
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          Row(mainAxisAlignment: MainAxisAlignment.center, children: [
            for (var i = 1; i <= 5; i++)
              IconButton(
                tooltip: '$i star${i == 1 ? '' : 's'}',
                onPressed: () => setState(() => _stars = i),
                icon: Icon(i <= _stars ? Icons.star : Icons.star_border, color: Colors.amber.shade700, size: 34),
              ),
          ]),
          TextField(
            controller: _comment,
            maxLength: 300,
            maxLines: 2,
            decoration: const InputDecoration(labelText: 'Comment (optional)'),
          ),
          if (_error != null) Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Skip')),
          SizedBox(width: 120, child: BusyButton(label: 'Submit', onPressed: _save)),
        ],
      );
}

/// SOS: records an alert the admin team sees, then shows emergency numbers and
/// the user's saved contacts (proposal §7.6).
Future<void> raiseSos(BuildContext context, ApiClient api, String rideId) async {
  final ok = await confirmDialog(context,
      title: 'Send SOS alert?',
      message: 'This alerts the SafarSaathi safety team with your ride and location.',
      confirmLabel: 'Send SOS',
      destructive: true);
  if (!ok || !context.mounted) return;
  final here = await currentPosition();
  try {
    final data = await api.post('/rides/$rideId/sos', body: {
      if (here != null) 'latitude': here.latitude,
      if (here != null) 'longitude': here.longitude,
    });
    if (!context.mounted) return;
    final out = Map<String, dynamic>.from(data as Map);
    final numbers = (out['emergency_numbers'] as List).cast<Map>();
    final contacts = (out['emergency_contacts'] as List).cast<Map>();
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        icon: Icon(Icons.sos, color: Theme.of(ctx).colorScheme.error, size: 40),
        title: const Text('Alert sent'),
        content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Text('Our team has been notified. If you are in danger, call now:'),
          const SizedBox(height: 8),
          for (final n in numbers) _NumberTile(label: n['label'].toString(), number: n['number'].toString()),
          if (contacts.isNotEmpty) ...[
            const Divider(),
            const Text('Your emergency contacts'),
            for (final c in contacts) _NumberTile(label: c['name'].toString(), number: c['mobile_number'].toString()),
          ],
        ]),
        actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Close'))],
      ),
    );
  } on ApiException catch (e) {
    if (context.mounted) showSnack(context, e.message, error: true);
  }
}

class _NumberTile extends StatelessWidget {
  const _NumberTile({required this.label, required this.number});

  final String label;
  final String number;

  @override
  Widget build(BuildContext context) => ListTile(
        dense: true,
        contentPadding: EdgeInsets.zero,
        leading: const Icon(Icons.phone),
        title: Text(number, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
        subtitle: Text(label),
        trailing: IconButton(
          tooltip: 'Copy',
          icon: const Icon(Icons.copy),
          onPressed: () {
            Clipboard.setData(ClipboardData(text: number));
            showSnack(context, 'Copied $number');
          },
        ),
      );
}

/// Asks for an optional reason and confirms. Returns null if the user backed out.
Future<String?> askCancelReason(BuildContext context) async {
  final controller = TextEditingController();
  final ok = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('Cancel this ride?'),
      content: TextField(
        controller: controller,
        maxLength: 200,
        decoration: const InputDecoration(labelText: 'Reason (optional)'),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Keep ride')),
        FilledButton(
          style: FilledButton.styleFrom(backgroundColor: Theme.of(ctx).colorScheme.error),
          onPressed: () => Navigator.pop(ctx, true),
          child: const Text('Cancel ride'),
        ),
      ],
    ),
  );
  final text = controller.text.trim();
  controller.dispose();
  return ok == true ? text : null;
}
