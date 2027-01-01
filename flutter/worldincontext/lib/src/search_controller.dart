import 'dart:async';

import 'loaded.dart';
import 'search_api.dart';

/// What the map shows when something is looked for.
typedef SearchContext = ({DateTime day, String? perspective});

/// The general search: what was typed, and what has this name.
class FindController extends LoadingController {
  FindController(this._api, this._context);

  final SearchApi _api;
  final SearchContext Function() _context;

  /// The API finds nothing with less.
  static const shortest = 2;

  /// Without a break this long, the text is still being typed.
  static const pause = Duration(milliseconds: 250);

  String _text = '';
  String? _kind;
  SearchContext? _asked;
  Timer? _typing;

  final results = Loaded<SearchResults>();

  String get text => _text;

  /// The only kind that is shown. Null for all of them.
  String? get kind => _kind;

  /// Those of the text, whatever [kind] is.
  List<({String kind, int total})> kinds = const [];

  /// Whether [results] are not yet those of [text].
  bool get isWaiting => (_typing?.isActive ?? false) || results.loading;

  bool get isTooShort => _text.trim().length < shortest;

  /// Follows what is typed.
  void type(String text) {
    if (text == _text) return;
    _typing?.cancel();
    _text = text;
    _kind = null;
    if (isTooShort) {
      _forget();
    } else {
      _typing = Timer(pause, _find);
    }
    notify();
  }

  /// Looks for [text] at once. Nothing is asked again if it is already there.
  void look(String text) {
    if (text == _text && _asked == _context()) return;
    _typing?.cancel();
    if (text != _text) _kind = null;
    _text = text;
    isTooShort ? _forget() : _find();
    notify();
  }

  void choose(String? kind) {
    if (kind == _kind) return;
    _typing?.cancel();
    _kind = kind;
    _find();
    notify();
  }

  void _find() {
    final context = _asked = _context();
    final kind = _kind;
    load(
      results,
      (request) => _api.find(
        _text.trim(),
        day: context.day,
        perspective: context.perspective,
        kind: kind,
        cancellation: request,
      ),
      keep: true,
      then: () {
        if (kind == null) kinds = results.value?.kinds ?? const [];
      },
    );
  }

  void _forget() {
    _asked = null;
    results.clear();
    kinds = const [];
  }

  @override
  void translate() => askAgain(results);

  @override
  void clear() {
    _typing?.cancel();
    _text = '';
    _kind = null;
    _forget();
    super.clear();
  }

  @override
  void dispose() {
    _typing?.cancel();
    super.dispose();
  }
}
