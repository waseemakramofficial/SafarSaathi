import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/errors.dart';
import '../core/format.dart';
import '../core/providers.dart';
import '../shared/widgets.dart';

/// S-17 Review: submitted data beside the images, the user's profile, Approve and
/// Reject-with-reason (FR-ADM-04..07, UI-07). Pops with true after a decision.
class VerificationReviewScreen extends ConsumerStatefulWidget {
  const VerificationReviewScreen({super.key, required this.documentId});

  final String documentId;

  @override
  ConsumerState<VerificationReviewScreen> createState() => _VerificationReviewScreenState();
}

class _VerificationReviewScreenState extends ConsumerState<VerificationReviewScreen> {
  Map<String, dynamic>? _doc;
  ApiException? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final data = await ref.read(apiClientProvider).get('/admin/verifications/${widget.documentId}');
      if (mounted) {
        setState(() {
          _doc = Map<String, dynamic>.from(data as Map);
          _error = null;
        });
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _approve() async {
    final ok = await confirmDialog(context,
        title: 'Approve ${documentLabel(_doc!['document_type'] as String)}?',
        message: 'Confirm the details match the images.',
        confirmLabel: 'Approve');
    if (!ok) return;
    await _decide('approve', null);
  }

  Future<void> _reject() async {
    final reason = await showDialog<String>(context: context, builder: (_) => const _RejectDialog());
    if (reason == null) return;
    await _decide('reject', reason);
  }

  Future<void> _decide(String action, String? reason) async {
    try {
      final result = await ref.read(apiClientProvider).post(
            '/admin/verifications/${widget.documentId}/$action',
            body: reason == null ? null : {'reason': reason},
          );
      if (!mounted) return;
      final driverStatus = (result as Map)['driver_status'];
      showSnack(context, action == 'approve'
          ? 'Approved${driverStatus != null ? ' · driver status: $driverStatus' : ''}'
          : 'Rejected. The user will see your reason.');
      Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (mounted) showSnack(context, e.message, error: true);
      if (e.code == 'INVALID_STATE_TRANSITION') await _load();
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _doc;
    return Scaffold(
      appBar: AppBar(title: Text(d == null ? 'Review' : 'Review ${documentLabel(d['document_type'] as String)}')),
      body: d == null
          ? (_error == null
              ? const LoadingView()
              : Padding(padding: const EdgeInsets.all(16), child: ErrorBanner(message: _error!.message, onRetry: _load)))
          : LayoutBuilder(builder: (context, constraints) {
              final wide = constraints.maxWidth > 900;
              final details = _Details(doc: d);
              final images = _Images(urls: Map<String, dynamic>.from(d['file_urls'] as Map), onReload: _load);
              final content = wide
                  ? Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      SizedBox(width: 380, child: details),
                      const SizedBox(width: 24),
                      Expanded(child: images),
                    ])
                  : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [details, const SizedBox(height: 16), images]);
              return SingleChildScrollView(padding: const EdgeInsets.all(24), child: content);
            }),
      bottomNavigationBar: d == null || d['status'] != 'PENDING'
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Row(mainAxisAlignment: MainAxisAlignment.end, children: [
                  SizedBox(width: 160, child: BusyButton(label: 'Reject', icon: Icons.close, tonal: true, onPressed: _reject)),
                  const SizedBox(width: 16),
                  SizedBox(width: 160, child: BusyButton(label: 'Approve', icon: Icons.check, onPressed: _approve)),
                ]),
              ),
            ),
    );
  }
}

class _Details extends StatelessWidget {
  const _Details({required this.doc});

  final Map<String, dynamic> doc;

