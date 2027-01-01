import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import 'address.dart';
import 'culture/creations_panel.dart';
import 'politics/politics_view.dart';
import 'search_window.dart';
import 'ties.dart';
import 'world_controller.dart';

class ViewParser extends RouteInformationParser<WorldAddress> {
  const ViewParser();

  /// At once, so that the first image is not empty.
  @override
  Future<WorldAddress> parseRouteInformation(RouteInformation information) =>
      SynchronousFuture(WorldAddress.parse(information.uri));

  @override
  RouteInformation restoreRouteInformation(WorldAddress configuration) =>
      RouteInformation(uri: configuration.uri);
}

/// Writes the address in the browser. It only adds an entry to its history for a new step.
class ViewProvider extends PlatformRouteInformationProvider {
  ViewProvider(Uri view)
    : super(initialRouteInformation: RouteInformation(uri: view));

  bool _isStep = false;

  /// What comes next can be left with the button that goes back.
  void addStep() => _isStep = true;

  @override
  void routerReportsNewRouteInformation(
    RouteInformation routeInformation, {
    RouteInformationReportingType type = RouteInformationReportingType.none,
  }) {
    super.routerReportsNewRouteInformation(
      routeInformation,
      type: _isStep
          ? RouteInformationReportingType.none
          : RouteInformationReportingType.neglect,
    );
    _isStep = false;
  }
}

/// Keeps the address and the screen together: the page comes from [world], and the windows from
/// the navigator.
class ViewDelegate extends RouterDelegate<WorldAddress>
    with ChangeNotifier, PopNavigatorRouterDelegateMixin<WorldAddress> {
  ViewDelegate({
    required this.world,
    required this.provider,
    required this.site,
    required Widget child,
  }) : _pages = [MaterialPage<void>(child: child)] {
    world.addListener(_follow);
  }

  final WorldController world;
  final ViewProvider provider;

  /// The address of the web version. Null if it is not known.
  final Uri? site;

  final List<Page<void>> _pages;

  @override
  final GlobalKey<NavigatorState> navigatorKey = GlobalKey<NavigatorState>();

  late final _windows = _Windows(_follow);

  /// A window to open once the user can see the application.
  String? _wanted;

  WorldAddress _shown = const WorldAddress();

  /// The step before [_shown], if it is known.
  WorldAddress? _before;

  bool _isRestoring = true;
  bool _isShowing = false;

  @override
  WorldAddress get currentConfiguration => _shown;

  /// The link to what is shown. Null if the address of the application is not known.
  Uri? get link => site?.replace(fragment: '${_shown.uri}');

  WorldAddress get _current =>
      world.address.withWindow(_wanted ?? _addressOf(_windows.name));

  /// The address of a window, from the name of its route.
  String? _addressOf(String? route) => route == WindowAddress.searchRoute
      ? WindowAddress.search(world.search.text)
      : route;

  void _follow() {
    if (_isShowing) return;
    _openWanted();
    final address = _current;
    final wasRestoring = _isRestoring;
    _isRestoring = world.isRestoring || _wanted != null;
    if (address == _shown) return;
    if (!wasRestoring && address.isStepFrom(_shown)) {
      _before = _shown;
      provider.addStep();
    }
    _shown = address;
    notifyListeners();
  }

  @override
  Future<void> setNewRoutePath(WorldAddress address) {
    final navigator = navigatorKey.currentState;
    // A window without an address, such as the choice of the colours, is closed first. The page
    // below it stays, and takes its place in the history again.
    if (navigator != null && _windows.isUnnamed && address == _before) {
      _isShowing = true;
      navigator.pop();
      _isShowing = false;
      provider.addStep();
      return SynchronousFuture(null);
    }
    final search = WindowAddress.readSearch(address.window ?? '');
    final window = search == null ? address.window : WindowAddress.searchRoute;
    _isShowing = true;
    navigator?.popUntil(
      (route) =>
          route.isFirst ||
          address.window != null && route.settings.name == window,
    );
    _wanted = window == _windows.name ? null : address.window;
    if (_wanted == null && search != null) world.search.look(search);
    world.show(address);
    _isShowing = false;
    _before = null;
    _shown = _current;
    _isRestoring = world.isRestoring || _wanted != null;
    _openWanted();
    return SynchronousFuture(null);
  }

  bool _isOpening = false;

  void _openWanted() {
    if (_wanted == null || _isOpening || world.perspectives == null) return;
    _isOpening = true;
    // The navigator may be in the middle of its own changes.
    WidgetsBinding.instance
      ..addPostFrameCallback((_) {
        _isOpening = false;
        final window = _wanted;
        final context = navigatorKey.currentContext;
        if (window == null || context == null) return;
        // The observer tells its name: it must not be a new step.
        _isShowing = true;
        _open(context, window);
        _isShowing = false;
        _wanted = null;
        _follow();
      })
      ..ensureVisualUpdate();
  }

  void _open(BuildContext context, String window) {
    if (WindowAddress.readSearch(window) case final text?) {
      openSearch(context, world, text: text);
    } else if (WindowAddress.readOrganization(window) case (
      :final kind,
      :final id,
    )) {
      openOrganization(context, world.ties, kind, id);
    } else if (window.startsWith('creation:') && window.length > 9) {
      openCreation(context, world.creations, world.people, window.substring(9));
    } else {
      openWindow(context, world.politics, world.people, window, world.day);
    }
  }

  @override
  Widget build(BuildContext context) => Navigator(
    key: navigatorKey,
    pages: _pages,
    observers: [_windows],
    onDidRemovePage: (_) {},
  );

  @override
  void dispose() {
    world.removeListener(_follow);
    super.dispose();
  }
}

/// The windows above the page, by the name of their route.
class _Windows extends NavigatorObserver {
  _Windows(this.onChanged);

  final VoidCallback onChanged;

  final _routes = <Route<Object?>>[];

  /// Of the last one that has an address. Null if there is none.
  String? get name =>
      _routes.map((route) => route.settings.name).nonNulls.lastOrNull;

  bool get isUnnamed =>
      _routes.isNotEmpty && _routes.last.settings.name == null;

  @override
  void didPush(Route<Object?> route, Route<Object?>? previousRoute) {
    if (previousRoute == null) return;
    _routes.add(route);
    onChanged();
  }

  @override
  void didPop(Route<Object?> route, Route<Object?>? previousRoute) =>
      _remove(route);

  @override
  void didRemove(Route<Object?> route, Route<Object?>? previousRoute) =>
      _remove(route);

  void _remove(Route<Object?> route) {
    if (_routes.remove(route)) onChanged();
  }
}
