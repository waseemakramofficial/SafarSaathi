import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:image_picker/image_picker.dart';

import '../../core/errors.dart';
import '../../core/format.dart';
import '../../core/providers.dart';
import '../../shared/widgets.dart';

/// Pick a photo and upload it (FR-PRF-03: JPEG/PNG ≤ 2 MB). Returns true when saved.
Future<bool> pickAndUploadPhoto(BuildContext context, WidgetRef ref) async {
  try {
    final file = await ImagePicker().pickImage(source: ImageSource.gallery, maxWidth: 800, imageQuality: 85);
    if (file == null) return false;
    final bytes = await file.readAsBytes();
    if (bytes.length > 2 * 1024 * 1024) {
      if (context.mounted) showSnack(context, 'Photo must be 2 MB or smaller.', error: true);
      return false;
    }
    final name = file.name.isEmpty ? 'photo.jpg' : file.name;
    final session = ref.read(sessionProvider);
    await session.api.putMultipart('/users/me/photo',
        () => FormData.fromMap({'photo': MultipartFile.fromBytes(bytes, filename: name)}));
    await session.reloadMe();
    if (context.mounted) showSnack(context, 'Profile photo updated.');
    return true;
  } on ApiException catch (e) {
    if (context.mounted) showSnack(context, e.message, error: true);
  } catch (_) {
    if (context.mounted) showSnack(context, 'Could not open your photos.', error: true);
  }
  return false;
}

// ==================================================================== change password (FR-AUTH-10)
class ChangePasswordScreen extends ConsumerStatefulWidget {
  const ChangePasswordScreen({super.key});

  @override
  ConsumerState<ChangePasswordScreen> createState() => _ChangePasswordScreenState();
}

class _ChangePasswordScreenState extends ConsumerState<ChangePasswordScreen> {
  final _form = GlobalKey<FormState>();
  final _current = TextEditingController();
  final _new = TextEditingController();
  final _confirm = TextEditingController();
  Map<String, String> _fieldErrors = const {};
  String? _error;

  @override
  void dispose() {
    _current.dispose();
    _new.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _error = null;
      _fieldErrors = const {};
    });
    try {
      await ref.read(apiClientProvider).post('/auth/change-password',
          body: {'current_password': _current.text, 'new_password': _new.text});
      if (!mounted) return;
      showSnack(context, 'Password changed. Other devices have been signed out.');
      Navigator.pop(context);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _error = e.message;
          _fieldErrors = e.fieldErrors;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Change password')),
        body: Form(
          key: _form,
          child: ListView(padding: const EdgeInsets.all(16), children: [
            TextFormField(
              controller: _current,
              obscureText: true,
              validator: (v) => Validate.required(v, 'Current password'),
              decoration: InputDecoration(labelText: 'Current password', errorText: _fieldErrors['current_password']),
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _new,
              obscureText: true,
              validator: Validate.password,
              decoration: InputDecoration(
                  labelText: 'New password', helperText: '8+ characters with a letter and a digit',
                  errorText: _fieldErrors['new_password']),
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _confirm,
              obscureText: true,
              validator: (v) => v == _new.text ? null : 'Passwords do not match',
              decoration: const InputDecoration(labelText: 'Confirm new password'),
            ),
            if (_error != null) ...[const SizedBox(height: 12), ErrorBanner(message: _error!)],
            const SizedBox(height: 20),
            BusyButton(label: 'Change password', onPressed: _save),
          ]),
        ),
      );
}

// ==================================================================== emergency contacts
class EmergencyContactsScreen extends ConsumerStatefulWidget {
  const EmergencyContactsScreen({super.key});

  @override
  ConsumerState<EmergencyContactsScreen> createState() => _EmergencyContactsScreenState();
}

