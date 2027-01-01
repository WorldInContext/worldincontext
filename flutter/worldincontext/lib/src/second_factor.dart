import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:qr/qr.dart';
import 'package:url_launcher/url_launcher.dart';

import 'entrance_page.dart';
import 'languages.dart';
import 'login_screen.dart';

/// Asks for the code of the second factor, after the password.
class CodeScreen extends StatefulWidget {
  const CodeScreen({super.key, required this.themes, required this.session});

  final ThemeController themes;
  final ApiSession session;

  @override
  State<CodeScreen> createState() => _CodeScreenState();
}

class _CodeScreenState extends State<CodeScreen> {
  final _form = FormController(requiredMessage: texts.requiredField);
  bool _sending = false;
  String? _error;

  @override
  void dispose() {
    _form.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (_sending || !_form.validate()) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      await widget.session.sendCode(_form.value<String>('code')!);
    } on ApiException catch (error) {
      if (!mounted) return;
      _form.change('code', null);
      setState(() {
        _sending = false;
        _error = loginError(error);
      });
    }
  }

  @override
  Widget build(BuildContext context) => EntrancePage(
    themes: widget.themes,
    title: texts.secondFactor,
    form: _form,
    children: [
      if (_error case final error?) ErrorNotice(error),
      Text(texts.secondFactorAsk),
      AccessField(
        'code',
        texts.code,
        autofill: AutofillHints.oneTimeCode,
        autofocus: true,
        onSubmitted: _send,
      ),
      ActionButton(
        label: _sending ? texts.signingIn : texts.signIn,
        size: ControlSize.large,
        onPressed: _sending ? null : _send,
      ),
      ActionButton(
        label: texts.cancel,
        variant: Variant.plain,
        onPressed: _sending ? null : widget.session.cancelSignIn,
      ),
    ],
  );
}

/// Activates or removes the second factor of the account of [session].
Future<void> showSecondFactorForm(BuildContext context, ApiSession session) =>
    showModal<void>(
      context,
      title: texts.secondFactor,
      maxWidth: 420,
      builder: (_) => SecondFactorForm(session: session),
    );

class SecondFactorForm extends StatefulWidget {
  const SecondFactorForm({super.key, required this.session});

  final ApiSession session;

  @override
  State<SecondFactorForm> createState() => _SecondFactorFormState();
}

/// What the code that is being asked for will do.
enum _Action { renew, deactivate }

class _SecondFactorFormState extends State<SecondFactorForm> {
  final _form = FormController(requiredMessage: texts.requiredField);
  bool _sending = false;
  String? _error;

  SecondFactor? _state;
  SecondFactorSetup? _setup;
  _Action? _action;

  /// Only shown once.
  List<String>? _codes;

  @override
  void initState() {
    super.initState();
    unawaited(_run(_read));
  }

  @override
  void dispose() {
    _form.dispose();
    super.dispose();
  }

  Future<void> _read() async => _state = await widget.session.secondFactor();

  Future<void> _run(Future<void> Function() work) async {
    if (_sending) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      await work();
    } on ApiException catch (error) {
      _error = switch (error) {
        ApiErrorResponse(code: 'invalid_credentials') => texts.errorPassword,
        _ => loginError(error),
      };
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  void _start() => _run(() async {
    _setup = await widget.session.setUpSecondFactor();
  });

  void _send() {
    if (_sending || !_form.validate()) return;
    unawaited(
      _run(() async {
        final session = widget.session;
        final code = _form.value<String>('code')!;
        if (_setup case final setup?) {
          _codes = await session.activateSecondFactor(
            setup,
            code,
            password: _form.value<String>('password'),
          );
          _setup = null;
        } else if (_action == _Action.renew) {
          _codes = await session.renewRecoveryCodes(code);
        } else {
          await session.deactivateSecondFactor(code);
        }
        _action = null;
        if (!mounted) return;
        _form.change('code', null);
        _form.change('password', null);
        await _read();
      }),
    );
  }

  void _ask(_Action? action) => setState(() {
    _action = action;
    _error = null;
  });

  @override
  Widget build(BuildContext context) => FormArea(
    controller: _form,
    child: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 16,
      children: [
        if (_error case final error?) ErrorNotice(error),
        ...switch ((_codes, _setup, _state)) {
          (final codes?, _, _) => _showCodes(codes),
          (_, final setup?, final state?) => _showSetup(setup, state),
          (_, _, SecondFactor(isEnabled: false)) => _offer(),
          (_, _, final state?) => _manage(state),
          _ => [
            if (_sending)
              Text(texts.oneMoment)
            else
              _button(texts.tryAgain, () => _run(_read)),
          ],
        },
      ],
    ),
  );

  Widget _button(
    String label,
    VoidCallback? onPressed, [
    Variant variant = Variant.filled,
  ]) => ActionButton(
    label: label,
    size: ControlSize.large,
    variant: variant,
    onPressed: _sending ? null : onPressed,
  );

