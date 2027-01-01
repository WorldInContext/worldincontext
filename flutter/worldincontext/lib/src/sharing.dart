import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';

import 'languages.dart';
import 'views.dart';

/// Copies the link to what is shown. Nothing where the address of the application is not known.
class ShareButton extends StatefulWidget {
  const ShareButton({
    super.key,
    this.iconOnly = false,
    this.variant = Variant.plain,
  });

  final bool iconOnly;
  final Variant variant;

  @override
  State<ShareButton> createState() => _ShareButtonState();
}

class _ShareButtonState extends State<ShareButton> {
  Timer? _copied;

  Future<void> _copy(Uri link) async {
    try {
      await Clipboard.setData(ClipboardData(text: '$link'));
    } on Object {
      // A browser can refuse, for instance outside HTTPS.
      if (!mounted) return;
      await showModal<void>(
        context,
        title: texts.linkToCopy,
        builder: (_) => SelectableText('$link'),
      );
      return;
    }
    if (!mounted) return;
    _copied?.cancel();
    setState(() {
      _copied = Timer(
        const Duration(seconds: 3),
        () => setState(() => _copied = null),
      );
    });
  }

  @override
  void dispose() {
    _copied?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final delegate = Router.maybeOf<Object?>(context)?.routerDelegate;
    if (delegate is! ViewDelegate || delegate.site == null) {
      return const SizedBox.shrink();
    }
    final copied = _copied != null;
    return Semantics(
      liveRegion: copied,
      child: ActionButton(
        label: copied ? texts.linkCopied : texts.linkCopy,
        icon: copied ? Icons.check : Icons.link,
        iconOnly: widget.iconOnly,
        variant: widget.variant,
        tone: copied ? Tone.success : Tone.neutral,
        onPressed: () => _copy(delegate.link!),
      ),
    );
  }
}
