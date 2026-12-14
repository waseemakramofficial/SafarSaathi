import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/providers.dart';
import '../features/auth/login_screen.dart';
import '../shared/widgets.dart';
import 'admin_home_screen.dart';
import 'admin_ops_screens.dart';
import 'verification_queue_screen.dart';

/// Flutter Web admin dashboard (SDD §9.9): home + analytics, verifications, users, rides,
/// SOS alerts, fares & settings, audit log.
class AdminApp extends StatelessWidget {
  const AdminApp({super.key});

  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'SafarSaathi Admin',
        debugShowCheckedModeBanner: false,
        theme: safarTheme(),
        home: const _AdminGate(),
      );
}

class _AdminGate extends ConsumerWidget {
  const _AdminGate();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final session = ref.watch(sessionProvider);
    if (session.isLoggedIn && session.isAdmin) return const AdminShell();
    popToRoot(context); // e.g. session expired while a review page was open
    // S-15 Admin login; non-admin accounts are signed out again (FR-ADM-01).
    return LoginScreen(
      title: 'SafarSaathi Admin',
      subtitle: 'Staff sign-in',
      allowRegister: false,
      onLoggedIn: () async {
        if (!session.isAdmin) {
          await session.logout();
          if (context.mounted) {
            showSnack(context, 'This account does not have admin access.', error: true);
          }
        }
      },
    );
  }
}

class AdminShell extends ConsumerStatefulWidget {
  const AdminShell({super.key});

  @override
  ConsumerState<AdminShell> createState() => _AdminShellState();
}

class _AdminShellState extends ConsumerState<AdminShell> {
  int _index = 0;
  int _version = 0;

  /// Re-creating the selected page reloads it, so counters and the queue are current.
  void _select(int index) => setState(() {
        _index = index;
        _version++;
      });

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    return Scaffold(
      body: Row(children: [
        NavigationRail(
          selectedIndex: _index,
          onDestinationSelected: _select,
          labelType: NavigationRailLabelType.all,
          leading: Padding(
            padding: const EdgeInsets.symmetric(vertical: 16),
            child: Icon(Icons.local_taxi, size: 36, color: Theme.of(context).colorScheme.primary),
          ),
          trailing: Expanded(
            child: Align(
              alignment: Alignment.bottomCenter,
              child: Padding(
                padding: const EdgeInsets.only(bottom: 16),
                child: IconButton(
                  tooltip: 'Log out (${session.me?['full_name'] ?? ''})',
                  icon: const Icon(Icons.logout),
                  onPressed: () => session.logout(),
                ),
              ),
            ),
          ),
          destinations: const [
            NavigationRailDestination(icon: Icon(Icons.dashboard_outlined), selectedIcon: Icon(Icons.dashboard), label: Text('Home')),
            NavigationRailDestination(icon: Icon(Icons.fact_check_outlined), selectedIcon: Icon(Icons.fact_check), label: Text('Verifications')),
            NavigationRailDestination(icon: Icon(Icons.people_outline), selectedIcon: Icon(Icons.people), label: Text('Users')),
            NavigationRailDestination(icon: Icon(Icons.local_taxi_outlined), selectedIcon: Icon(Icons.local_taxi), label: Text('Rides')),
            NavigationRailDestination(icon: Icon(Icons.sos_outlined), selectedIcon: Icon(Icons.sos), label: Text('SOS')),
            NavigationRailDestination(icon: Icon(Icons.tune_outlined), selectedIcon: Icon(Icons.tune), label: Text('Fares')),
            NavigationRailDestination(icon: Icon(Icons.history_outlined), selectedIcon: Icon(Icons.history), label: Text('Audit log')),
          ],
        ),
        const VerticalDivider(width: 1),
        Expanded(
          child: IndexedStack(index: _index, children: [
            AdminHomeScreen(key: ValueKey('home$_version'), onOpenQueue: () => _select(1), onOpenSos: () => _select(4)),
            VerificationQueueScreen(key: ValueKey('queue$_version')),
            AdminUsersScreen(key: ValueKey('users$_version')),
            AdminRidesScreen(key: ValueKey('rides$_version')),
            AdminSosScreen(key: ValueKey('sos$_version')),
            AdminFaresScreen(key: ValueKey('fares$_version')),
            AdminAuditScreen(key: ValueKey('audit$_version')),
          ]),
        ),
      ]),
    );
  }
}
