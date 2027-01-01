import 'dart:async';

import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'email_form.dart';
import 'freshness.dart';
import 'languages.dart';
import 'link_screen.dart';
import 'login_screen.dart';
import 'provider_sign_in.dart';
import 'second_factor.dart';
import 'world_controller.dart';
import 'world_screen.dart';

class WorldApp extends StatelessWidget {
  const WorldApp({
    super.key,
    required this.themes,
    required this.languages,
    required this.session,
    required this.world,
    this.providers,
    this.link,
  });

  final ThemeController themes;
  final LanguageController languages;
  final ApiSession session;
  final WorldController world;

  /// Null where only a password can be used.
  final ProviderSignIn? providers;

  /// The link received by e-mail that opened the application.
  final EmailLink? link;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([themes, languages]),
    builder: (context, screen) => MaterialApp(
      title: 'WorldInContext',
      debugShowCheckedModeBanner: false,
      locale: language.locale,
      supportedLocales: [for (final one in languages.offered) one.locale],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: themes.theme.data(Brightness.light),
      darkTheme: themes.theme.data(Brightness.dark),
      themeMode: themes.mode,
      // Above the windows, that are not inside the screen that opens them.
      builder: (context, child) => LanguageScope(
        languages: languages,
        child: ValueListenableBuilder(
          valueListenable: world.freshness,
          builder: (context, sources, child) => FreshnessScope(
            sources: sources,
            today: world.today,
            child: child!,
          ),
          child: child,
        ),
      ),
      home: screen,
    ),
    child: _Entrance(
      themes: themes,
      session: session,
      world: world,
      providers: providers,
      link: link,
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
    required this.link,
  });

  final ThemeController themes;
  final ApiSession session;
  final WorldController world;
  final ProviderSignIn? providers;
  final EmailLink? link;

  @override
  State<_Entrance> createState() => _EntranceState();
}

class _EntranceState extends State<_Entrance> {
  late final StreamSubscription<SessionStatus> _changes;
  late EmailLink? _link = widget.link;
  bool _hasEmails = false;
  bool _hasSecondFactor = false;

  /// The language of the names on the screen.
  Language _named = language;

  @override
  void initState() {
    super.initState();
    _changes = widget.session.changes.listen(_follow);
    unawaited(widget.world.start());
    if (widget.session.status == SessionStatus.signedIn) unawaited(_ask());
  }

  Future<void> _ask() async {
    try {
      final options = await widget.session.options();
      if (mounted) setState(() => _hasEmails = options.hasEmails);
    } on ApiException {
      // Only the button to add an address is missing.
    }
    try {
      await widget.session.secondFactor();
      if (mounted) setState(() => _hasSecondFactor = true);
    } on ApiException {
      if (mounted) setState(() => _hasSecondFactor = false);
    }
  }

  void _follow(SessionStatus status) {
    switch (status) {
      case SessionStatus.signedIn:
        unawaited(widget.world.start());
        unawaited(_ask());
      case SessionStatus.signInNeeded || SessionStatus.expired:
        // Closes the windows that are open over the map.
        Navigator.of(context).popUntil((route) => route.isFirst);
        widget.world.clear();
      case SessionStatus.anonymous || SessionStatus.codeNeeded:
    }
    setState(() {});
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    LanguageScope.of(context);
    if (_named != language) widget.world.translate();
    _named = language;
  }

  @override
  void dispose() {
    unawaited(_changes.cancel());
    super.dispose();
  }

  /// Another language makes every screen again: nothing keeps a text of the one before.
  @override
  Widget build(BuildContext context) =>
      KeyedSubtree(key: ValueKey(language), child: _screen());

  Widget _screen() {
    final session = widget.session;
    final isSignedIn = session.status == SessionStatus.signedIn;
    final link = _link;
    // Adding an address needs its account first.
    if (link != null && (isSignedIn || link.kind != LinkKind.verifyEmail)) {
      return LinkScreen(
        themes: widget.themes,
        session: session,
        link: link,
        onDone: () => setState(() => _link = null),
      );
    }
    return switch (session.status) {
      SessionStatus.signInNeeded || SessionStatus.expired => LoginScreen(
        themes: widget.themes,
        session: session,
        providers: widget.providers,
        isForLink: link != null,
      ),
      SessionStatus.codeNeeded => CodeScreen(
        themes: widget.themes,
        session: session,
      ),
      _ => WorldScreen(
        themes: widget.themes,
        world: widget.world,
        onSignOut: isSignedIn ? session.signOut : null,
        onEmail: isSignedIn && _hasEmails
            ? () => showEmailForm(context, session)
            : null,
        onSecondFactor: isSignedIn && _hasSecondFactor
            ? () => showSecondFactorForm(context, session)
            : null,
      ),
    };
  }
}
