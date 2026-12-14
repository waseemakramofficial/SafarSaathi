// Widget tests for key screens (SDD §21.1 Widget/UI level). Named widget_test.dart so that
// `flutter create .` does not generate its counter-app template here.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:safarsaathi/core/providers.dart';
import 'package:safarsaathi/core/token_storage.dart';
import 'package:safarsaathi/features/auth/login_screen.dart';
import 'package:safarsaathi/shared/widgets.dart';

Widget _wrap(Widget child) => ProviderScope(
      overrides: [
        apiBaseUrlProvider.overrideWithValue('http://localhost:9/api/v1'),
        tokenStorageProvider.overrideWithValue(MemoryTokenStorage()),
      ],
      child: MaterialApp(theme: safarTheme(), home: child),
    );

void main() {
  testWidgets('login screen validates input before calling the API', (tester) async {
    await tester.pumpWidget(_wrap(const LoginScreen()));
    expect(find.text('SafarSaathi'), findsOneWidget);
    expect(find.text('Log in'), findsOneWidget);
    expect(find.text('New here? Create an account'), findsOneWidget);

    await tester.tap(find.text('Log in'));
    await tester.pump();
    expect(find.text('Enter a mobile number like 03001234567'), findsOneWidget);
    expect(find.text('Enter your password'), findsOneWidget);
  });

  testWidgets('admin variant hides registration', (tester) async {
    await tester.pumpWidget(_wrap(const LoginScreen(title: 'SafarSaathi Admin', allowRegister: false)));
    expect(find.text('SafarSaathi Admin'), findsOneWidget);
    expect(find.text('New here? Create an account'), findsNothing);
  });

  testWidgets('status chip labels', (tester) async {
    await tester.pumpWidget(const MaterialApp(
      home: Scaffold(
        body: Column(children: [
          StatusChip(status: 'PENDING'),
          StatusChip(status: 'NOT_SUBMITTED'),
          StatusChip(status: 'VERIFIED'),
        ]),
      ),
    ));
    expect(find.text('Pending review'), findsOneWidget);
    expect(find.text('Not submitted'), findsOneWidget);
    expect(find.text('Verified'), findsOneWidget);
  });

  testWidgets('busy button has a 48 dp touch target', (tester) async {
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: Center(child: BusyButton(label: 'Go', onPressed: () async {}))),
    ));
    expect(tester.getSize(find.byType(FilledButton)).height, greaterThanOrEqualTo(48));
  });
}
