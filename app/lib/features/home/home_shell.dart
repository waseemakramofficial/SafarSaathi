import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/providers.dart';
import '../../shared/widgets.dart';
import '../auth/login_screen.dart';
import '../booking/rider_home_screen.dart';
import '../driver/driver_home_screen.dart';
import '../history/history_screen.dart';
import '../profile/profile_screen.dart';
import '../verification/verification_screen.dart';

/// Decides between splash, login and the role-aware app (UI-02).
class AuthGate extends ConsumerStatefulWidget {
  const AuthGate({super.key});

  @override
  ConsumerState<AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends ConsumerState<AuthGate> {
  @override
  void initState() {
    super.initState();
    Future.microtask(() => ref.read(sessionProvider).restore());
  }

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    if (session.restoring) return const Scaffold(body: LoadingView());
    if (!session.isLoggedIn) {
      popToRoot(context);
      return const LoginScreen();
    }
    if (session.isAdmin) return const _AdminOnMobile();
    return const HomeShell();
  }
}

class _AdminOnMobile extends ConsumerWidget {
  const _AdminOnMobile();

  @override
  Widget build(BuildContext context, WidgetRef ref) => Scaffold(
        body: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              const Text('Admin accounts use the web dashboard.', textAlign: TextAlign.center),
              const SizedBox(height: 16),
              BusyButton(label: 'Log out', onPressed: () => ref.read(sessionProvider).logout()),
            ]),
          ),
        ),
      );
}

/// Bottom navigation. Tabs change with the rider/driver mode; one app for both (FR-ROL-03).
class HomeShell extends ConsumerStatefulWidget {
  const HomeShell({super.key});

  @override
  ConsumerState<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends ConsumerState<HomeShell> {
  int _index = 0;
  int _documentsVersion = 0;
  int _tripsVersion = 0;

  /// Opening Trips, Documents or Profile pulls fresh state, so admin decisions and new
  /// trips show up without a manual refresh (no push notifications in Phase 1).
  void _goTo(int index) {
    setState(() {
      _index = index;
      if (index == 1) _tripsVersion++;
      if (index == 2) _documentsVersion++;
    });
    if (index != 0) ref.read(sessionProvider).reloadMe().catchError((_) {});
  }

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    final driverMode = session.mode == 'driver';
    final pages = <Widget>[
      driverMode ? const DriverHomeScreen(key: ValueKey('drive')) : RiderHomeScreen(key: const ValueKey('ride'), onOpenDocuments: () => _goTo(2)),
      HistoryScreen(key: ValueKey('trips-$_tripsVersion-${session.mode}')),
      VerificationScreen(key: ValueKey(_documentsVersion)),
      const ProfileScreen(),
    ];
    return Scaffold(
      body: IndexedStack(index: _index, children: pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: _goTo,
        destinations: [
          NavigationDestination(
            icon: Icon(driverMode ? Icons.drive_eta_outlined : Icons.map_outlined),
            selectedIcon: Icon(driverMode ? Icons.drive_eta : Icons.map),
            label: driverMode ? 'Drive' : 'Ride',
          ),
          const NavigationDestination(
              icon: Icon(Icons.receipt_long_outlined), selectedIcon: Icon(Icons.receipt_long), label: 'Trips'),
          const NavigationDestination(
              icon: Icon(Icons.badge_outlined), selectedIcon: Icon(Icons.badge), label: 'Documents'),
          const NavigationDestination(
              icon: Icon(Icons.person_outline), selectedIcon: Icon(Icons.person), label: 'Profile'),
        ],
      ),
    );
  }
}
