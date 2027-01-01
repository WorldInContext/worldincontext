import '../address.dart';
import '../loaded.dart';
import 'politics_api.dart';

/// The part of a network that is shown: one chamber, and one kind of interest or all of them.
class NetworkPart {
  NetworkPart(Network network, {required String? chamber, String? kind})
    : organizations = [
        for (final organization in network.organizations)
          if (_cut(organization, chamber, kind) case final kept
              when kept.people.length > 1)
            kept,
      ]..sort((a, b) => b.people.length.compareTo(a.people.length));

  static NetworkOrganization _cut(
    NetworkOrganization organization,
    String? chamber,
    String? kind,
  ) => NetworkOrganization(organization.name, [
    for (final link in organization.links)
      if (link.person.chamber == chamber && (kind == null || link.kind == kind))
        link,
  ]);

  /// Those that at least two people declare, the most declared first.
  final List<NetworkOrganization> organizations;

  /// What each person shares with others, in the order of [organizations].
  late final Map<NetworkPerson, List<NetworkOrganization>> shared = () {
    final shared = <NetworkPerson, List<NetworkOrganization>>{};
    for (final organization in organizations) {
      for (final person in organization.people) {
        (shared[person] ??= []).add(organization);
      }
    }
    return shared;
  }();

  /// The members of each group, by name. The largest group comes first.
  late final Map<NetworkGroup, List<NetworkPerson>> groups = () {
    final groups = <NetworkGroup, List<NetworkPerson>>{};
    for (final person in shared.keys) {
      if (person.group case final group?) (groups[group] ??= []).add(person);
    }
    for (final members in groups.values) {
      members.sort((a, b) => a.name.compareTo(b.name));
    }
    return Map.fromEntries(
      groups.entries.toList()
        ..sort((a, b) => b.value.length.compareTo(a.value.length)),
    );
  }();
}

/// Who declares the same organizations on a day. Nothing is asked to the API until it is shown.
class NetworkController extends LoadingController {
  NetworkController(this._api, this._day);

  final PoliticsApi _api;

  DateTime _day;
  DateTime get day => _day;

  bool _shown = false;
  bool get shown => _shown;

  final network = Loaded<Network>();

  /// Those that can be chosen, by code. The one with the most people comes first.
  Map<String, String> get chambers => _chambers;
  Map<String, String> _chambers = const {};

  /// The kinds of interest that link people, in the order of the API.
  Set<String> get kinds => _kinds;
  Set<String> _kinds = const {};

  String? _chamber;

  /// Null until the user chose one.
  String? get chosenChamber => _chamber;
  String? get chamber =>
      _chambers.containsKey(_chamber) ? _chamber : _chambers.keys.firstOrNull;

  /// Shares are the only interests that always name a company, so they come first.
  static const _firstKind = 'shareholding';
  String? _kind = _firstKind;
  String? get chosenKind => _kind;

  /// Null for all of them.
  String? get kind => _kinds.contains(_kind) ? _kind : null;

  /// Null until the network is known.
  NetworkPart? _part;
  NetworkPart? get part => _part;

  /// What was opened, one after the other.
  final _path = <NetworkNode>[];
  NetworkNode? get open => _path.lastOrNull;

  /// What an address puts in the middle, until the network that has it is there.
  String? _wanted;

  /// [open] in an address.
  String? get openKey => switch (open) {
    final node? => _keyOf(node),
    null => _wanted,
  };

  static String _keyOf(NetworkNode node) => switch (node) {
    NetworkPerson(:final scheme, :final code) => 'person:$scheme/$code',
    NetworkOrganization(:final name) => 'organization:$name',
    NetworkGroup(:final name) => 'group:$name',
  };

  /// Shows what an address says. [kind] is [WorldAddress.allKinds] for all of them, and null for the first one.
  void restore({String? chamber, String? kind, String? node}) {
    _chamber = chamber;
    _kind = kind == WorldAddress.allKinds ? null : kind ?? _firstKind;
    _path.clear();
    _wanted = node;
    if (_shown && !network.loading) _cut();
    show();
    notify();
  }

  void show() {
    if (_shown) return;
    _shown = true;
    _load();
    notify();
  }

  void hide() {
    if (!_shown) return;
    _shown = false;
    cancelAll();
    notify();
  }

  void goTo(DateTime day) {
    if (day == _day) return;
    _day = day;
    if (_shown) _load();
  }

  void chooseChamber(String chamber) {
    _chamber = chamber;
    _cut();
    notify();
  }

  void chooseKind(String? kind) {
    _kind = kind;
    _cut();
    notify();
  }

  void lookAt(NetworkNode node) {
    if (node == open) return;
    _wanted = null;
    _path.add(node);
    notify();
  }

  void back() {
    _path.removeLast();
    notify();
  }

  void lookAtAll() {
    _wanted = null;
    _path.clear();
    notify();
  }

  @override
  void clear() {
    _shown = false;
    _wanted = null;
    super.clear();
    _cut();
  }

  void _load() {
    load(
      network,
      (request) => _api.network(day: _day, cancellation: request),
      then: _cut,
    );
    _cut();
  }

  void _cut() {
    // Nothing says that what was open is still in it.
    _path.clear();
    final network = this.network.value;
    if (network == null) {
      _part = null;
      _chambers = const {};
      _kinds = const {};
      return;
    }
    final members = <String, int>{};
    final names = <String, String>{};
    for (final person in network.people) {
      members.update(person.chamber, (count) => count + 1, ifAbsent: () => 1);
      names[person.chamber] = person.chamberName;
    }
    final codes = names.keys.toList()
      ..sort((a, b) => members[b]!.compareTo(members[a]!));
    _chambers = {for (final code in codes) code: names[code]!};
    _kinds = {
      for (final organization in network.organizations)
        for (final link in organization.links)
          if (link.person.chamber == chamber) link.kind,
    };
    final part = _part = NetworkPart(network, chamber: chamber, kind: kind);
    if (_wanted case final wanted?) {
      final found = <NetworkNode>[
        ...part.organizations,
        ...part.shared.keys,
        ...part.groups.keys,
      ].where((node) => _keyOf(node) == wanted).firstOrNull;
      if (found != null) {
        _path.add(found);
        _wanted = null;
      }
    }
  }
}
