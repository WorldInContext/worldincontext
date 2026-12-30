import 'package:flutter_api_sdk/flutter_api_sdk.dart';

import 'config.dart';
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

  Loaded<Progress> _progress = const Loaded.nothing();
  Loaded<Progress> get progress => _progress;
  Cancellation? _request;

  String? _countryId;

  /// The country that is detailed. Null for the whole world.
  ProgressCountry? get country => _progress.value?.country(_countryId);

  Loaded<Map<String, KnownTopic>> _known = const Loaded.nothing();

  /// What is known of [country], by code of topic.
  Loaded<Map<String, KnownTopic>> get known => _known;
  Cancellation? _knownRequest;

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
    _request?.cancel();
    _knownRequest?.cancel();
    notify();
  }

  void setPerspective(String perspective) {
    if (perspective == _perspective) return;
    _perspective = perspective;
    _progress = const Loaded.nothing();
    if (_shown) _load();
  }

  /// Null to go back to the whole world.
  void choose(String? countryId) {
    _countryId = countryId;
    // What is known of another country must not stay under the new name.
    _known = const Loaded.nothing();
    _loadKnown();
    notify();
  }

  void retry() {
    _load();
    _loadKnown();
    notify();
  }

  void clear() {
    _request?.cancel();
    _knownRequest?.cancel();
    _shown = false;
    _perspective = null;
    _countryId = null;
    _progress = const Loaded.nothing();
    _known = const Loaded.nothing();
    notify();
  }

  void _load() {
    _request?.cancel();
    final perspective = _perspective;
    if (perspective == null) return;
    final request = _request = Cancellation();
    _progress = Loaded.loading(_progress.value);
    follow(
      request,
      _api.all(
        perspective: perspective,
        language: language,
        cancellation: request,
      ),
      (result) => _progress = result,
    );
  }

  void _loadKnown() {
    _knownRequest?.cancel();
    final id = _countryId;
    if (id == null) return;
    final request = _knownRequest = Cancellation();
    _known = Loaded.loading(_known.value);
    follow(
      request,
      _api.of(id, cancellation: request),
      (result) => _known = result,
    );
  }

  @override
  void dispose() {
    _request?.cancel();
    _knownRequest?.cancel();
    super.dispose();
  }
}
