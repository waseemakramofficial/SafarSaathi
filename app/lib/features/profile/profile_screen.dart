import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors.dart';
import '../../core/format.dart';
import '../../core/providers.dart';
import '../../shared/widgets.dart';
import '../ride/ride_common.dart';
import 'account_screens.dart';

/// S-10 Profile: details, edit name/email, become a driver, mode switch, log out
/// (FR-PRF-01, 02, 05; FR-ROL-02, 03).
class ProfileScreen extends ConsumerWidget {
  const ProfileScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final session = ref.watch(sessionProvider);
    final me = session.me ?? const {};
    final driver = me['driver'] as Map?;
    final vehicle = driver?['vehicle'] as Map?;

    return Scaffold(
      appBar: AppBar(title: const Text('Profile'), actions: [
        IconButton(
          tooltip: 'Refresh',
          icon: const Icon(Icons.refresh),
          onPressed: () => session.reloadMe().catchError((e) {
            if (context.mounted) showSnack(context, e.toString(), error: true);
          }),
        ),
      ]),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Card(
          child: ListTile(
            leading: GestureDetector(
              onTap: () => pickAndUploadPhoto(context, ref),
              child: Stack(clipBehavior: Clip.none, children: [
                CircleAvatar(
                  radius: 26,
                  backgroundImage: me['photo_url'] == null ? null : NetworkImage(me['photo_url'].toString()),
                  child: me['photo_url'] == null
                      ? Text(session.firstName.isEmpty ? '?' : session.firstName[0], style: const TextStyle(fontSize: 20))
                      : null,
                ),
                const Positioned(
                  right: -4,
                  bottom: -4,
                  child: CircleAvatar(radius: 11, child: Icon(Icons.camera_alt, size: 13)),
                ),
              ]),
            ),
            title: Text(me['full_name']?.toString() ?? ''),
            subtitle: Text('${me['mobile_number'] ?? ''}\n${me['email'] ?? 'No email'} · ${ratingText(me['rating'] as Map?)}'),
            isThreeLine: true,
            trailing: IconButton(
              tooltip: 'Edit',
              icon: const Icon(Icons.edit),
              onPressed: () => showDialog(context: context, builder: (_) => _EditProfileDialog(me: me)),
            ),
          ),
        ),
        const SizedBox(height: 8),
        Card(
          child: Column(children: [
            ListTile(
              title: const Text('Roles'),
              subtitle: Text(session.roles.map((r) => r[0].toUpperCase() + r.substring(1)).join(', ')),
            ),
            ListTile(
              title: const Text('CNIC verification'),
              trailing: StatusChip(status: (me['cnic_status'] ?? 'NOT_SUBMITTED').toString()),
            ),
            if (driver != null)
              ListTile(
                title: const Text('Driver verification'),
                trailing: StatusChip(status: driver['status'].toString()),
              ),
            if (vehicle != null)
              ListTile(
                leading: const Icon(Icons.directions_car),
                title: Text('${vehicle['make']} ${vehicle['model']} · ${vehicle['color']}'),
                subtitle: Text('${vehicle['registration_number']} · ${vehicle['manufacture_year']}'),
              ),
          ]),
        ),
        const SizedBox(height: 8),
        if (session.isDriver)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Text('App mode'),
                const SizedBox(height: 8),
                SegmentedButton<String>(
                  segments: const [
                    ButtonSegment(value: 'rider', label: Text('Rider'), icon: Icon(Icons.person_pin_circle)),
                    ButtonSegment(value: 'driver', label: Text('Driver'), icon: Icon(Icons.drive_eta)),
                  ],
                  selected: {session.mode},
                  onSelectionChanged: (s) => session.switchMode(s.first),
                ),
              ]),
            ),
          )
        else
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                const Text('Want to earn by driving? Apply for the driver role, then upload your '
                    'licence and vehicle documents for review.'),
                const SizedBox(height: 12),
                BusyButton(
                  label: 'Become a driver',
                  icon: Icons.drive_eta,
                  tonal: true,
                  onPressed: () async {
                    try {
                      await session.api.post('/users/me/roles/driver');
                      await session.reloadMe();
                      if (context.mounted) showSnack(context, 'Driver role added. Upload your documents next.');
                    } on ApiException catch (e) {
                      if (context.mounted) showSnack(context, e.message, error: true);
                    }
                  },
                ),
              ]),
            ),
          ),
        const SizedBox(height: 8),
        Card(
          child: Column(children: [
            ListTile(
              leading: const Icon(Icons.contact_phone),
              title: const Text('Emergency contacts'),
              subtitle: const Text('Shown when you press SOS'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const EmergencyContactsScreen())),
            ),
            ListTile(
              leading: const Icon(Icons.groups),
              title: const Text('Shared ride fare split'),
              subtitle: const Text('See what each passenger would pay'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const FareSplitScreen())),
            ),
            ListTile(
              leading: const Icon(Icons.password),
              title: const Text('Change password'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const ChangePasswordScreen())),
            ),
          ]),
        ),
        const SizedBox(height: 16),
        BusyButton(
          label: 'Log out',
          icon: Icons.logout,
          tonal: true,
          onPressed: () async {
            if (await confirmDialog(context, title: 'Log out?', message: 'You will need to log in again.',
                confirmLabel: 'Log out')) {
              await session.logout();
            }
          },
        ),
      ]),
    );
  }
}

class _EditProfileDialog extends ConsumerStatefulWidget {
  const _EditProfileDialog({required this.me});

  final Map me;

  @override
  ConsumerState<_EditProfileDialog> createState() => _EditProfileDialogState();
}

class _EditProfileDialogState extends ConsumerState<_EditProfileDialog> {
  final _form = GlobalKey<FormState>();
  late final _name = TextEditingController(text: widget.me['full_name']?.toString() ?? '');
  late final _email = TextEditingController(text: widget.me['email']?.toString() ?? '');
  Map<String, String> _fieldErrors = const {};
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _email.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    final session = ref.read(sessionProvider);
    try {
      await session.api.patch('/users/me', body: {
        'full_name': _name.text.trim(),
        'email': _email.text.trim().isEmpty ? null : _email.text.trim(),
      });
      await session.reloadMe();
      if (mounted) Navigator.pop(context);
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.message;
        _fieldErrors = e.fieldErrors;
      });
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Edit profile'),
        content: Form(
          key: _form,
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            TextFormField(controller: _name, validator: Validate.name,
                decoration: InputDecoration(labelText: 'Full name', errorText: _fieldErrors['full_name'])),
            const SizedBox(height: 12),
            TextFormField(controller: _email, validator: Validate.optionalEmail, keyboardType: TextInputType.emailAddress,
                decoration: InputDecoration(labelText: 'Email (optional)', errorText: _fieldErrors['email'])),
            if (_error != null) ...[const SizedBox(height: 12), Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error))],
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          SizedBox(width: 120, child: BusyButton(label: 'Save', onPressed: _save)),
        ],
      );
}
