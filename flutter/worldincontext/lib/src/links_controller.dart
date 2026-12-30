import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'links_api.dart';
import 'loaded.dart';

/// The links of the territory that is open, and those that the map shows.
class LinksController extends LoadingController {
  LinksController(this._api);

  final LinksApi _api;

  Loaded<Links> _links = const Loaded.nothing();
  Loaded<Links> get links => _links;
  Cancellation? _request;

  /// An organization whose members are listed. Null for the links of the territory.
  Party? _organization;
  Party? get organization => _organization;

  Loaded<Links> _members = const Loaded.nothing();
  Loaded<Links> get members => _members;
  Cancellation? _membersRequest;

  String? _territory;
  DateTime? _day;

  /// The group on the map, from one day to another.
  Object? _drawn;

  /// What the map shows in place of the indicator. Null if it is the indicator.
  LinkGroup? get drawn {
    final found = (_organization == null ? _links : _members).value;
    return found?.groups.where((group) => group.id == _drawn).firstOrNull;
  }

  void open(String territory, DateTime day) {
    if (territory != _territory) {
      _organization = null;
      _drawn = null;
      _members = const Loaded.nothing();
      _membersRequest?.cancel();
    }
    _territory = territory;
    _day = day;
    _load();
    if (_organization != null) _loadMembers();
  }

  /// Draws the partners of [group] on the map, or the indicator again.
  void toggle(LinkGroup group) {
    _drawn = _drawn == group.id ? null : group.id;
    notify();
  }

  /// Lists the members of an organization, and draws them.
  void openOrganization(Party organization) {
    _organization = organization;
    _drawn = null;
    _loadMembers();
    notify();
  }

  void leaveOrganization() {
    _membersRequest?.cancel();
    _organization = null;
    _drawn = null;
    notify();
  }

  void close() {
    _request?.cancel();
    _membersRequest?.cancel();
    _territory = null;
    _organization = null;
    _drawn = null;
    _links = const Loaded.nothing();
    _members = const Loaded.nothing();
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    if (_territory != null && _links.error != null) _load();
    if (_organization != null && _members.error != null) _loadMembers();
    notify();
  }

  void _load() {
    _request?.cancel();
    final request = _request = Cancellation();
    // Those of another day must not stay under the new one.
    _links = const Loaded.loading();
    follow(
      request,
      _api.of(Party.territory(_territory!), day: _day!, cancellation: request),
      (result) => _links = result,
    );
  }

  void _loadMembers() {
    _membersRequest?.cancel();
    final request = _membersRequest = Cancellation();
    _members = const Loaded.loading();
    follow(
      request,
      _api.of(_organization!, day: _day!, cancellation: request),
      (result) {
        _members = result;
        _drawn ??= result.value?.groups.firstOrNull?.id;
      },
    );
  }

  @override
  void dispose() {
    _request?.cancel();
    _membersRequest?.cancel();
    super.dispose();
  }
}
