/// Display helpers. Times are shown in Pakistan time (NFR-DAT-01: UTC+5, no DST).
String formatDistance(num meters) =>
    meters < 1000 ? '${meters.round()} m' : '${(meters / 1000).toStringAsFixed(1)} km';

String formatDuration(num seconds) {
  final minutes = (seconds / 60).ceil();
  if (minutes < 60) return '$minutes min';
  final h = minutes ~/ 60, m = minutes % 60;
  return m == 0 ? '$h h' : '$h h $m min';
}

String formatPkr(num amount) {
  final whole = amount.round() == amount;
  final text = whole ? amount.round().toString() : amount.toStringAsFixed(2);
  final parts = text.split('.');
  final digits = parts[0];
  final buf = StringBuffer();
  for (var i = 0; i < digits.length; i++) {
    if (i > 0 && (digits.length - i) % 3 == 0) buf.write(',');
    buf.write(digits[i]);
  }
  return 'PKR ${buf.toString()}${parts.length > 1 ? '.${parts[1]}' : ''}';
}

String formatPkt(String? isoUtc) {
  if (isoUtc == null) return '—';
  final dt = DateTime.tryParse(isoUtc);
  if (dt == null) return isoUtc;
  final pkt = dt.toUtc().add(const Duration(hours: 5));
  String two(int n) => n.toString().padLeft(2, '0');
  return '${pkt.year}-${two(pkt.month)}-${two(pkt.day)} ${two(pkt.hour)}:${two(pkt.minute)}';
}

String documentLabel(String type) => const {
      'CNIC': 'CNIC',
      'DRIVING_LICENCE': 'Driving licence',
      'VEHICLE_REGISTRATION': 'Vehicle registration',
    }[type] ??
    type;

/// Client-side hints only – the backend is the authority (SDD §19.1).
class Validate {
  static final _mobile = RegExp(r'^(03\d{9}|\+923\d{9})$');

  static String? mobile(String? v) {
    final s = (v ?? '').replaceAll(RegExp(r'[\s-]'), '');
    return _mobile.hasMatch(s) ? null : 'Enter a mobile number like 03001234567';
  }

  static String? password(String? v) {
    final s = v ?? '';
    if (s.length < 8) return 'At least 8 characters';
    if (!s.contains(RegExp(r'[A-Za-z]')) || !s.contains(RegExp(r'\d'))) {
      return 'Use at least one letter and one digit';
    }
    return null;
  }

  static String? name(String? v) {
    final s = (v ?? '').trim();
    return s.length < 2 || s.length > 100 ? 'Enter your full name' : null;
  }

  static String? optionalEmail(String? v) {
    final s = (v ?? '').trim();
    if (s.isEmpty) return null;
    return RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$').hasMatch(s) ? null : 'Enter a valid email';
  }

  static String? cnic(String? v) {
    final digits = (v ?? '').replaceAll(RegExp(r'[\s-]'), '');
    return RegExp(r'^\d{13}$').hasMatch(digits) ? null : 'CNIC must be 13 digits';
  }

  static String? required(String? v, String label) => (v ?? '').trim().isEmpty ? '$label is required' : null;
}
