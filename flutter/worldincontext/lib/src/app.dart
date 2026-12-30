import 'dart:async';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'login_screen.dart';
import 'provider_sign_in.dart';
import 'world_controller.dart';
import 'world_screen.dart';

class WorldApp extends StatelessWidget {
  const WorldApp({
    super.key,
    required this.themes,
    required this.session,
    required this.world,
    this.providers,
  });

  final ThemeController themes;
  final ApiSession session;
  final WorldController world;

  /// Null where only a password can be used.
  final ProviderSignIn? providers;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: themes,
    builder: (context, screen) => MaterialApp(
      title: 'WorldInContext',
      debugShowCheckedModeBanner: false,
      locale: const Locale('fr'),
      supportedLocales: const [Locale('fr')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: themes.theme.data(Brightness.light),
      darkTheme: themes.theme.data(Brightness.dark),
      themeMode: themes.mode,
      home: screen,
    ),
    child: _Entrance(
      themes: themes,
      session: session,
      world: world,
      providers: providers,
    ),
  );
}

/// The map, or the login screen when the API refuses to answer without a user.
///
/// The API decides: one that runs without authentication opens the map at once.
class _Entrance extends StatefulWidget {
  const _Entrance({
    required this.themes,
    required this.session,
    required this.world,
    required this.providers,
  });

  final ThemeController themes;
  final ApiSession session;
  final WorldController world;
  final ProviderSignIn? providers;

  @override
  State<_Entrance> createState() => _EntranceState();
}

class _EntranceState extends State<_Entrance> {
  late final StreamSubscription<SessionStatus> _changes;

  @override
  void initState() {
    super.initState();
    _changes = widget.session.changes.listen(_follow);
    unawaited(widget.world.start());
  }

  void _follow(SessionStatus status) {
    switch (status) {
      case SessionStatus.signedIn:
        unawaited(widget.world.start());
      case SessionStatus.signInNeeded || SessionStatus.expired:
        // Closes the windows that are open over the map.
        Navigator.of(context).popUntil((route) => route.isFirst);
        widget.world.clear();
      case SessionStatus.anonymous:
    }
    setState(() {});
  }

  @override
  void dispose() {
    unawaited(_changes.cancel());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final session = widget.session;
    return switch (session.status) {
      SessionStatus.signInNeeded || SessionStatus.expired => LoginScreen(
        themes: widget.themes,
        session: session,
        providers: widget.providers,
      ),
      final status => WorldScreen(
        themes: widget.themes,
        world: widget.world,
        onSignOut: status == SessionStatus.signedIn ? session.signOut : null,
      ),
    };
  }
}
