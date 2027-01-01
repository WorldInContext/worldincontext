# Journal des modifications

Ce projet suit le [versionnage sémantique](https://semver.org/lang/fr/).

## 0.1.0 (non publiée)

- `DataProvider.check()` refuse un fichier qui ne peut pas être le bon, avec `check_source_file()` de ProviderKit 1.1.11. `download()` vérifie aussi le type annoncé par l'adresse.
- `find_fallback()` de ProviderKit 1.1.9 : un fournisseur peut remplacer sa source quand `fetch()` ne l'atteint pas.
- `RemoteFile(block=None)` demande exactement ce qui est lu, par exemple pour un fichier Parquet.
- Première version : fournisseurs fondés sur ProviderKit, téléchargement vérifié, lecture GeoJSON et comparaison avec la version précédente.
- `download(accept=…)` demande un type de contenu, pour les services qui l'exigent.
- `download(user_agent=…)` donne un nom au client, pour les sites qui refusent celui par défaut.
- Un téléchargement coupé reprend là où il s'est arrêté, si le serveur le permet et si le fichier n'a pas changé.
- Un serveur qui refuse trop de demandes et dit de revenir « dans 0 seconde » est rappelé après une pause.
