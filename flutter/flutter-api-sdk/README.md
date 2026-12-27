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

## Authentification

Elle n'est pas encore faite. Sa place est prévue : `headers` est appelée avant chaque requête et peut fournir un jeton.

```dart
ApiClient(url, headers: () async => {'Authorization': 'Bearer ${await token()}'});
```

Les réponses gardées en mémoire sont séparées par en-têtes : celle d'un utilisateur n'est jamais montrée à un autre.

## Limites de cette version

Lecture seule (`GET`). Pas encore de stockage de jeton, de renouvellement, de pagination ni de SSE. Les objets sont écrits à la main, sans génération depuis OpenAPI.

## Licence

Apache 2.0.
