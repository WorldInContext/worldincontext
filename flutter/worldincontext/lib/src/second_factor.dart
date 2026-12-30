import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_api_sdk/flutter_api_sdk.dart';
import 'package:flutter_workspace_kit/flutter_workspace_kit.dart';
import 'package:material_ui/material_ui.dart';
import 'package:qr/qr.dart';
import 'package:url_launcher/url_launcher.dart';

import 'entrance_page.dart';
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
  final _form = FormController(requiredMessage: 'Ce champ est obligatoire.');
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
    title: 'Double authentification',
    form: _form,
    children: [
      if (_error case final error?) ErrorNotice(error),
      const Text(
        "Saisissez le code affiché par votre application d'authentification. "
        "Si vous ne l'avez plus, utilisez un code de secours.",
      ),
      AccessField(
        'code',
        'Code',
        autofill: AutofillHints.oneTimeCode,
        autofocus: true,
        onSubmitted: _send,
      ),
      ActionButton(
        label: _sending ? 'Connexion…' : 'Se connecter',
        size: ControlSize.large,
        onPressed: _sending ? null : _send,
      ),
      ActionButton(
        label: 'Annuler',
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
      title: 'Double authentification',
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
  final _form = FormController(requiredMessage: 'Ce champ est obligatoire.');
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
        ApiErrorResponse(code: 'invalid_credentials') =>
          'Mot de passe incorrect.',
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
              const Text('Un instant…')
            else
              _button('Réessayer', () => _run(_read)),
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
    'Code',
    autofill: AutofillHints.oneTimeCode,
    autofocus: autofocus,
    onSubmitted: _send,
  );

  List<Widget> _offer() => [
    const Text(
      'Un code vous sera demandé à chaque connexion, en plus du mot de passe '
      "ou du lien. Il s'affiche dans une application comme Google "
      'Authenticator, Aegis ou 2FAS, sur votre téléphone.',
    ),
    _button('Activer', _start),
  ];

  List<Widget> _showSetup(SecondFactorSetup setup, SecondFactor state) => [
    const Text("1. Scannez ce code avec votre application d'authentification."),
    Center(child: QrPicture(setup.url)),
    const Text('Ou recopiez cette clé :'),
    _Copied(
      // In groups, to be read more easily.
      setup.secret.replaceAllMapped(
        RegExp('.{4}(?=.)'),
        (group) => '${group[0]} ',
      ),
      copied: setup.secret,
    ),
    _button(
      "Ouvrir l'application de cet appareil",
      () => _run(() async {
        try {
          if (await launchUrl(Uri.parse(setup.url))) return;
        } on PlatformException {
          // The same message.
        }
        if (mounted) {
          showToast(context, 'Aucune application trouvée sur cet appareil.');
        }
      }),
      Variant.outlined,
    ),
    const Text("2. Saisissez le code qu'elle affiche."),
    _code(),
    if (state.hasPassword)
      AccessField(
        'password',
        'Mot de passe actuel',
        autofill: AutofillHints.password,
        onSubmitted: _send,
      ),
    const Text('Vos autres appareils seront déconnectés.'),
    _button(_sending ? 'Un instant…' : 'Activer', _send),
  ];

  List<Widget> _showCodes(List<String> codes) => [
    const Notice(
      message:
          'Gardez ces codes de secours en lieu sûr : ils ne seront plus '
          'affichés. Chacun remplace une fois votre application, si vous la '
          'perdez.',
      icon: Icons.warning_amber,
      tone: Tone.warning,
    ),
    _Copied(codes.join('\n')),
    _button("J'ai gardé mes codes", () => setState(() => _codes = null)),
  ];

  List<Widget> _manage(SecondFactor state) => [
    Notice(
      message: switch (state.recoveryCodesLeft) {
        0 => 'Activée. Il ne vous reste aucun code de secours.',
        1 => 'Activée. Il vous reste un code de secours.',
        final left => 'Activée. Il vous reste $left codes de secours.',
      },
      icon: Icons.check,
      tone: state.recoveryCodesLeft < 3 ? Tone.warning : Tone.success,
    ),
    if (_action case final action?) ...[
      Text(switch (action) {
        _Action.renew =>
          'Les anciens codes de secours ne marcheront plus. Saisissez un code '
              'pour confirmer.',
        _Action.deactivate =>
          'Votre mot de passe ou un lien suffira pour vous connecter. '
              'Saisissez un code pour confirmer.',
      }),
      _code(autofocus: true),
      _button(switch (action) {
        _ when _sending => 'Un instant…',
        _Action.renew => 'Remplacer les codes',
        _Action.deactivate => 'Désactiver',
      }, _send),
      _button('Annuler', () => _ask(null), Variant.plain),
    ] else ...[
      _button(
        'Obtenir de nouveaux codes de secours',
        () => _ask(_Action.renew),
        Variant.outlined,
      ),
      _button(
        'Désactiver la double authentification',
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
        label: 'Copier',
        icon: Icons.copy,
        iconOnly: true,
        variant: Variant.plain,
        onPressed: () async {
          await Clipboard.setData(ClipboardData(text: copied ?? text));
          if (context.mounted) showToast(context, 'Copié.');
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
    label: "QR code pour votre application d'authentification",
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
