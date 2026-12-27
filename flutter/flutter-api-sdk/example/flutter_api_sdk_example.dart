// ignore_for_file: avoid_print
import 'package:flutter_api_sdk/flutter_api_sdk.dart';

/// Shows a book of Open Library.
Future<void> main() async {
  final client = ApiClient(Uri.parse('https://openlibrary.org'));
  try {
    final title = await client.get([
      'works',
      'OL45804W.json',
    ], decode: (json) => json['title']! as String);
    print(title);
  } on ApiErrorResponse catch (error) {
    print('Refused: ${error.code}');
  } on ApiException catch (error) {
    print('Failed: $error');
  } finally {
    client.close();
  }
}
