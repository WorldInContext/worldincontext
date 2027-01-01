import 'links_api.dart';
import 'loaded.dart';

/// The links of the territory that is open, and those that the map shows.
class LinksController extends LoadingController {
  LinksController(this._api);

  final LinksApi _api;

  final links = Loaded<Links>();

  /// From the territory to the party whose links are listed: a media, its owner, the owner of
  /// this one. Empty for the links of the territory.
  final List<Party> _path = [];

  /// An organization, a media or a person whose links are listed. Null for the territory.
  Party? get party => _path.lastOrNull;

  /// The one before it. Null if it is the territory.
  Party? get previous => _path.length > 1 ? _path[_path.length - 2] : null;

  final members = Loaded<Links>();

  String? _territory;
  DateTime? _day;

  /// The group on the map, from one day to another.
  Object? _drawn;

  /// What the map shows in place of the indicator. Null if it is the indicator.
  LinkGroup? get drawn {
    final found = (party == null ? links : members).value;
    return found?.groups.where((group) => group.id == _drawn).firstOrNull;
  }

  void open(String territory, DateTime day) {
    if (territory != _territory) {
      _path.clear();
      _drawn = null;
      members.clear();
    }
    _territory = territory;
    _day = day;
    load(
      links,
      (request) =>
          _api.of(Party.territory(territory), day: day, cancellation: request),
    );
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
    members.clear();
    _path.removeLast();
    _drawn = null;
    if (party != null) _loadMembers();
    notify();
  }

  @override
  void translate() {
    askAgain(links);
    askAgain(members);
  }

  @override
  void clear() {
    _territory = null;
    _path.clear();
    _drawn = null;
    super.clear();
  }

  void _loadMembers() => load(
    members,
    (request) => _api.of(party!, day: _day!, cancellation: request),
    // The country of a media, alone, would say nothing on the map.
    then: () => _drawn ??= members.value?.groups
        .where(
          (group) => group.links.where((l) => l.partner.isTerritory).length > 1,
        )
        .firstOrNull
        ?.id,
  );
}
