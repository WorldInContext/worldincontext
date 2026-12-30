import 'package:material_ui/material_ui.dart';

import 'palette.dart';
import 'theme.dart';
import 'variant.dart';
import 'widgets.dart';

/// A titled area: a header with actions, a body and a footer.
class Panel extends StatelessWidget {
  const Panel({
    super.key,
    required this.child,
    this.title,
    this.leading,
    this.actions = const [],
    this.footer,
    this.scrollable = false,
    this.fill = false,
    this.variant = Variant.outlined,
    this.tone = Tone.neutral,
    this.padding,
  });

  final Widget child;
  final String? title;
  final Widget? leading;
  final List<Widget> actions;
  final Widget? footer;

  /// Scrolls the body between a fixed header and footer. The height must then be bounded.
  final bool scrollable;

  /// Takes all the height, with the footer at the end. Only with [scrollable].
  final bool fill;

  final Variant variant;
  final Tone tone;

  /// Around the body. By default, twice the spacing of the theme.
  final EdgeInsetsGeometry? padding;

  @override
  Widget build(BuildContext context) {
    final spacing = ThemeTokens.of(context).spacing;
    final body = Padding(
      padding: padding ?? EdgeInsets.all(spacing * 2),
      child: child,
    );
    final hasHeader = title != null || leading != null || actions.isNotEmpty;
    return Surface(
      variant: variant,
      tone: tone,
      padding: EdgeInsets.zero,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (hasHeader) ...[
            Padding(
              padding: EdgeInsets.symmetric(
                horizontal: spacing * 2,
                vertical: spacing,
              ),
              child: ConstrainedBox(
                constraints: const BoxConstraints(minHeight: 40),
                child: Row(
                  spacing: spacing,
                  children: [
                    ?leading,
                    Expanded(
                      child: Semantics(
                        header: true,
                        child: Text(
                          title ?? '',
                          style: const TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ),
                    ...actions,
                  ],
                ),
              ),
            ),
            const Divider(),
          ],
          if (scrollable)
            Flexible(
              fit: fill ? FlexFit.tight : FlexFit.loose,
              child: SingleChildScrollView(child: body),
            )
          else
            body,
          if (footer case final footer?) ...[
            const Divider(),
            Padding(padding: EdgeInsets.all(spacing * 1.5), child: footer),
          ],
        ],
      ),
    );
  }
}

/// A main area with a side panel, which goes below on a narrow screen.
class SplitLayout extends StatelessWidget {
  const SplitLayout({
    super.key,
    required this.main,
    required this.side,
    this.sideWidth = 380,
    this.breakpoint = 840,
    this.sideFraction = 0.45,
  });

  final Widget main, side;

  /// Width of [side], when it is beside.
  final double sideWidth;

  /// Width of the whole under which [side] goes below.
  final double breakpoint;

  /// Part of the height given to [side], when it is below.
  final double sideFraction;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final wide = constraints.maxWidth >= breakpoint;
      return Flex(
        direction: wide ? Axis.horizontal : Axis.vertical,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Expanded(child: main),
          SizedBox(
            width: wide ? sideWidth : null,
            height: wide ? null : constraints.maxHeight * sideFraction,
            child: side,
          ),
        ],
      );
    },
  );
}
