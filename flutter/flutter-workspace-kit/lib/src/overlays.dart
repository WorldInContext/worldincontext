import 'dart:math' as math;

import 'package:flutter/services.dart';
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
}) => showDialog<T>(
  context: context,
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
        closable: dismissible,
        variant: variant,
        tone: tone,
        builder: builder,
      ),
    ),
  ),
);

/// Asks a question before an action. Only an explicit yes gives true.
///
/// With [Tone.danger], the keyboard starts on the cancel button.
Future<bool> confirm(
  BuildContext context, {
  required String title,
  required String message,
  required String confirmLabel,
  String? cancelLabel,
  IconData? icon,
  Tone tone = Tone.primary,
}) async {
  final answer = await showModal<bool>(
    context,
    title: title,
    icon: icon,
    maxWidth: 420,
    builder: (_) => Text(message),
    actions: (context) => [
      ActionButton(
        label:
            cancelLabel ?? MaterialLocalizations.of(context).cancelButtonLabel,
        variant: Variant.outlined,
        tone: Tone.neutral,
        autofocus: tone == Tone.danger,
        onPressed: () => Navigator.pop(context, false),
      ),
      ActionButton(
        label: confirmLabel,
        tone: tone,
        autofocus: tone != Tone.danger,
        onPressed: () => Navigator.pop(context, true),
      ),
    ],
  );
  return answer ?? false;
}

/// The side of the screen that a drawer comes from.
enum DrawerEdge { start, end, bottom }

/// Opens a panel that slides from a side of the screen and waits for its result.
///
/// [extent] is the width of a side drawer and the largest width of a bottom one.
Future<T?> showDrawerPanel<T>(
  BuildContext context, {
  required String title,
  required WidgetBuilder builder,
  ActionsBuilder? actions,
  IconData? icon,
  DrawerEdge edge = DrawerEdge.end,
  double? extent,
  Variant variant = Variant.outlined,
  Tone tone = Tone.neutral,
}) {
  final navigator = Navigator.of(context, rootNavigator: true);
  final themes = InheritedTheme.capture(from: context, to: navigator.context);
  final bottom = edge == DrawerEdge.bottom;
  final direction = Directionality.of(context);
  final alignment = switch (edge) {
    DrawerEdge.start => AlignmentDirectional.centerStart,
    DrawerEdge.end => AlignmentDirectional.centerEnd,
    DrawerEdge.bottom => AlignmentDirectional.bottomCenter,
  }.resolve(direction);
  return showGeneralDialog<T>(
    context: context,
    barrierDismissible: true,
    barrierLabel: MaterialLocalizations.of(context).modalBarrierDismissLabel,
    transitionDuration: const Duration(milliseconds: 220),
    transitionBuilder: (context, animation, _, child) =>
        MediaQuery.disableAnimationsOf(context)
        ? child
        : SlideTransition(
            position: Tween(
              begin: Offset(alignment.x, bottom ? 1 : 0),
              end: Offset.zero,
            ).chain(CurveTween(curve: Curves.easeOutCubic)).animate(animation),
            child: child,
          ),
    pageBuilder: (context, _, _) {
      final media = MediaQuery.of(context);
      final width = math.min(
        extent ?? (bottom ? 640.0 : 380.0),
        media.size.width - (bottom ? 0 : 40),
      );
      return themes.wrap(
        Padding(
          padding: media.viewInsets,
          child: SafeArea(
            child: Align(
              alignment: alignment,
              child: ConstrainedBox(
                constraints: BoxConstraints(
                  maxWidth: width,
                  minHeight: bottom ? 0 : double.infinity,
                  maxHeight: bottom
                      ? media.size.height * 0.85
                      : double.infinity,
                ),
                child: Semantics(
                  scopesRoute: true,
                  namesRoute: true,
                  explicitChildNodes: true,
                  label: title,
                  child: _Window(
                    title: title,
                    icon: icon,
                    actions: actions,
                    fill: !bottom,
                    variant: variant,
                    tone: tone,
                    builder: builder,
                  ),
                ),
              ),
            ),
          ),
        ),
      );
    },
  );
}

class _Window extends StatelessWidget {
  const _Window({
    required this.title,
    required this.builder,
    required this.variant,
    required this.tone,
    this.icon,
    this.actions,
    this.closable = true,
    this.fill = false,
  });

