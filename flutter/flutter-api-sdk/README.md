# flutter-api-sdk

Un petit client pour les API REST en JSON. Il ne connaît ni Flutter ni le produit : les routes et les objets sont décrits par l'application.

## Démarrage

```dart
final client = ApiClient(Uri.parse('https://example.org/api'));

final title = await client.get(
  ['books', id], // chaque segment est échappé
  query: {'language': 'fr'},
  decode: (json) => json['title']! as String,
);
```

- **ETag :** une réponse déjà reçue est réutilisée si l'API répond qu'elle n'a pas changé.
- **Annulation :** passez une `Cancellation`, puis appelez `cancel()`.
- **Envoi :** `post` lit la réponse, `send` n'en attend pas.
- **Délai :** 20 secondes par défaut pour la réponse entière.

## Erreurs

Tout échec est une `ApiException` :

| Erreur | Cause |
|---|---|
| `ApiErrorResponse` | L'API a refusé. `code` est stable et sert aux programmes |
| `ApiUnreachable` | Pas de réseau, serveur arrêté ou trop lent |
| `ApiInvalidAnswer` | Réponse inattendue : le client et l'API ne correspondent pas |
| `ApiCancelled` | La demande a été annulée |

Le format d'erreur attendu est `{"error": {"code": "…", "message": "…"}}`. Une autre réponse donne le code `http_<statut>`.

## Session

`ApiSession` parle aux routes de [`rust-django-auth`](../../rust/rust-django-auth/) :

```dart
final session = ApiSession(ApiClient(url), store: monTrousseau);
final client = ApiClient(url, session: session);

await session.restore();              // reprend la session gardée
await session.signIn('ada', '…');     // échoue avec `invalid_credentials` ou `too_many_attempts`
await session.signUp('ada', '…');     // crée un compte, si `(await session.options()).canSignUp`
await session.signOut();

final (page, pending) = await session.leaveFor('google', adresseDeRetour);
// Gardez `pending`, ouvrez `page`, puis au retour, si `state` est celui de `pending` :
await session.comeBack(pending, code);

await session.sendLink(LinkKind.signIn, 'ada@example.org'); // si `options().hasEmails`
// À l'ouverture de l'application, puis après un clic de l'utilisateur :
final link = EmailLink.parse(Uri.base);
if (link?.kind == LinkKind.signIn) await session.signInWithLink(link!);

// Si le compte demande un code, quelle que soit la façon de se connecter :
if (session.status == SessionStatus.codeNeeded) await session.sendCode('123456');
```

- Le jeton d'accès est ajouté à chaque requête et renouvelé avant sa fin, ou après un refus. La requête refusée est alors envoyée une seconde fois.
- Un jeton de renouvellement ne sert qu'une fois : toutes les requêtes partagent le même renouvellement. Deux applications ouvertes ne doivent donc jamais partager un jeton gardé.
- `session.changes` annonce `signedIn`, `signInNeeded` (l'API exige un compte) et `expired` (la session a été fermée).
- `appearance()` lit l'apparence gardée dans le compte, ou nul s'il n'a rien choisi, et `saveAppearance` la remplace.
- `TokenStore` garde le jeton de renouvellement. L'application choisit l'endroit ; `MemoryTokenStore` l'oublie à la fermeture.

Pour une autre authentification, `headers` est appelée avant chaque requête. Les réponses gardées en mémoire sont séparées par en-têtes : celle d'un utilisateur n'est jamais montrée à un autre.

## Limites de cette version

`GET` et `POST` seulement. Pas de pagination ni de SSE. Si la réponse d'un renouvellement se perd en route, l'utilisateur doit se reconnecter. Les objets sont écrits à la main, sans génération depuis OpenAPI.

## Licence

Apache 2.0.
