import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:worldincontext/src/icons.dart';

void main() {
  test('each icon has the code that the font gives it', () {
    final codes = jsonDecode(
      File('../../design/icons/codepoints.json').readAsStringSync(),
    ) as Map<String, Object?>;
    const icons = <String, IconData>{
      'battle': AppIcons.battle,
      'conflict': AppIcons.conflict,
      'treaty': AppIcons.treaty,
      'revolution': AppIcons.revolution,
      'epidemic': AppIcons.epidemic,
      'earthquake': AppIcons.earthquake,
      'volcano': AppIcons.volcano,
      'flood': AppIcons.flood,
      'power': AppIcons.power,
      'works': AppIcons.works,
      'company': AppIcons.company,
      'elections': AppIcons.elections,
      'laws': AppIcons.laws,
      'public-money': AppIcons.publicMoney,
      'relations': AppIcons.relations,
      'migrations': AppIcons.migrations,
      'society': AppIcons.society,
      'resources': AppIcons.resources,
      'environment': AppIcons.environment,
      'economy': AppIcons.economy,
      'climate': AppIcons.climate,
      'health': AppIcons.health,
      'security': AppIcons.security,
      'languages': AppIcons.languages,
      'agriculture': AppIcons.agriculture,
      'employment': AppIcons.employment,
      'education': AppIcons.education,
      'sanctions': AppIcons.sanctions,
      'trade': AppIcons.trade,
      'logo': AppIcons.logo,
    };
    expect({
      for (final MapEntry(:key, :value) in icons.entries)
        key: value.codePoint.toRadixString(16).toUpperCase(),
    }, codes);
  });

  test('each sector of the progress has an icon', () {
    final progress = jsonDecode(
      File('test/fixtures/progress.json').readAsStringSync(),
    ) as Map<String, Object?>;
    final topics = (progress['topics']! as List<Object?>)
        .cast<Map<String, Object?>>();
    for (final sector in {
      for (final topic in topics) topic['sector']! as String,
    }) {
      expect(AppIcons.ofSector(sector), isNotNull, reason: sector);
    }
  });
}
