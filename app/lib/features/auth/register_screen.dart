import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/errors.dart';
import '../../core/format.dart';
import '../../core/providers.dart';
import '../../shared/widgets.dart';

/// S-02 Register (FR-AUTH-01..03). On success the user is logged in as a rider.
class RegisterScreen extends ConsumerStatefulWidget {
  const RegisterScreen({super.key});

  @override
  ConsumerState<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends ConsumerState<RegisterScreen> {
  final _form = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _mobile = TextEditingController();
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  String? _error;
  Map<String, String> _fieldErrors = const {};

  @override
  void dispose() {
    for (final c in [_name, _mobile, _email, _password, _confirm]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _submit() async {
    setState(() {
      _error = null;
      _fieldErrors = const {};
    });
    if (!_form.currentState!.validate()) return;
    try {
      await ref.read(sessionProvider).register(
            fullName: _name.text.trim(),
            mobile: _mobile.text.trim(),
            password: _password.text,
            email: _email.text,
          );
      if (mounted) Navigator.of(context).popUntil((r) => r.isFirst);
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _error = e.message;
          _fieldErrors = e.fieldErrors;
        });
      }
    }
  }

  InputDecoration _dec(String label, String field, {String? hint, IconData? icon}) => InputDecoration(
        labelText: label,
        hintText: hint,
        prefixIcon: icon == null ? null : Icon(icon),
        errorText: _fieldErrors[field],
      );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Create account')),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Form(
                key: _form,
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  TextFormField(controller: _name, textCapitalization: TextCapitalization.words,
                      decoration: _dec('Full name', 'full_name', icon: Icons.person), validator: Validate.name),
                  const SizedBox(height: 16),
                  TextFormField(controller: _mobile, keyboardType: TextInputType.phone,
                      decoration: _dec('Mobile number', 'mobile_number', hint: '03001234567', icon: Icons.phone),
                      validator: Validate.mobile),
                  const SizedBox(height: 16),
                  TextFormField(controller: _email, keyboardType: TextInputType.emailAddress,
                      decoration: _dec('Email (optional)', 'email', icon: Icons.email), validator: Validate.optionalEmail),
                  const SizedBox(height: 16),
                  TextFormField(controller: _password, obscureText: true,
                      decoration: _dec('Password', 'password', icon: Icons.lock)
                          .copyWith(helperText: 'At least 8 characters with a letter and a digit'),
                      validator: Validate.password),
                  const SizedBox(height: 16),
                  TextFormField(controller: _confirm, obscureText: true,
                      decoration: _dec('Confirm password', 'confirm', icon: Icons.lock_outline),
                      validator: (v) => v == _password.text ? null : 'Passwords do not match'),
                  if (_error != null) ...[const SizedBox(height: 16), ErrorBanner(message: _error!)],
                  const SizedBox(height: 24),
                  BusyButton(label: 'Create account', onPressed: _submit),
                ]),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
