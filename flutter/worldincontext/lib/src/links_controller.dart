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

  /// From the territory to the party whose links are listed: a media, its owner, the owner of
  /// this one. Empty for the links of the territory.
  final List<Party> _path = [];

  /// An organization, a media or a person whose links are listed. Null for the territory.
  Party? get party => _path.lastOrNull;

  /// The one before it. Null if it is the territory.
  Party? get previous => _path.length > 1 ? _path[_path.length - 2] : null;

  Loaded<Links> _members = const Loaded.nothing();
  Loaded<Links> get members => _members;
  Cancellation? _membersRequest;

  String? _territory;
  DateTime? _day;

  /// The group on the map, from one day to another.
  Object? _drawn;

  /// What the map shows in place of the indicator. Null if it is the indicator.
  LinkGroup? get drawn {
    final found = (party == null ? _links : _members).value;
    return found?.groups.where((group) => group.id == _drawn).firstOrNull;
  }

  void open(String territory, DateTime day) {
    if (territory != _territory) {
      _path.clear();
      _drawn = null;
      _members = const Loaded.nothing();
      _membersRequest?.cancel();
    }
    _territory = territory;
    _day = day;
    _load();
    if (party != null) _loadMembers();
  }

  /// Draws the partners of [group] on the map, or the indicator again.
  void toggle(LinkGroup group) {
    _drawn = _drawn == group.id ? null : group.id;
    notify();
  }

  /// Lists the links of something that is not on the map, and draws the members of an
  /// organization.
  void openParty(Party party) {
    // Two companies can own a part of each other: the path never goes round.
    final known = _path.indexOf(party);
    if (known >= 0) _path.length = known;
    _path.add(party);
    _drawn = null;
    _loadMembers();
    notify();
  }

  /// Goes back to the party before this one, or to the territory.
  void leaveParty() {
    _membersRequest?.cancel();
    _path.removeLast();
    _drawn = null;
    if (party != null) _loadMembers();
    notify();
  }

  void close() {
    _request?.cancel();
    _membersRequest?.cancel();
    _territory = null;
    _path.clear();
    _drawn = null;
    _links = const Loaded.nothing();
    _members = const Loaded.nothing();
    notify();
  }

  /// Asks again for what failed.
  void retry() {
    if (_territory != null && _links.error != null) _load();
    if (party != null && _members.error != null) _loadMembers();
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
    follow(request, _api.of(party!, day: _day!, cancellation: request), (
      result,
    ) {
      _members = result;
      // The country of a media, alone, would say nothing on the map.
      _drawn ??= result.value?.groups
          .where(
            (group) =>
                group.links.where((l) => l.partner.isTerritory).length > 1,
          )
          .firstOrNull
          ?.id;
    });
  }

  @override
  void dispose() {
    _request?.cancel();
    _membersRequest?.cancel();
    super.dispose();
  }
}
