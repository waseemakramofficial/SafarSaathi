import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors.dart';
import '../../core/providers.dart';

/// What the rider chose on the search screen.
class PlaceChoice {
  const PlaceChoice._(this.kind, {this.name, this.address, this.latitude, this.longitude});

  const PlaceChoice.place({required String name, required String address, required double latitude,
      required double longitude})
      : this._('place', name: name, address: address, latitude: latitude, longitude: longitude);
  const PlaceChoice.myLocation() : this._('my_location');
  const PlaceChoice.onMap() : this._('on_map');

  final String kind;
  final String? name;
  final String? address;
  final double? latitude;
  final double? longitude;
}

/// Full-screen place search with suggestions as you type (TBD-13). Results come from the
/// backend (`GET /places/search`), limited to Islamabad and Rawalpindi.
class PlaceSearchScreen extends ConsumerStatefulWidget {
  const PlaceSearchScreen({super.key, required this.isPickup, this.nearLat, this.nearLng, this.initialText});

  final bool isPickup;
  final double? nearLat;
  final double? nearLng;
  final String? initialText;

  @override
  ConsumerState<PlaceSearchScreen> createState() => _PlaceSearchScreenState();
}

class _PlaceSearchScreenState extends ConsumerState<PlaceSearchScreen> {
  late final TextEditingController _query = TextEditingController(text: widget.initialText ?? '');
  Timer? _debounce;
  int _requestNo = 0;
  bool _loading = false;
  String? _error;
  List<Map<String, dynamic>> _results = const [];

  @override
  void initState() {
    super.initState();
    if (_query.text.trim().length >= 2) _search(_query.text);
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _query.dispose();
    super.dispose();
  }

  void _onChanged(String text) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 350), () => _search(text));
    setState(() {}); // update the clear button
  }

  Future<void> _search(String text) async {
    final q = text.trim();
    final requestNo = ++_requestNo;
    if (q.length < 2) {
      setState(() {
        _results = const [];
        _loading = false;
        _error = null;
      });
      return;
    }
    setState(() => _loading = true);
    try {
      final data = await ref.read(apiClientProvider).get('/places/search', query: {
        'q': q,
        if (widget.nearLat != null) 'lat': widget.nearLat,
        if (widget.nearLng != null) 'lng': widget.nearLng,
      });
      if (!mounted || requestNo != _requestNo) return; // a newer search has started
      setState(() {
        _results = [for (final p in data as List) Map<String, dynamic>.from(p as Map)];
        _error = null;
      });
    } on ApiException catch (e) {
      if (!mounted || requestNo != _requestNo) return;
      setState(() => _error = e.message);
    } finally {
      if (mounted && requestNo == _requestNo) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final q = _query.text.trim();
    return Scaffold(
      appBar: AppBar(
        titleSpacing: 0,
        title: TextField(
          controller: _query,
          autofocus: true,
          textInputAction: TextInputAction.search,
          onChanged: _onChanged,
          onSubmitted: _search,
          decoration: InputDecoration(
            hintText: widget.isPickup ? 'Search pickup location' : 'Where to?',
            border: InputBorder.none,
            prefixIcon: Icon(Icons.circle, size: 14, color: widget.isPickup ? Colors.green.shade700 : Colors.red.shade700),
            suffixIcon: q.isEmpty
                ? null
                : IconButton(
                    tooltip: 'Clear',
                    icon: const Icon(Icons.close),
                    onPressed: () {
                      _query.clear();
                      _search('');
                    },
                  ),
          ),
        ),
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(3),
          child: _loading ? const LinearProgressIndicator(minHeight: 3) : const SizedBox(height: 3),
        ),
      ),
      body: ListView(children: [
        if (widget.isPickup)
          ListTile(
            leading: CircleAvatar(backgroundColor: scheme.primaryContainer, child: const Icon(Icons.my_location)),
            title: const Text('Use my current location'),
            onTap: () => Navigator.pop(context, const PlaceChoice.myLocation()),
          ),
        ListTile(
          leading: CircleAvatar(backgroundColor: scheme.surfaceContainerHighest, child: const Icon(Icons.map_outlined)),
          title: const Text('Choose on map'),
          subtitle: const Text('Tap the map to drop a pin'),
          onTap: () => Navigator.pop(context, const PlaceChoice.onMap()),
        ),
        const Divider(height: 1),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.all(16),
            child: Text(_error!, style: TextStyle(color: scheme.error)),
          )
        else if (q.length >= 2 && !_loading && _results.isEmpty)
          const Padding(
            padding: EdgeInsets.all(16),
            child: Text('No places found in Islamabad or Rawalpindi. Try another name, or choose on the map.'),
          )
        else if (q.length < 2)
          const Padding(
            padding: EdgeInsets.all(16),
            child: Text('Type a place, road, sector or landmark, e.g. "Centaurus", "F-7 Markaz", "Saddar".'),
          ),
        for (final p in _results)
          ListTile(
            leading: const Icon(Icons.place_outlined),
            title: Text(p['name']?.toString() ?? '', maxLines: 1, overflow: TextOverflow.ellipsis),
            subtitle: (p['address']?.toString() ?? '').isEmpty
                ? null
                : Text(p['address'].toString(), maxLines: 1, overflow: TextOverflow.ellipsis),
            onTap: () => Navigator.pop(
              context,
              PlaceChoice.place(
                name: p['name']?.toString() ?? '',
                address: p['address']?.toString() ?? '',
                latitude: (p['latitude'] as num).toDouble(),
                longitude: (p['longitude'] as num).toDouble(),
              ),
            ),
          ),
      ]),
    );
  }
}