  @override
  Widget build(BuildContext context) {
    final user = doc['user'] as Map?;
    final vehicle = doc['vehicle'] as Map?;
    Widget row(String label, Object? value) => Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            SizedBox(width: 140, child: Text(label, style: Theme.of(context).textTheme.bodySmall)),
            Expanded(child: SelectableText(value?.toString() ?? '—')),
          ]),
        );
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text('Submission', style: Theme.of(context).textTheme.titleMedium)),
              StatusChip(status: doc['status'] as String),
            ]),
            const Divider(),
            row('Type', documentLabel(doc['document_type'] as String)),
            if (doc['document_number'] != null) row('Number', doc['document_number']),
            if (doc['expiry_date'] != null) row('Expiry date', doc['expiry_date']),
            if (vehicle != null) ...[
              row('Registration', vehicle['registration_number']),
              row('Vehicle', '${vehicle['make']} ${vehicle['model']}'),
              row('Colour / year', '${vehicle['color']} · ${vehicle['manufacture_year']}'),
            ],
            row('Submitted', formatPkt(doc['submitted_at'] as String?)),
            if (doc['reviewed_at'] != null) row('Reviewed', formatPkt(doc['reviewed_at'] as String?)),
            if (doc['rejection_reason'] != null) row('Rejection reason', doc['rejection_reason']),
          ]),
        ),
      ),
      if (user != null)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('Submitted by', style: Theme.of(context).textTheme.titleMedium),
              const Divider(),
              row('Name', user['full_name']),
              row('Mobile', user['mobile_number']),
              row('Email', user['email']),
              row('Account', user['status']),
              row('Roles', (user['roles'] as List).join(', ')),
              row('CNIC status', user['cnic_status']),
              if (user['driver_status'] != null) row('Driver status', user['driver_status']),
              row('Joined', formatPkt(user['created_at'] as String?)),
            ]),
          ),
        ),
    ]);
  }
}

class _Images extends StatelessWidget {
  const _Images({required this.urls, required this.onReload});

  final Map<String, dynamic> urls;
  final VoidCallback onReload;

  @override
  Widget build(BuildContext context) {
    Widget image(String label, String? url) => Card(
          clipBehavior: Clip.antiAlias,
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(padding: const EdgeInsets.all(12), child: Text(label, style: Theme.of(context).textTheme.titleSmall)),
            if (url == null)
              const Padding(padding: EdgeInsets.all(24), child: Text('Not provided'))
            else
              InteractiveViewer(
                maxScale: 5,
                child: Image.network(
                  url,
                  fit: BoxFit.contain,
                  height: 420,
                  errorBuilder: (_, __, ___) => Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(children: [
                      const Text('Image link expired or could not load.'),
                      TextButton(onPressed: onReload, child: const Text('Get a fresh link')),
                    ]),
                  ),
                ),
              ),
          ]),
        );
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      image('Front', urls['front'] as String?),
      const SizedBox(height: 16),
      image('Back', urls['back'] as String?),
      const SizedBox(height: 8),
      Text('Image links are valid for 5 minutes.', style: Theme.of(context).textTheme.bodySmall),
    ]);
  }
}

class _RejectDialog extends StatefulWidget {
  const _RejectDialog();

  @override
  State<_RejectDialog> createState() => _RejectDialogState();
}

class _RejectDialogState extends State<_RejectDialog> {
  final _form = GlobalKey<FormState>();
  final _reason = TextEditingController();

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Reject document'),
        content: SizedBox(
          width: 420,
          child: Form(
            key: _form,
            child: TextFormField(
              controller: _reason,
              autofocus: true,
              maxLines: 4,
              maxLength: 500,
              decoration: const InputDecoration(
                labelText: 'Reason shown to the user',
                hintText: 'e.g. Image is blurred; please retake in good light',
              ),
              validator: (v) {
                final n = (v ?? '').trim().length;
                return n < 10 ? 'At least 10 characters' : (n > 500 ? 'At most 500 characters' : null);
              },
            ),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: Theme.of(context).colorScheme.error),
            onPressed: () {
              if (_form.currentState!.validate()) Navigator.pop(context, _reason.text.trim());
            },
            child: const Text('Reject'),
          ),
        ],
      );
}