  Widget _code({bool autofocus = false}) => AccessField(
    'code',
    texts.code,
    autofill: AutofillHints.oneTimeCode,
    autofocus: autofocus,
    onSubmitted: _send,
  );

  List<Widget> _offer() => [
    Text(texts.secondFactorUse),
    _button(texts.activate, _start),
  ];

  List<Widget> _showSetup(SecondFactorSetup setup, SecondFactor state) => [
    Text(texts.secondFactorScan),
    Center(child: QrPicture(setup.url)),
    Text(texts.secondFactorCopyKey),
    _Copied(
      // In groups, to be read more easily.
      setup.secret.replaceAllMapped(
        RegExp('.{4}(?=.)'),
        (group) => '${group[0]} ',
      ),
      copied: setup.secret,
    ),
    _button(
      texts.secondFactorOpenApp,
      () => _run(() async {
        try {
          if (await launchUrl(Uri.parse(setup.url))) return;
        } on PlatformException {
          // The same message.
        }
        if (mounted) {
          showToast(context, texts.secondFactorNoApp);
        }
      }),
      Variant.outlined,
    ),
    Text(texts.secondFactorEnter),
    _code(),
    if (state.hasPassword)
      AccessField(
        'password',
        texts.currentPassword,
        autofill: AutofillHints.password,
        onSubmitted: _send,
      ),
    Text(texts.otherDevicesSignedOut),
    _button(_sending ? texts.oneMoment : texts.activate, _send),
  ];

  List<Widget> _showCodes(List<String> codes) => [
    Notice(
      message: texts.recoveryCodesKeep,
      icon: Icons.warning_amber,
      tone: Tone.warning,
    ),
    _Copied(codes.join('\n')),
    _button(texts.recoveryCodesKept, () => setState(() => _codes = null)),
  ];

  List<Widget> _manage(SecondFactor state) => [
    Notice(
      message: texts.recoveryCodesLeft(state.recoveryCodesLeft),
      icon: Icons.check,
      tone: state.recoveryCodesLeft < 3 ? Tone.warning : Tone.success,
    ),
    if (_action case final action?) ...[
      Text(switch (action) {
        _Action.renew => texts.recoveryCodesRenewAsk,
        _Action.deactivate => texts.secondFactorDeactivateAsk,
      }),
      _code(autofocus: true),
      _button(switch (action) {
        _ when _sending => texts.oneMoment,
        _Action.renew => texts.recoveryCodesReplace,
        _Action.deactivate => texts.deactivate,
      }, _send),
      _button(texts.cancel, () => _ask(null), Variant.plain),
    ] else ...[
      _button(
        texts.recoveryCodesRenew,
        () => _ask(_Action.renew),
        Variant.outlined,
      ),
      _button(
        texts.secondFactorDeactivate,
        () => _ask(_Action.deactivate),
        Variant.plain,
      ),
    ],
  ];
}

/// A text to keep, with a button to copy it.
class _Copied extends StatelessWidget {
  const _Copied(this.text, {this.copied});

  final String text;

  /// If it is not exactly [text].
  final String? copied;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      Expanded(
        child: SelectableText(
          text,
          style: const TextStyle(fontSize: 16, letterSpacing: 1, height: 1.6),
        ),
      ),
      ActionButton(
        label: texts.copy,
        icon: Icons.copy,
        iconOnly: true,
        variant: Variant.plain,
        onPressed: () async {
          await Clipboard.setData(ClipboardData(text: copied ?? text));
          if (context.mounted) showToast(context, texts.copied);
        },
      ),
    ],
  );
}

/// [data] as a QR code, always dark on white, as some cameras need.
class QrPicture extends StatelessWidget {
  const QrPicture(this.data, {super.key});

  final String data;

  @override
  Widget build(BuildContext context) => Semantics(
    label: texts.secondFactorQrCode,
    image: true,
    child: CustomPaint(
      size: const Size.square(200),
      painter: _QrPainter(
        QrImage(
          QrCode(
            payload: QrPayload.fromString(data),
            errorCorrectLevel: QrErrorCorrectLevel.medium,
          ),
        ),
      ),
    ),
  );
}

class _QrPainter extends CustomPainter {
  _QrPainter(this.image);

  final QrImage image;

  /// The empty border that the format asks for, in squares.
  static const _margin = 4;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRect(Offset.zero & size, Paint()..color = Colors.white);
    final side = size.width / (image.moduleCount + 2 * _margin);
    final dark = Path();
    for (var row = 0; row < image.moduleCount; row++) {
      for (var column = 0; column < image.moduleCount; column++) {
        if (!image.isDark(row, column)) continue;
        dark.addRect(
          Rect.fromLTWH(
            (column + _margin) * side,
            (row + _margin) * side,
            side,
            side,
          ),
        );
      }
    }
    canvas.drawPath(
      dark,
      Paint()
        ..color = Colors.black
        ..isAntiAlias = false,
    );
  }

  @override
  bool shouldRepaint(_QrPainter old) => old.image != image;
}
