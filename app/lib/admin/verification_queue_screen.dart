import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/errors.dart';
import '../core/format.dart';
import '../core/providers.dart';
import '../shared/widgets.dart';
import 'verification_review_screen.dart';

/// S-17 Verification queue: PENDING documents oldest first, filterable by type,
/// paginated (FR-ADM-03, UI-10).
class VerificationQueueScreen extends ConsumerStatefulWidget {
  const VerificationQueueScreen({super.key});

  @override
  ConsumerState<VerificationQueueScreen> createState() => _VerificationQueueScreenState();
}

class _VerificationQueueScreenState extends ConsumerState<VerificationQueueScreen> {
  static const _pageSize = 20;
  String _status = 'PENDING';
  String? _type;
  int _page = 1;
  int _total = 0;
  List<Map<String, dynamic>> _items = const [];
  ApiException? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final body = await ref.read(apiClientProvider).getPage('/admin/verifications', query: {
        'status': _status,
        if (_type != null) 'document_type': _type,
        'page': _page,
        'page_size': _pageSize,
      });
      if (!mounted) return;
      setState(() {
        _items = [for (final i in body['data'] as List) Map<String, dynamic>.from(i as Map)];
        _total = ((body['meta'] as Map)['total'] as num).toInt();
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _filter({String? status, String? type, bool clearType = false}) {
    setState(() {
      if (status != null) _status = status;
      if (type != null || clearType) _type = type;
      _page = 1;
    });
    _load();
  }

  Future<void> _open(Map<String, dynamic> item) async {
    final changed = await Navigator.of(context).push<bool>(
      MaterialPageRoute(builder: (_) => VerificationReviewScreen(documentId: item['id'] as String)),
    );
    if (changed == true) _load();
  }

  @override
  Widget build(BuildContext context) {
    final pages = (_total / _pageSize).ceil().clamp(1, 1 << 30);
    return Scaffold(
      appBar: AppBar(title: const Text('Verifications'), actions: [
        IconButton(tooltip: 'Refresh', onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Wrap(spacing: 16, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            DropdownButton<String>(
              value: _status,
              items: const [
                DropdownMenuItem(value: 'PENDING', child: Text('Pending')),
                DropdownMenuItem(value: 'APPROVED', child: Text('Approved')),
                DropdownMenuItem(value: 'REJECTED', child: Text('Rejected')),
              ],
              onChanged: (v) => _filter(status: v),
            ),
            DropdownButton<String?>(
              value: _type,
              items: const [
                DropdownMenuItem<String?>(value: null, child: Text('All document types')),
                DropdownMenuItem<String?>(value: 'CNIC', child: Text('CNIC')),
                DropdownMenuItem<String?>(value: 'DRIVING_LICENCE', child: Text('Driving licence')),
                DropdownMenuItem<String?>(value: 'VEHICLE_REGISTRATION', child: Text('Vehicle registration')),
              ],
              onChanged: (v) => _filter(type: v, clearType: v == null),
            ),
            Text('$_total document${_total == 1 ? '' : 's'}'),
          ]),
          const SizedBox(height: 8),
          if (_error != null) ErrorBanner(message: _error!.message, onRetry: _load),
          Expanded(
            child: _loading && _items.isEmpty
                ? const LoadingView()
                : _items.isEmpty
                    ? const EmptyView(message: 'Nothing here. The queue is clear.', icon: Icons.task_alt)
                    : Card(
                        child: SingleChildScrollView(
                          child: SizedBox(
                            width: double.infinity,
                            child: DataTable(
                              showCheckboxColumn: false,
                              columns: const [
                                DataColumn(label: Text('Submitted (PKT)')),
                                DataColumn(label: Text('Document')),
                                DataColumn(label: Text('User')),
                                DataColumn(label: Text('Status')),
                              ],
                              rows: [
                                for (final item in _items)
                                  DataRow(
                                    onSelectChanged: (_) => _open(item),
                                    cells: [
                                      DataCell(Text(formatPkt(item['submitted_at'] as String?))),
                                      DataCell(Text(documentLabel(item['document_type'] as String))),
                                      DataCell(Text(item['user_name']?.toString() ?? '')),
                                      DataCell(StatusChip(status: item['status'] as String)),
                                    ],
                                  ),
                              ],
                            ),
                          ),
                        ),
                      ),
          ),
          Row(mainAxisAlignment: MainAxisAlignment.end, children: [
            IconButton(
              tooltip: 'Previous page',
              onPressed: _page > 1 && !_loading ? () { setState(() => _page--); _load(); } : null,
              icon: const Icon(Icons.chevron_left),
            ),
            Text('Page $_page of $pages'),
            IconButton(
              tooltip: 'Next page',
              onPressed: _page < pages && !_loading ? () { setState(() => _page++); _load(); } : null,
              icon: const Icon(Icons.chevron_right),
            ),
          ]),
        ]),
      ),
    );
  }
}