  final String title;
  final WidgetBuilder builder;
  final Variant variant;
  final Tone tone;
  final IconData? icon;
  final ActionsBuilder? actions;
  final bool closable, fill;

  @override
  Widget build(BuildContext context) => Panel(
    title: title,
    leading: icon == null ? null : Icon(icon),
    scrollable: true,
    fill: fill,
    variant: variant,
    tone: tone,
    actions: [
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

/// Moves the keyboard to a widget that is about to appear.
void focusNextFrame(FocusNode node) =>
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (node.context?.mounted ?? false) node.requestFocus();
    });

/// The same for the first line of a menu, unless the user touches the screen: they do not need
/// it, and Flutter closes a submenu when a line of its parent loses the keyboard.
void focusMenuLine(FocusNode node) {
  if (FocusManager.instance.highlightMode == FocusHighlightMode.traditional) {
    focusNextFrame(node);
  }
}

/// A line of a menu.
class MenuEntry {
  const MenuEntry(
    this.label, {
    this.onPressed,
    this.icon,
    this.tone = Tone.neutral,
    this.children = const [],
  });

  /// A line between two groups.
  const MenuEntry.divider()
    : label = '',
      onPressed = null,
      icon = null,
      tone = Tone.neutral,
      children = const [];

  final String label;

  /// Null disables the entry, unless it has [children].
  final VoidCallback? onPressed;

  final IconData? icon;
  final Tone tone;

  /// Entries of a submenu.
  final List<MenuEntry> children;

  /// The lines of a menu. The keyboard starts on the first one that acts.
  static List<Widget> _lines(
    BuildContext context,
    List<MenuEntry> entries,
    FocusNode start,
  ) {
    final first = entries
        .where((entry) => entry.onPressed != null || entry.children.isNotEmpty)
        .firstOrNull;
    return [
      for (final entry in entries)
        entry._build(ThemeTokens.of(context), entry == first ? start : null),
    ];
  }

  Widget _build(ThemeTokens tokens, [FocusNode? focusNode]) {
    if (label.isEmpty) return const Divider();
    final colors = tokens.palette;
    final color = colors.readable(colors.tone(tone));
    final leading = icon == null ? null : Icon(icon, size: 18);
    ButtonStyle style(bool enabled) => MenuItemButton.styleFrom(
      foregroundColor: color,
      iconColor: color,
      disabledForegroundColor: colors.mutedText,
      disabledIconColor: colors.mutedText,
      minimumSize: const Size(160, 48),
    );
    return children.isEmpty
        ? MenuItemButton(
            focusNode: focusNode,
            onPressed: onPressed,
            leadingIcon: leading,
            style: style(onPressed != null),
            child: Text(label),
          )
        : SubmenuButton(
            focusNode: focusNode,
            leadingIcon: leading,
            style: style(true),
            menuChildren: [for (final entry in children) entry._build(tokens)],
            child: Text(label),
          );
  }
}

/// A button that opens a menu.
class MenuButton extends StatefulWidget {
  const MenuButton({
    super.key,
    required this.label,
    required this.entries,
    this.icon = Icons.expand_more,
    this.iconOnly = false,
    this.variant = Variant.outlined,
    this.tone = Tone.neutral,
    this.size = ControlSize.normal,
  });

  final String label;
  final List<MenuEntry> entries;
  final IconData icon;

  /// See [ActionButton.iconOnly].
  final bool iconOnly;

  final Variant variant;
  final Tone tone;
  final ControlSize size;

  @override
  State<MenuButton> createState() => _MenuButtonState();
}

class _MenuButtonState extends State<MenuButton> {
  final _focus = FocusNode();
  final _start = FocusNode();

  @override
  void dispose() {
    _focus.dispose();
    _start.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => MenuAnchor(
    childFocusNode: _focus,
    alignmentOffset: const Offset(0, 4),
    onOpen: () => focusMenuLine(_start),
    menuChildren: MenuEntry._lines(context, widget.entries, _start),
    builder: (context, menu, _) => ActionButton(
      label: widget.label,
      icon: widget.icon,
      iconOnly: widget.iconOnly,
      variant: widget.variant,
      tone: widget.tone,
      size: widget.size,
      focusNode: _focus,
      onPressed: widget.entries.isEmpty
          ? null
          : () => menu.isOpen ? menu.close() : menu.open(),
    ),
  );
}

/// Opens a menu over [child] with a right click, a long press, or the menu key when something
/// inside has the focus.
///
/// It is easy to miss, so offer the same actions elsewhere too.
class ContextMenu extends StatefulWidget {
  const ContextMenu({super.key, required this.entries, required this.child});

