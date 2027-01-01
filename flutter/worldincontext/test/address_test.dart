import 'package:flutter_test/flutter_test.dart';
import 'package:worldincontext/src/address.dart';

void main() {
  WorldAddress read(String address) => WorldAddress.parse(Uri.parse(address));

  test('an address is read as it was written', () {
    for (final address in [
      '/',
      '/map?day=1914-08-01&borders=un&color=indicator:population&place=france',
      '/map?within=france:regions,bretagne:departments&color=none'
          '&layers=event:war,companies&subject=companies&around=france&mark=12',
      '/map?color=elections&election=fr-2022&line=politics',
      '/map?subject=public-works&filter=%C3%A9cole,+%26+route',
      '/race?indicator=population&year=1990&country=france',
      '/progress?country=france',
      '/hemicycle?day=2023-03-20&chamber=an&ballot=an/16/1&seats=groups',
      '/network?chamber=an&kind=all&node=organization:A%2BB',
      '/front?day=2023-03-20&window=ballot:an/16/1',
      '/map?window=text:an/PJL-1',
      '/race?window=search:saint-%C3%A9ti',
      '/map?window=company:1',
    ]) {
      expect(read(address).toString(), address);
    }
  });

  test('a day is written with four digits', () {
    expect(
      WorldAddress(day: DateTime.utc(117)).toString(),
      '/map?day=0117-01-01',
    );
    expect(read('/map?day=0117-01-01').day, DateTime.utc(117));
  });

  test('anything else is the start', () {
    for (final address in ['', '/nowhere?place=france', 'sign_in=token']) {
      expect(read(address), const WorldAddress());
    }
  });

  test('what is wrong is ignored', () {
    expect(
      read('/map?day=yesterday&year=x&within=,a,:b&layers=,&new=1&place='),
      const WorldAddress(),
    );
    expect(read('/map?day=2020-02-31'), const WorldAddress());
    expect(read('/map?place=%FF&day=2020-01-01'), const WorldAddress());
  });

  test('a choice is a step back, not what follows from it', () {
    bool isStep(String before, String now) =>
        read(now).isStepFrom(read(before));
    expect(isStep('/map?day=2020-01-01', '/map?day=1914-01-01'), isFalse);
    expect(isStep('/race?year=1990', '/race?year=1991'), isFalse);
    expect(isStep('/hemicycle', '/hemicycle?chamber=an&ballot=1'), isFalse);
    expect(isStep('/hemicycle?ballot=1', '/hemicycle?ballot=2'), isTrue);
    expect(isStep('/map', '/map?place=france'), isTrue);
    expect(isStep('/map?place=france', '/map'), isTrue);
    expect(isStep('/map', '/map?window=ballot:1'), isTrue);
    expect(isStep('/map', '/race'), isTrue);
    expect(isStep('/map', '/map?window=search:'), isTrue);
    expect(isStep('/map?window=search:a', '/map?window=search:ab'), isFalse);
    expect(isStep('/map?window=search:a', '/map?window=text:a/b'), isTrue);
  });
}
