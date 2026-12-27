import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'world_controller.dart';
import 'world_screen.dart';

class WorldApp extends StatelessWidget {
  const WorldApp({super.key, required this.themes, required this.world});

  final ThemeController themes;
  final WorldController world;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: themes,
    builder: (context, screen) => MaterialApp(
      title: 'WorldInContext',
      debugShowCheckedModeBanner: false,
      locale: const Locale('fr'),
      supportedLocales: const [Locale('fr')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: themes.theme.data(Brightness.light),
      darkTheme: themes.theme.data(Brightness.dark),
      themeMode: themes.mode,
      home: screen,
    ),
    child: WorldScreen(themes: themes, world: world),
  );
}
