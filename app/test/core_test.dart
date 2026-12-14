import 'package:flutter_test/flutter_test.dart';
import 'package:safarsaathi/core/errors.dart';
import 'package:safarsaathi/core/format.dart';
import 'package:safarsaathi/core/polyline.dart';

void main() {
  group('polyline', () {
    test('handles negative deltas (route going south-west)', () {
      // Encoded from [[33.72150, 73.04330], [33.59730, 72.99000], [33.60000, 73.01000]]
      final pts = decodePolyline('kfylEsgy|LfgWblI{O_|B');
      expect(pts.length, 3);
      expect(pts[1][0], closeTo(33.5973, 1e-9));
      expect(pts[1][1], closeTo(72.99, 1e-9));
      expect(pts[2][1], closeTo(73.01, 1e-9));
    });

    test('decodes the Google reference example', () {
      final pts = decodePolyline('_p~iF~ps|U_ulLnnqC_mqNvxq`@');
      expect(pts, [
        [38.5, -120.2],
        [40.7, -120.95],
        [43.252, -126.453],
      ]);
    });
  });

  group('format', () {
    test('distance, duration and PKR', () {
      expect(formatDistance(850), '850 m');
      expect(formatDistance(8200), '8.2 km');
      expect(formatDuration(1260), '21 min');
      expect(formatDuration(3600), '1 h');
      expect(formatDuration(4000), '1 h 7 min');
      expect(formatPkr(533), 'PKR 533');
      expect(formatPkr(1600), 'PKR 1,600');
      expect(formatPkr(328.5), 'PKR 328.50');
    });

    test('Pakistan time display', () {
      expect(formatPkt('2026-12-14T20:00:00Z'), '2026-12-15 01:00');
      expect(formatPkt(null), '—');
    });

    test('client validators', () {
      expect(Validate.mobile('03001234567'), isNull);
      expect(Validate.mobile('+923001234567'), isNull);
      expect(Validate.mobile('0300123'), isNotNull);
      expect(Validate.password('abc123'), isNotNull);
      expect(Validate.password('Passw0rdX'), isNull);
      expect(Validate.cnic('37405-1234567-1'), isNull);
      expect(Validate.cnic('374051234567'), isNotNull);
      expect(Validate.optionalEmail(''), isNull);
      expect(Validate.optionalEmail('bad'), isNotNull);
    });
  });

  group('ApiException', () {
    test('parses the error envelope with field details', () {
      final e = ApiException.fromEnvelope(422, {
        'error': {
          'code': 'VALIDATION_ERROR',
          'message': 'Some fields are invalid.',
          'details': [
            {'field': 'password', 'message': 'Password must be 8 to 128 characters'}
          ],
        }
      });
      expect(e.code, 'VALIDATION_ERROR');
      expect(e.fieldErrors['password'], 'Password must be 8 to 128 characters');
      expect(e.canRetry, isFalse);
    });

    test('maps technical codes to plain language', () {
      final e = ApiException.fromEnvelope(503, {
        'error': {'code': 'MAPS_UNAVAILABLE', 'message': 'x'}
      });
      expect(e.message, contains('Maps are not responding'));
      expect(e.canRetry, isTrue);
      expect(ApiException.fromEnvelope(500, '<html>').code, 'INTERNAL_ERROR');
      expect(ApiException.network().isNetwork, isTrue);
    });
  });
}
