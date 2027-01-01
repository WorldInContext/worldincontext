"""The translations of the names that the database gives: indicators, themes, sources, kinds…

French is the language of these names, in the code and in the database. A name without a translation
is shown in French.
"""

import json
from pathlib import Path

#: One file for each language: the French text, then its translation.
FOLDER = Path(__file__).parent / "translations"


def get_translations():
    """Those that come with the product, by language."""
    return {
        file.stem: json.loads(file.read_text(encoding="utf-8"))
        for file in sorted(FOLDER.glob("*.json"))
    }