class _EmergencyContactsScreenState extends ConsumerState<EmergencyContactsScreen> {
  List<Map<String, dynamic>>? _contacts;
  ApiException? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final data = await ref.read(apiClientProvider).get('/users/me/emergency-contacts');
      if (mounted) {
        setState(() {
          _contacts = (data as List).map((e) => Map<String, dynamic>.from(e as Map)).toList();
          _error = null;
        });
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _add() async {
    final added = await showDialog<bool>(context: context, builder: (_) => const _ContactDialog());
    if (added == true) await _load();
  }

  Future<void> _delete(Map c) async {
    if (!await confirmDialog(context, title: 'Remove ${c['name']}?', message: 'They will no longer be shown in SOS.',
        confirmLabel: 'Remove', destructive: true)) {
      return;
    }
    try {
      await ref.read(apiClientProvider).delete('/users/me/emergency-contacts/${c['id']}');
      await _load();
    } on ApiException catch (e) {
      if (mounted) showSnack(context, e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final contacts = _contacts;
    return Scaffold(
      appBar: AppBar(title: const Text('Emergency contacts')),
      floatingActionButton: contacts != null && contacts.length < 3
          ? FloatingActionButton.extended(onPressed: _add, icon: const Icon(Icons.person_add), label: const Text('Add'))
          : null,
      body: contacts == null
          ? (_error == null ? const LoadingView() : Center(child: ErrorBanner(message: _error!.message, onRetry: _load)))
          : ListView(padding: const EdgeInsets.all(16), children: [
              const Text('Up to 3 people. Their numbers are shown to you when you press SOS during a ride.'),
              const SizedBox(height: 12),
              if (contacts.isEmpty) const EmptyView(message: 'No contacts yet.', icon: Icons.contact_phone),
              for (final c in contacts)
                Card(
                  child: ListTile(
                    leading: const Icon(Icons.contact_phone),
                    title: Text(c['name'].toString()),
                    subtitle: Text('${c['mobile_number']}${c['relationship'] == null ? '' : ' · ${c['relationship']}'}'),
                    trailing: IconButton(tooltip: 'Remove', icon: const Icon(Icons.delete_outline), onPressed: () => _delete(c)),
                  ),
                ),
            ]),
    );
  }
}

class _ContactDialog extends ConsumerStatefulWidget {
  const _ContactDialog();

  @override
  ConsumerState<_ContactDialog> createState() => _ContactDialogState();
}

class _ContactDialogState extends ConsumerState<_ContactDialog> {
  final _form = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _mobile = TextEditingController();
  final _relation = TextEditingController();
  Map<String, String> _fieldErrors = const {};
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _mobile.dispose();
    _relation.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    try {
      await ref.read(apiClientProvider).post('/users/me/emergency-contacts', body: {
        'name': _name.text.trim(),
        'mobile_number': _mobile.text.trim(),
        if (_relation.text.trim().isNotEmpty) 'relationship': _relation.text.trim(),
      });
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _error = e.message;
          _fieldErrors = e.fieldErrors;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Add contact'),
        content: Form(
          key: _form,
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            TextFormField(controller: _name, validator: Validate.name,
                decoration: InputDecoration(labelText: 'Name', errorText: _fieldErrors['name'])),
            const SizedBox(height: 12),
            TextFormField(controller: _mobile, validator: Validate.mobile, keyboardType: TextInputType.phone,
                decoration: InputDecoration(labelText: 'Mobile number', hintText: '03001234567',
                    errorText: _fieldErrors['mobile_number'])),
            const SizedBox(height: 12),
            TextFormField(controller: _relation, maxLength: 30,
                decoration: const InputDecoration(labelText: 'Relationship (optional)')),
            if (_error != null) Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          SizedBox(width: 110, child: BusyButton(label: 'Save', onPressed: _save)),
        ],
      );
}

// ==================================================================== fare split (proposal §7.4)
/// Shared-ride fare split calculator: each passenger pays an equal share of every road
/// segment they are on board for, minus the sharing discount.
class FareSplitScreen extends ConsumerStatefulWidget {
  const FareSplitScreen({super.key});

  @override
  ConsumerState<FareSplitScreen> createState() => _FareSplitScreenState();
}

class _Passenger {
  _Passenger(String name, double from, double to)
      : name = TextEditingController(text: name),
        range = RangeValues(from, to);

  final TextEditingController name;
  RangeValues range;
}

class _FareSplitScreenState extends ConsumerState<FareSplitScreen> {
  double _km = 12;
  int _minutes = 30;
  double _discount = 10;
  final List<_Passenger> _people = [_Passenger('Ali', 0, 12), _Passenger('Sara', 3, 9)];
  Map<String, dynamic>? _result;
  String? _error;

  @override
  void dispose() {
    for (final p in _people) {
      p.name.dispose();
    }
    super.dispose();
  }

  void _setKm(double km) {
    setState(() {
      _km = km;
      _minutes = (km * 2.5).round().clamp(1, 240);
      for (final p in _people) {
        final end = p.range.end.clamp(0.5, km).toDouble();
        final start = p.range.start.clamp(0.0, end - 0.5).toDouble();
        p.range = RangeValues(start, end);
      }
      _result = null;
    });
  }

  Future<void> _calculate() async {
    setState(() => _error = null);
    try {
      final data = await ref.read(apiClientProvider).post('/fares/split-preview', body: {
        'distance_meters': (_km * 1000).round(),
        'duration_seconds': _minutes * 60,
        'discount_percent': _discount,
        'passengers': [
          for (var i = 0; i < _people.length; i++)
            {
              'label': _people[i].name.text.trim().isEmpty ? 'Passenger ${i + 1}' : _people[i].name.text.trim(),
              'pickup_at_m': (_people[i].range.start * 1000).round(),
              'dropoff_at_m': (_people[i].range.end * 1000).round(),
            }
        ],
      });
      if (mounted) setState(() => _result = Map<String, dynamic>.from(data as Map));
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Shared ride fare split')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Plan a shared ride: set the route length and where each passenger gets on and off. '
            'Everyone pays an equal share of the part of the route they ride, with a sharing discount.'),
        const SizedBox(height: 16),
        Text('Route length: ${_km.toStringAsFixed(1)} km (~$_minutes min)', style: theme.textTheme.titleSmall),
        Slider(value: _km, min: 2, max: 40, divisions: 76, label: '${_km.toStringAsFixed(1)} km', onChanged: _setKm),
        Text('Sharing discount: ${_discount.round()}%', style: theme.textTheme.titleSmall),
        Slider(value: _discount, min: 0, max: 30, divisions: 6, label: '${_discount.round()}%',
            onChanged: (v) => setState(() {
                  _discount = v;
                  _result = null;
                })),
        const Divider(),
        for (var i = 0; i < _people.length; i++)
          Card(
            key: ObjectKey(_people[i]),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 4, 4, 8),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [
                  Expanded(
                    child: TextField(
                      controller: _people[i].name,
                      decoration: const InputDecoration(labelText: 'Passenger', border: InputBorder.none),
                    ),
                  ),
                  if (_people.length > 2)
                    IconButton(
                      tooltip: 'Remove',
                      icon: const Icon(Icons.close),
                      onPressed: () {
                        final removed = _people[i];
                        setState(() {
                          _people.removeAt(i);
                          _result = null;
                        });
                        // dispose after the TextField using it has been removed
                        WidgetsBinding.instance.addPostFrameCallback((_) => removed.name.dispose());
                      },
                    ),
                ]),
                Text('Gets on at km ${_people[i].range.start.toStringAsFixed(1)}, '
                    'off at km ${_people[i].range.end.toStringAsFixed(1)}'),
                RangeSlider(
                  values: _people[i].range,
                  min: 0,
                  max: _km,
                  divisions: (_km * 2).round(),
                  onChanged: (r) {
                    if (r.end - r.start < 0.5) return;
                    setState(() {
                      _people[i].range = r;
                      _result = null;
                    });
                  },
                ),
              ]),
            ),
          ),
        if (_people.length < 4)
          TextButton.icon(
            onPressed: () => setState(() {
              _people.add(_Passenger('Passenger ${_people.length + 1}', 0, _km));
              _result = null;
            }),
            icon: const Icon(Icons.person_add),
            label: const Text('Add passenger'),
          ),
        const SizedBox(height: 8),
        BusyButton(label: 'Calculate split', icon: Icons.calculate, onPressed: _calculate),
        if (_error != null) ...[const SizedBox(height: 12), ErrorBanner(message: _error!)],
        if (_result != null) ...[
          const SizedBox(height: 16),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Table(
                  columnWidths: const {0: FlexColumnWidth(2), 1: FlexColumnWidth(1.4), 2: FlexColumnWidth(1.4), 3: FlexColumnWidth(1.2)},
                  children: [
                    TableRow(children: [
                      for (final h in const ['Passenger', 'Alone', 'Shared', 'Saves'])
                        Padding(padding: const EdgeInsets.all(4), child: Text(h, style: theme.textTheme.labelLarge)),
                    ]),
                    for (final p in (_result!['passengers'] as List).cast<Map>())
                      TableRow(children: [
                        Padding(padding: const EdgeInsets.all(4), child: Text('${p['label']}\n${formatDistance(p['distance_meters'] as num)}')),
                        Padding(padding: const EdgeInsets.all(4), child: Text(formatPkr(p['individual_fare'] as num))),
                        Padding(
                            padding: const EdgeInsets.all(4),
                            child: Text(formatPkr(p['shared_fare'] as num), style: const TextStyle(fontWeight: FontWeight.w700))),
                        Padding(
                            padding: const EdgeInsets.all(4),
                            child: Text(formatPkr(p['saving'] as num), style: TextStyle(color: Colors.green.shade800))),
                      ]),
                  ],
                ),
                const Divider(),
                Text('Driver receives ${formatPkr(_result!['driver_receives'] as num)}', textAlign: TextAlign.end),
              ]),
            ),
          ),
          const SizedBox(height: 8),
          Text('Preview only – shared booking comes in a later increment.', style: theme.textTheme.bodySmall),
        ],
      ]),
    );
  }
}
