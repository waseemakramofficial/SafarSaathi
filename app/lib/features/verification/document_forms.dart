import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors.dart';
import '../../core/format.dart';
import '../../core/providers.dart';
import '../../shared/widgets.dart';
import 'image_picker_field.dart';

/// Common page frame for the document forms. Pops with `true` after a successful submit.
class _FormPage extends StatelessWidget {
  const _FormPage({required this.title, required this.children});

  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(title)),
        body: SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
          ),
        ),
      );
}

const _photoTip = 'Place the document on a flat surface in good light. All text must be readable.';

// ------------------------------------------------------------------ CNIC (FR-VER-01)
class CnicFormPage extends ConsumerStatefulWidget {
  const CnicFormPage({super.key});

  @override
  ConsumerState<CnicFormPage> createState() => _CnicFormPageState();
}

class _CnicFormPageState extends ConsumerState<CnicFormPage> {
  final _form = GlobalKey<FormState>();
  final _number = TextEditingController();
  PickedImage? _front, _back;
  ApiException? _error;
  bool _triedSubmit = false;

  @override
  void dispose() {
    _number.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    setState(() {
      _triedSubmit = true;
      _error = null;
    });
    if (!_form.currentState!.validate() || _front == null || _back == null) return;
    try {
      await ref.read(apiClientProvider).postMultipart('/verification/cnic', () => FormData.fromMap({
            'cnic_number': _number.text.trim(),
            'front_image': _front!.toMultipart(),
            'back_image': _back!.toMultipart(),
          }));
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) => _FormPage(title: 'Submit CNIC', children: [
        Form(
          key: _form,
          child: TextFormField(
            controller: _number,
            keyboardType: TextInputType.number,
            decoration: InputDecoration(labelText: 'CNIC number', hintText: '37405-1234567-1',
                errorText: _error?.fieldErrors['cnic_number']),
            validator: Validate.cnic,
          ),
        ),
        const SizedBox(height: 16),
        ImagePickerField(label: 'Front of CNIC', hint: _photoTip, onChanged: (i) => setState(() => _front = i),
            errorText: _triedSubmit && _front == null ? 'Front image is required' : _error?.fieldErrors['front_image']),
        const SizedBox(height: 16),
        ImagePickerField(label: 'Back of CNIC', onChanged: (i) => setState(() => _back = i),
            errorText: _triedSubmit && _back == null ? 'Back image is required' : _error?.fieldErrors['back_image']),
        if (_error != null) ...[const SizedBox(height: 16), ErrorBanner(message: _error!.message)],
        const SizedBox(height: 24),
        BusyButton(label: 'Submit for review', icon: Icons.upload, onPressed: _submit),
      ]);
}

// ------------------------------------------------------------------ licence (FR-VER-02, 08)
class LicenceFormPage extends ConsumerStatefulWidget {
  const LicenceFormPage({super.key});

  @override
  ConsumerState<LicenceFormPage> createState() => _LicenceFormPageState();
}

class _LicenceFormPageState extends ConsumerState<LicenceFormPage> {
  final _form = GlobalKey<FormState>();
  final _number = TextEditingController();
  DateTime? _expiry;
  PickedImage? _front, _back;
  ApiException? _error;
  bool _triedSubmit = false;

  @override
  void dispose() {
    _number.dispose();
    super.dispose();
  }

  String? get _expiryText => _expiry == null
      ? null
      : '${_expiry!.year}-${_expiry!.month.toString().padLeft(2, '0')}-${_expiry!.day.toString().padLeft(2, '0')}';

  Future<void> _pickExpiry() async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: _expiry ?? now.add(const Duration(days: 365)),
      firstDate: now.add(const Duration(days: 1)), // expired licences are not accepted
      lastDate: DateTime(now.year + 20),
      helpText: 'Licence expiry date',
    );
    if (picked != null) setState(() => _expiry = picked);
  }

  Future<void> _submit() async {
    setState(() {
      _triedSubmit = true;
      _error = null;
    });
    if (!_form.currentState!.validate() || _expiry == null || _front == null) return;
    try {
      await ref.read(apiClientProvider).postMultipart('/verification/driving-licence', () => FormData.fromMap({
            'licence_number': _number.text.trim(),
            'expiry_date': _expiryText,
            'front_image': _front!.toMultipart(),
            if (_back != null) 'back_image': _back!.toMultipart(),
          }));
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) => _FormPage(title: 'Submit driving licence', children: [
        Form(
          key: _form,
          child: TextFormField(
            controller: _number,
            textCapitalization: TextCapitalization.characters,
            decoration: InputDecoration(labelText: 'Licence number', errorText: _error?.fieldErrors['licence_number']),
            validator: (v) => Validate.required(v, 'Licence number') ??
                ((v ?? '').trim().length > 30 ? 'Maximum 30 characters' : null),
          ),
        ),
        const SizedBox(height: 16),
        OutlinedButton.icon(
          style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48), alignment: Alignment.centerLeft),
          onPressed: _pickExpiry,
          icon: const Icon(Icons.event),
          label: Text(_expiryText == null ? 'Choose expiry date' : 'Expires on $_expiryText'),
        ),
        if ((_triedSubmit && _expiry == null) || _error?.fieldErrors['expiry_date'] != null)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(_error?.fieldErrors['expiry_date'] ?? 'Expiry date is required',
                style: TextStyle(color: Theme.of(context).colorScheme.error, fontSize: 12)),
          ),
        const SizedBox(height: 16),
        ImagePickerField(label: 'Licence (front)', hint: _photoTip, onChanged: (i) => setState(() => _front = i),
            errorText: _triedSubmit && _front == null ? 'Front image is required' : _error?.fieldErrors['front_image']),
        const SizedBox(height: 16),
        ImagePickerField(label: 'Licence (back)', required: false, onChanged: (i) => setState(() => _back = i)),
        if (_error != null) ...[const SizedBox(height: 16), ErrorBanner(message: _error!.message)],
        const SizedBox(height: 24),
        BusyButton(label: 'Submit for review', icon: Icons.upload, onPressed: _submit),
      ]);
}

