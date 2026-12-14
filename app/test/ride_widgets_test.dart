// Increment 1b UI pieces that do not need a server.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:safarsaathi/features/ride/ride_common.dart';

void main() {
  test('status text for rider and driver', () {
    expect(statusInfo('REQUESTED', asDriver: false).title, 'Finding you a driver…');
    expect(statusInfo('ACCEPTED', asDriver: false).title, 'Driver is on the way');
    expect(statusInfo('ACCEPTED', asDriver: true).title, 'Head to the pickup');
    expect(statusInfo('NO_DRIVER_FOUND', asDriver: false).title, 'No driver available');
    expect(statusLabel('NO_DRIVER_FOUND'), 'No driver found');
  });

  test('rating label', () {
    expect(ratingText(null), 'New');
    expect(ratingText({'average': null, 'count': 0}), 'New');
    expect(ratingText({'average': 4.5, 'count': 2}), '★ 4.5 (2)');
  });

  testWidgets('fare receipt and timeline', (tester) async {
    await tester.pumpWidget(const MaterialApp(
      home: Scaffold(
        body: Column(children: [
          FareReceipt(fare: {'base': 100, 'distance_charge': 328, 'time_charge': 105, 'total': 533}),
          RideTimeline(history: [
            {'from': null, 'to': 'REQUESTED', 'at': '2026-12-14T10:00:00+00:00', 'by_role': 'rider'},
            {'from': 'REQUESTED', 'to': 'COMPLETED', 'at': '2026-12-14T10:30:00+00:00', 'by_role': 'driver'},
          ]),
        ]),
      ),
    ));
    expect(find.text('PKR 533'), findsOneWidget);
    expect(find.text('Requested'), findsOneWidget);
    expect(find.text('2026-12-14 15:30 · by driver'), findsOneWidget); // shown in Pakistan time
  });

  test('poller never runs two ticks at once', () async {
    var running = 0, maxRunning = 0, calls = 0;
    final p = Poller(const Duration(milliseconds: 10), () async {
      calls++;
      running++;
      maxRunning = running > maxRunning ? running : maxRunning;
      await Future<void>.delayed(const Duration(milliseconds: 35));
      running--;
    });
    p.start();
    await Future<void>.delayed(const Duration(milliseconds: 120));
    p.stop();
    expect(maxRunning, 1);
    expect(calls, greaterThan(1));
  });
}
