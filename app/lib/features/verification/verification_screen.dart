import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors.dart';
import '../../core/format.dart';
import '../../core/providers.dart';
import '../../shared/widgets.dart';
import 'document_forms.dart';

/// S-11 Verification centre: status of each document with the rejection reason and a
/// submit / resubmit action (FR-VER-01..03, 06, 07, 11; UI-09). Refreshes on open and on
/// pull-down (no push notifications in Phase 1).
class VerificationScreen extends ConsumerStatefulWidget {
  const VerificationScreen({super.key});

  @override
  ConsumerState<VerificationScreen> createState() => _VerificationScreenState();
}

class _VerificationScreenState extends ConsumerState<VerificationScreen> {
  Map<String, dynamic>? _status;
  ApiException? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = _status == null);
    try {
      final data = await ref.read(apiClientProvider).get('/verification/status');
      if (!mounted) return;
      setState(() {
        _status = Map<String, dynamic>.from(data as Map);
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _open(Widget page) async {
    final submitted = await Navigator.of(context).push<bool>(MaterialPageRoute(builder: (_) => page));
    if (submitted == true) {
      if (mounted) showSnack(context, 'Submitted. An admin will review it soon.');
      await _load();
      await ref.read(sessionProvider).reloadMe().catchError((_) {});
    }
  }

  Map<String, dynamic>? _doc(String type) {
    final docs = (_status?['documents'] as List?) ?? const [];
    for (final d in docs) {
      if (d is Map && d['document_type'] == type) return Map<String, dynamic>.from(d);
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    final isDriver = session.isDriver;
    final vehicle = _status?['vehicle'] as Map?;
    final driverStatus = _status?['driver_status'] as String?;

    Widget body;
    if (_loading) {
      body = const LoadingView();
    } else if (_status == null) {
      body = ListView(padding: const EdgeInsets.all(16), children: [
        ErrorBanner(message: _error?.message ?? 'Could not load your documents.', onRetry: _load),
      ]);
    } else {
      body = ListView(padding: const EdgeInsets.all(16), children: [
        if (_error != null) ErrorBanner(message: _error!.message, onRetry: _load),
        if (isDriver && driverStatus != null) _DriverStatusCard(status: driverStatus),
        _DocumentCard(
          type: 'CNIC',
          doc: _doc('CNIC'),
          description: 'Required for everyone before booking rides.',
          onSubmit: () => _open(const CnicFormPage()),
        ),
        if (isDriver) ...[
          _DocumentCard(
            type: 'DRIVING_LICENCE',
            doc: _doc('DRIVING_LICENCE'),
            description: 'A valid (not expired) driving licence.',
            onSubmit: () => _open(const LicenceFormPage()),
          ),
          if (vehicle == null)
            Card(
              child: ListTile(
                leading: const Icon(Icons.directions_car),
                title: const Text('Vehicle'),
                subtitle: const Text('Register your car, then upload its registration document.'),
                trailing: FilledButton(onPressed: () => _open(const VehicleFormPage()), child: const Text('Add')),
              ),
            )
          else ...[
            Card(
              child: ListTile(
                leading: const Icon(Icons.directions_car),
                title: Text('${vehicle['make']} ${vehicle['model']} · ${vehicle['color']}'),
                subtitle: Text('${vehicle['registration_number']} · ${vehicle['manufacture_year']}'),
              ),
            ),
            _DocumentCard(
              type: 'VEHICLE_REGISTRATION',
              doc: _doc('VEHICLE_REGISTRATION'),
              description: 'Registration document for this vehicle.',
              onSubmit: () => _open(RegistrationDocFormPage(
                vehicleId: vehicle['id'].toString(),
                vehicleLabel: '${vehicle['make']} ${vehicle['model']} (${vehicle['registration_number']})',
              )),
            ),
          ],
        ] else
          const Card(
            child: ListTile(
              leading: Icon(Icons.info_outline),
              title: Text('Want to drive?'),
              subtitle: Text('Apply for the driver role from your Profile to upload a licence and vehicle documents.'),
            ),
          ),
      ]);
    }

    return Scaffold(
      appBar: AppBar(title: const Text('Documents'), actions: [
        IconButton(tooltip: 'Refresh', onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: RefreshIndicator(onRefresh: _load, child: body),
    );
  }
}

class _DriverStatusCard extends StatelessWidget {
  const _DriverStatusCard({required this.status});

  final String status;

  @override
  Widget build(BuildContext context) {
    final text = switch (status) {
      'VERIFIED' => 'You are verified and can drive with SafarSaathi.',
      'PENDING' => 'All documents submitted. Waiting for admin review.',
      'REJECTED' => 'A document was rejected. Check the reason below and resubmit.',
      _ => 'Submit your CNIC, licence and vehicle registration to get verified.',
    };
    return Card(
      child: ListTile(
        leading: const Icon(Icons.verified_user),
        title: const Text('Driver verification'),
        subtitle: Text(text),
        trailing: StatusChip(status: status),
      ),
    );
  }
}

class _DocumentCard extends StatelessWidget {
  const _DocumentCard({required this.type, required this.doc, required this.description, required this.onSubmit});

  final String type;
  final Map<String, dynamic>? doc;
  final String description;
  final VoidCallback onSubmit;

  @override
  Widget build(BuildContext context) {
    final status = (doc?['status'] ?? 'NOT_SUBMITTED') as String;
    final reason = doc?['rejection_reason'] as String?;
    final canSubmit = doc == null || status == 'REJECTED';
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text(documentLabel(type), style: Theme.of(context).textTheme.titleMedium)),
            StatusChip(status: status),
          ]),
          const SizedBox(height: 4),
          Text(description, style: Theme.of(context).textTheme.bodySmall),
          if (doc != null) ...[
            const SizedBox(height: 4),
            Text('Submitted ${formatPkt(doc!['submitted_at'] as String?)}', style: Theme.of(context).textTheme.bodySmall),
          ],
          if (status == 'REJECTED' && reason != null) ...[
            const SizedBox(height: 8),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(
                color: Theme.of(context).colorScheme.errorContainer,
                borderRadius: BorderRadius.circular(6),
              ),
              child: Text('Reason: $reason', style: TextStyle(color: Theme.of(context).colorScheme.onErrorContainer)),
            ),
          ],
          if (canSubmit) ...[
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerRight,
              child: FilledButton.icon(
                onPressed: onSubmit,
                icon: const Icon(Icons.upload),
                label: Text(doc == null ? 'Submit' : 'Resubmit'),
              ),
            ),
          ],
        ]),
      ),
    );
  }
}