// ------------------------------------------------------------------ vehicle details (FR-VER-03)
class VehicleFormPage extends ConsumerStatefulWidget {
  const VehicleFormPage({super.key});

  @override
  ConsumerState<VehicleFormPage> createState() => _VehicleFormPageState();
}

class _VehicleFormPageState extends ConsumerState<VehicleFormPage> {
  final _form = GlobalKey<FormState>();
  final _reg = TextEditingController();
  final _make = TextEditingController();
  final _model = TextEditingController();
  final _color = TextEditingController();
  final _year = TextEditingController();
  ApiException? _error;

  @override
  void dispose() {
    for (final c in [_reg, _make, _model, _color, _year]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _submit() async {
    setState(() => _error = null);
    if (!_form.currentState!.validate()) return;
    try {
      await ref.read(apiClientProvider).post('/driver/vehicle', body: {
        'registration_number': _reg.text.trim(),
        'make': _make.text.trim(),
        'model': _model.text.trim(),
        'color': _color.text.trim(),
        'manufacture_year': int.parse(_year.text.trim()),
      });
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Widget _field(TextEditingController c, String label, String key, {int max = 50, TextInputType? type,
      TextCapitalization caps = TextCapitalization.words}) =>
      Padding(
        padding: const EdgeInsets.only(bottom: 16),
        child: TextFormField(
          controller: c,
          keyboardType: type,
          textCapitalization: caps,
          decoration: InputDecoration(labelText: label, errorText: _error?.fieldErrors[key]),
          validator: (v) => Validate.required(v, label) ?? ((v ?? '').trim().length > max ? 'Maximum $max characters' : null),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final maxYear = DateTime.now().year + 1;
    return _FormPage(title: 'Register vehicle', children: [
      Form(
        key: _form,
        child: Column(children: [
          _field(_reg, 'Registration number', 'registration_number', max: 20, caps: TextCapitalization.characters),
          _field(_make, 'Make (e.g. Suzuki)', 'make'),
          _field(_model, 'Model (e.g. Cultus)', 'model'),
          _field(_color, 'Colour', 'color', max: 30),
          Padding(
            padding: const EdgeInsets.only(bottom: 16),
            child: TextFormField(
              controller: _year,
              keyboardType: TextInputType.number,
              decoration: InputDecoration(labelText: 'Manufacture year', errorText: _error?.fieldErrors['manufacture_year']),
              validator: (v) {
                final y = int.tryParse((v ?? '').trim());
                return y == null || y < 1990 || y > maxYear ? 'Enter a year from 1990 to $maxYear' : null;
              },
            ),
          ),
        ]),
      ),
      const Text('Phase 1 supports cars only. You can register one vehicle.'),
      if (_error != null) ...[const SizedBox(height: 16), ErrorBanner(message: _error!.message)],
      const SizedBox(height: 24),
      BusyButton(label: 'Save vehicle', icon: Icons.save, onPressed: _submit),
    ]);
  }
}

// ------------------------------------------------------------------ registration document (FR-VER-03)
class RegistrationDocFormPage extends ConsumerStatefulWidget {
  const RegistrationDocFormPage({super.key, required this.vehicleId, required this.vehicleLabel});

  final String vehicleId;
  final String vehicleLabel;

  @override
  ConsumerState<RegistrationDocFormPage> createState() => _RegistrationDocFormPageState();
}

class _RegistrationDocFormPageState extends ConsumerState<RegistrationDocFormPage> {
  PickedImage? _front, _back;
  ApiException? _error;
  bool _triedSubmit = false;

  Future<void> _submit() async {
    setState(() {
      _triedSubmit = true;
      _error = null;
    });
    if (_front == null) return;
    try {
      await ref.read(apiClientProvider).postMultipart('/verification/vehicle-registration', () => FormData.fromMap({
            'vehicle_id': widget.vehicleId,
            'front_image': _front!.toMultipart(),
            if (_back != null) 'back_image': _back!.toMultipart(),
          }));
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  @override
  Widget build(BuildContext context) => _FormPage(title: 'Vehicle registration', children: [
        Text('Upload the registration document for ${widget.vehicleLabel}.'),
        const SizedBox(height: 16),
        ImagePickerField(label: 'Registration document (front)', hint: _photoTip, onChanged: (i) => setState(() => _front = i),
            errorText: _triedSubmit && _front == null ? 'Front image is required' : _error?.fieldErrors['front_image']),
        const SizedBox(height: 16),
        ImagePickerField(label: 'Registration document (back)', required: false, onChanged: (i) => setState(() => _back = i)),
        if (_error != null) ...[const SizedBox(height: 16), ErrorBanner(message: _error!.message)],
        const SizedBox(height: 24),
        BusyButton(label: 'Submit for review', icon: Icons.upload, onPressed: _submit),
      ]);
}
