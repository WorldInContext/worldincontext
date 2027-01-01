import 'languages.dart';
import 'loaded.dart';
import 'progress_api.dart';

/// What is known of the countries of today. Nothing is asked to the API until it is shown.
class ProgressController extends LoadingController {
  ProgressController(this._api);

  final ProgressApi _api;

  bool _shown = false;
  bool get shown => _shown;

  String? _perspective;

  /// The map that says which countries exist. Null until it is known.
  String? get perspective => _perspective;

  final progress = Loaded<Progress>();

  String? _countryId;
  String? get countryId => _countryId;

  /// The country that is detailed. Null for the whole world.
  ProgressCountry? get country => progress.value?.country(_countryId);

  /// What is known of [country], by code of topic.
  final known = Loaded<Map<String, KnownTopic>>();

  void show({String? countryId}) {
    if (_shown) return;
    _shown = true;
    // It can have changed since the last time.
    _load();
    if (countryId != null && countryId != _countryId) {
      choose(countryId);
    } else {
      _loadKnown();
      notify();
    }
  }

  void hide() {
    if (!_shown) return;
    _shown = false;
    cancelAll();
    notify();
  }

  void setPerspective(String perspective) {
    if (perspective == _perspective) return;
    _perspective = perspective;
    progress.clear();
    if (_shown) _load();
  }

  /// Null to go back to the whole world.
  void choose(String? countryId) {
    _countryId = countryId;
    // What is known of another country must not stay under the new name.
    known.clear();
    _loadKnown();
    notify();
  }

  @override
  void translate() => askAgain(progress);

  @override
  void clear() {
    _shown = false;
    _perspective = null;
    _countryId = null;
    super.clear();
  }

  void _load() {
    final perspective = _perspective;
    if (perspective == null) return;
    load(
      progress,
      (request) => _api.all(
        perspective: perspective,
        language: language.code,
        cancellation: request,
      ),
      keep: true,
    );
  }

  void _loadKnown() {
    final id = _countryId;
    if (id == null) return;
    load(known, (request) => _api.of(id, cancellation: request), keep: true);
  }
}