  final List<MenuEntry> entries;
  final Widget child;

  @override
  State<ContextMenu> createState() => _ContextMenuState();
}

class _ContextMenuState extends State<ContextMenu> {
  final _menu = MenuController();
  final _start = FocusNode();

  @override
  void dispose() {
    _start.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => MenuAnchor(
    controller: _menu,
    consumeOutsideTap: true,
    onOpen: () => focusMenuLine(_start),
    menuChildren: MenuEntry._lines(context, widget.entries, _start),
    child: CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.contextMenu): _menu.open,
        const SingleActivator(LogicalKeyboardKey.f10, shift: true): _menu.open,
      },
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onSecondaryTapUp: (details) =>
            _menu.open(position: details.localPosition),
        onLongPressStart: (details) =>
            _menu.open(position: details.localPosition),
        child: widget.child,
      ),
    ),
  );
}

/// A small panel attached to the widget that opens it. A click elsewhere or Escape closes it.
class Popover extends StatefulWidget {
  const Popover({
    super.key,
    required this.builder,
    required this.content,
    this.width = 280,
    this.variant = Variant.outlined,
    this.tone = Tone.neutral,
  });

  /// Builds the widget that opens the panel. Give it [FocusNode] so that the keyboard comes back.
  final Widget Function(
    BuildContext context,
    VoidCallback toggle,
    FocusNode focusNode,
  )
  builder;

  final WidgetBuilder content;
  final double width;
  final Variant variant;
  final Tone tone;

  @override
  State<Popover> createState() => _PopoverState();
}

class _PopoverState extends State<Popover> {
  final _controller = MenuController();
  final _focus = FocusNode();
  final _scope = FocusScopeNode();

  @override
  void dispose() {
    _focus.dispose();
    _scope.dispose();
    super.dispose();
  }

  void _toggle() =>
      _controller.isOpen ? _controller.close() : _controller.open();

  @override
  Widget build(BuildContext context) => RawMenuAnchor(
    controller: _controller,
    childFocusNode: _focus,
    onOpen: () => focusNextFrame(_scope),
    onClose: () {
      // A click on another field keeps the focus there.
      if (_scope.hasFocus) _focus.requestFocus();
    },
    builder: (context, _, _) => widget.builder(context, _toggle, _focus),
    overlayBuilder: (context, info) => CustomSingleChildLayout(
      delegate: _Beside(info.anchorRect, widget.width),
      child: TapRegion(
        groupId: info.tapRegionGroupId,
        onTapOutside: (_) => _controller.close(),
        child: CallbackShortcuts(
          bindings: {
            const SingleActivator(LogicalKeyboardKey.escape): _controller.close,
          },
          child: FocusScope(
            node: _scope,
            child: Surface(
              variant: widget.variant,
              tone: widget.tone,
              child: SingleChildScrollView(child: widget.content(context)),
            ),
          ),
        ),
      ),
    ),
  );
}

/// Below the anchor, or above when there is more room, and always inside the screen.
class _Beside extends SingleChildLayoutDelegate {
  const _Beside(this.anchor, this.width);

  static const _gap = 4.0, _margin = 8.0;

  final Rect anchor;
  final double width;

  double _below(Size size) => size.height - anchor.bottom - _gap - _margin;

  double get _above => anchor.top - _gap - _margin;

  @override
  BoxConstraints getConstraintsForChild(BoxConstraints constraints) =>
      BoxConstraints(
        maxWidth: math.min(width, constraints.maxWidth - 2 * _margin),
        maxHeight: math.max(0, math.max(_below(constraints.biggest), _above)),
      );

  @override
  Offset getPositionForChild(Size size, Size childSize) {
    final fits = childSize.height <= _below(size);
    return Offset(
      anchor.left.clamp(
        _margin,
        math.max(_margin, size.width - childSize.width - _margin),
      ),
      fits ? anchor.bottom + _gap : anchor.top - _gap - childSize.height,
    );
  }

  @override
  bool shouldRelayout(_Beside old) =>
      old.anchor != anchor || old.width != width;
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
