import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:worldincontext/src/json.dart';

typedef Json = Map<String, Object?>;

Json read(String path) => jsonDecode(File(path).readAsStringSync()) as Json;

/// The differences between [value] and an OpenAPI [schema]; enough for this contract.
Iterable<String> problems(
  Object? value,
  Json schema,
  Json schemas,
  String path,
) sync* {
  if (schema[r'$ref'] case final String reference) {
    schema = schemas[reference.split('/').last]! as Json;
  }
  if (schema['allOf'] case final List<Object?> parts) {
    final all = [
      for (final part in parts.cast<Json>())
        if (part[r'$ref'] case final String reference)
          schemas[reference.split('/').last]! as Json
        else
          part,
    ];
    schema = {
      'type': 'object',
      'properties': {for (final part in all) ...part['properties']! as Json},
      'required': [
        for (final part in all) ...?part['required'] as List<Object?>?,
      ],
    };
  }
  if (schema['oneOf'] case final List<Object?> options) {
    final fits = options.any(
      (option) => problems(value, option! as Json, schemas, path).isEmpty,
    );
    if (!fits) yield '$path: $value fits no option';
    return;
  }
  final types = switch (schema['type']) {
    final List<Object?> types => types,
    final type => [type],
  };
  final type = switch (value) {
    null => 'null',
    String() => 'string',
    bool() => 'boolean',
    int() => 'integer',
    double() => 'number',
    List() => 'array',
    _ => 'object',
  };
  // A number can be written without decimals.
  if (!types.contains(type) &&
      !(type == 'integer' && types.contains('number'))) {
    yield '$path is $type instead of $types';
  } else if (value is Json && schema['properties'] != null) {
    final properties = schema['properties']! as Json;
    for (final name in schema['required'] as List<Object?>? ?? const []) {
      if (!value.containsKey(name)) yield '$path.$name is missing';
    }
    for (final MapEntry(:key, value: item) in value.entries) {
      final expected = properties[key];
      if (expected == null) {
        yield '$path.$key is not in the contract';
      } else {
        yield* problems(item, expected as Json, schemas, '$path.$key');
      }
    }
  } else if (value is List<Object?>) {
    for (final item in value) {
      yield* problems(item, schema['items']! as Json, schemas, '$path[]');
    }
  }
}

