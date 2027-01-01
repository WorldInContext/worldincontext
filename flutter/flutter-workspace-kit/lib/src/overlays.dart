import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'layouts.dart';
import 'palette.dart';
import 'theme.dart';
import 'variant.dart';
import 'widgets.dart';

/// Builds the buttons at the end of a window. Close it with `Navigator.pop(context, result)`.
typedef ActionsBuilder = List<Widget> Function(BuildContext context);

/// Opens a window over the page and waits for its result.
///
/// The keyboard stays inside while it is open, then goes back where it was. The result is null
/// when the user closes the window without an answer.
///
/// [name] is that of its route, for the observers of the [Navigator]. [headerActions] come before
/// the button that closes it.
Future<T?> showModal<T>(
  BuildContext context, {
  required String title,
  required WidgetBuilder builder,
  ActionsBuilder? actions,
  IconData? icon,
  double maxWidth = 520,
  bool dismissible = true,
  Variant variant = Variant.outlined,
  Tone tone = Tone.neutral,
  String? name,
  List<Widget> headerActions = const [],
}) => showDialog<T>(
  context: context,
  routeSettings: name == null ? null : RouteSettings(name: name),
  barrierDismissible: dismissible,
  builder: (context) => PopScope(
    canPop: dismissible,
    child: Dialog(
      backgroundColor: Colors.transparent,
      elevation: 0,
      insetPadding: const EdgeInsets.all(16),
      constraints: BoxConstraints(maxWidth: maxWidth),
      child: _Window(
        title: title,
        icon: icon,
        actions: actions,
        headerActions: headerActions,
        closable: dismissible,
        variant: variant,
        tone: tone,
        builder: builder,
      ),
    ),
  ),
);

class _Window extends StatelessWidget {
  const _Window({
    required this.title,
    required this.builder,
    required this.variant,
    required this.tone,
    this.icon,
    this.actions,
    required this.headerActions,
    required this.closable,
  });

  final String title;
  final WidgetBuilder builder;
  final Variant variant;
  final Tone tone;
  final IconData? icon;
  final ActionsBuilder? actions;
  final List<Widget> headerActions;
  final bool closable;

  @override
  Widget build(BuildContext context) => Panel(
    title: title,
    leading: icon == null ? null : Icon(icon),
    scrollable: true,
    variant: variant,
    tone: tone,
    actions: [
      ...headerActions,
      if (closable)
        ActionButton(
          label: MaterialLocalizations.of(context).closeButtonTooltip,
          icon: Icons.close,
          iconOnly: true,
          variant: Variant.plain,
          tone: Tone.neutral,
          onPressed: () => Navigator.pop(context),
        ),
    ],
    footer: actions == null
        ? null
        : Wrap(
            alignment: WrapAlignment.end,
            spacing: ThemeTokens.of(context).spacing,
            runSpacing: ThemeTokens.of(context).spacing,
            children: actions!(context),
          ),
    child: Builder(builder: builder),
  );
}

/// Shows a short message at the bottom of the closest [Scaffold], without stopping the user.
///
/// It leaves after [duration], unless it has an action: it then waits for the user. Messages
/// are shown one after the other. In a window, prefer a [Notice], which stays inside.
void showToast(
  BuildContext context,
  String message, {
  Tone tone = Tone.neutral,
  Variant variant = Variant.filled,
  IconData? icon,
  String? actionLabel,
  VoidCallback? onAction,
  Duration duration = const Duration(seconds: 5),
}) {
  assert((actionLabel == null) == (onAction == null));
  final messenger = ScaffoldMessenger.of(context);
  final spacing = ThemeTokens.of(context).spacing;
  // Text on the neutral fill has the colour of a button, so that both stay readable.
  final plain = Variant.plain.adapt(
    (look, tokens) =>
        look.copyWith(foreground: variant.resolve(tokens, tone).foreground),
  );
  messenger.showSnackBar(
    SnackBar(
      behavior: SnackBarBehavior.floating,
      width: math.min(480, MediaQuery.widthOf(context) - 32),
      backgroundColor: Colors.transparent,
      elevation: 0,
      padding: EdgeInsets.zero,
      duration: duration,
      persist: onAction != null,
      content: Surface(
        variant: variant,
        tone: tone,
        padding: EdgeInsets.symmetric(
          horizontal: spacing * 1.5,
          vertical: spacing / 2,
        ),
        child: Row(
          spacing: spacing,
          children: [
            if (icon != null) Icon(icon, size: 20),
            Expanded(child: Text(message)),
            if (actionLabel != null)
              ActionButton(
                label: actionLabel,
                variant: plain,
                onPressed: () {
                  messenger.hideCurrentSnackBar();
                  onAction!();
                },
              ),
            ActionButton(
              label: MaterialLocalizations.of(context).closeButtonTooltip,
              icon: Icons.close,
              iconOnly: true,
              variant: plain,
              onPressed: messenger.hideCurrentSnackBar,
            ),
          ],
        ),
      ),
    ),
  );
}