/// The fixtures are answers of the real API. If its contract changes, this test fails until
/// they are recorded again, and the tests of the application then show what breaks.
void main() {
  final contract = read('../../contracts/worldincontext/v1/openapi.json');
  final schemas = (contract['components']! as Json)['schemas']! as Json;

  for (final (file, schema) in [
    ('perspectives', 'QueryResult'),
    ('indicators', 'Indicators'),
    ('timeline', 'Timeline'),
    ('map-1980', 'Map'),
    ('map-2020', 'Map'),
    ('france-1980', 'Profile'),
    ('france-2020', 'Profile'),
    ('parliament', 'Parliament'),
    ('ballots', 'Ballot'),
    ('laws', 'Laws'),
    ('text', 'Text'),
    ('votes', 'PersonVotes'),
    ('declaration', 'Declaration'),
    ('career', 'Career'),
    ('person', 'Person'),
    ('network', 'Network'),
    ('chambers', 'Chambers'),
    ('race', 'Race'),
    ('ranks', 'Ranks'),
    ('topics', 'Topics'),
    ('freshness', 'Freshness'),
    ('progress', 'Progress'),
    ('search', 'SearchResults'),
    ('territory-progress', 'TerritoryProgress'),
    ('front', 'Front'),
    ('report', 'Report'),
    ('government-1980', 'Government'),
    ('government-2020', 'Government'),
    ('emblems', 'Emblems'),
    ('wikidata', 'TerritoryItem'),
    ('links', 'Links'),
    ('members', 'Links'),
    ('works-2020', 'WorkPlaces'),
    ('works-town-2020', 'PlaceWorks'),
    ('companies-1980', 'Companies'),
    ('company', 'Company'),
    ('institutions', 'Companies'),
    ('heritage', 'Sites'),
    ('site', 'SiteDetail'),
    ('biographies', 'KnownPeople'),
    ('biography', 'PersonDetail'),
    ('creations', 'KnownCreations'),
    ('creation', 'CreationDetail'),
    ('events', 'Events'),
    ('history', 'Events'),
    ('conflict-zones', 'ConflictZones'),
    ('infrastructure-kinds', 'InfrastructureKinds'),
    ('infrastructures-points', 'Infrastructures'),
    ('infrastructures-lines', 'Infrastructures'),
    ('infrastructure-figures', 'InfrastructureFigures'),
    ('elections', 'Elections'),
    ('election-map', 'ElectionMap'),
    ('election-result', 'ElectionResult'),
    ('territory-elections', 'TerritoryElections'),
    ('unavailable', 'ErrorBody'),
    ('tokens', 'Tokens'),
  ]) {
    test('$file.json follows the contract', () {
      final json = read('test/fixtures/$file.json');
      expect(
        problems(json, schemas[schema]! as Json, schemas, schema),
        isEmpty,
      );
    });
  }

  test('the routes and parameters used are in the contract', () {
    final paths = contract['paths']! as Json;
    Set<Object?> required(String path) => {
      for (final parameter
          in ((paths[path]! as Json)['get']! as Json)['parameters']
                  as List<Object?>? ??
              const [])
        if ((parameter! as Json)['required'] == true)
          (parameter as Json)['name'],
    };
    expect(required('/v1/indicators'), isEmpty);
    expect(required('/v1/topics'), isEmpty);
    expect(required('/v1/heritage'), {'at'});
    expect(required('/v1/heritage/{id}'), {'id', 'at'});
    expect(required('/v1/biographies'), {'at', 'perspective'});
    expect(required('/v1/biographies/{code}'), {'code'});
    expect(required('/v1/creations'), {'at', 'perspective'});
    expect(required('/v1/creations/{code}'), {'code'});
    expect(required('/v1/search'), {'text', 'at', 'language'});
    expect(required('/v1/map'), {'at', 'perspective', 'language'});
    expect(required('/v1/timeline'), {'perspective'});
    expect(required('/v1/territories/{id}'), {'id', 'at', 'language'});
    expect(required('/v1/queries/{id}'), {'id'});
    expect(required('/v1/infrastructure-kinds'), isEmpty);
    expect(required('/v1/infrastructures'), {'at', 'kind', 'perspective'});
    expect(required('/v1/infrastructures/{record}/figures'), {'record', 'at'});
    expect(required('/v1/territories/{id}/ranks'), {'id', 'at', 'perspective'});
    expect(required('/v1/territories/{id}/parliament'), {'id', 'at'});
    expect(required('/v1/territories/{id}/emblems'), {'id', 'at'});
    expect(required('/v1/territories/{id}/wikidata'), {'id', 'at'});
    expect(required('/v1/links/{kind}/{key}'), {
      'kind',
      'key',
      'at',
      'language',
    });
    expect(required('/v1/ballots/{id}'), {'id'});
    expect(required('/v1/territories/{id}/laws'), {'id', 'at'});
    expect(required('/v1/chambers/{chamber}/texts/{code}'), {
      'chamber',
      'code',
    });
    expect(required('/v1/people/{scheme}/{code}'), {'scheme', 'code'});
    expect(required('/v1/people/{scheme}/{code}/career'), {
      'scheme',
      'code',
      'at',
    });
    expect(required('/v1/people/{scheme}/{code}/declaration'), {
      'scheme',
      'code',
      'at',
    });
    expect(required('/v1/people/{scheme}/{code}/votes'), {
      'scheme',
      'code',
      'until',
    });
    expect(required('/v1/chambers/{chamber}/sittings/{sitting}/report'), {
      'chamber',
      'sitting',
    });
    expect(required('/v1/network'), {'at'});
    expect(required('/v1/chambers'), {'at'});
    expect(required('/v1/front'), {'at'});
    expect(required('/v1/race'), {
      'indicator',
      'perspective',
      'at',
      'language',
    });
    expect(required('/v1/progress'), {'perspective', 'language'});
    expect(required('/v1/territories/{id}/progress'), {'id'});
    expect(required('/v1/events'), {'at'});
    expect(required('/v1/territories/{id}/events'), {
      'id',
      'at',
      'perspective',
    });
    expect(required('/v1/elections'), isEmpty);
    expect(required('/v1/elections/{code}/map'), {'code', 'at', 'perspective'});
    expect(required('/v1/elections/{code}/territories/{id}'), {'code', 'id'});
    expect(required('/v1/territories/{id}/elections'), {'id', 'at'});
    expect(required('/v1/works'), {'at'});
    expect(required('/v1/companies'), {'at', 'perspective'});
    expect(required('/v1/companies/{id}'), {'id'});
    expect(required('/v1/institutions'), {'at', 'perspective'});
    expect(required('/v1/institutions/{id}'), {'id'});
    expect(required('/v1/works/places/{id}'), {'id', 'at'});
  });

  test('the routes of the session are in the contract', () {
    final paths = contract['paths']! as Json;
    for (final route in ['login', 'refresh', 'logout']) {
      expect(paths['/v1/auth/$route'], containsPair('post', anything));
    }
    Object? properties(String name) =>
        ((schemas[name]! as Json)['properties']! as Json).keys;
    expect(
      properties('Credentials'),
      unorderedEquals(['username', 'password']),
    );
    expect(properties('RefreshToken'), ['refresh_token']);
  });

  test('a day is written as the API expects', () {
    expect(isoDay(DateTime.utc(1980, 6, 1)), '1980-06-01');
  });
}
