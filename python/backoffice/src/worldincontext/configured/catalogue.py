"""The simple sources that come with the product, as descriptions and without code.

Each file of ``catalogue`` has a ``source``, described as ``FigureSource.load`` expects it, and
its ``indicators``. For each of them, the ``words`` replace those written ``{like_this}`` in the
source, and everything else is added to it. A source that needs more than that has its own
provider, in Python.
"""

import json
import re
from pathlib import Path

FOLDER = Path(__file__).parent / "catalogue"
_WORD = re.compile(r"\{(\w+)\}")


def get_descriptions(folder=FOLDER):
    """The description of each source, by code."""
    found = {}
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for indicator in data["indicators"]:
            words = indicator["words"]
            own = {name: part for name, part in indicator.items() if name != "words"}
            description = _merge(_fill(data["source"], words), own)
            if description["name"] in found:
                raise ValueError(f"{path.name}: {description['name']} is described twice.")
            found[description["name"]] = description
    return found


def _fill(part, words):
    if isinstance(part, dict):
        return {name: _fill(value, words) for name, value in part.items()}
    if isinstance(part, list):
        return [_fill(value, words) for value in part]
    if isinstance(part, str):
        return _WORD.sub(lambda word: words[word[1]], part)
    return part


def _merge(part, own):
    if not (isinstance(part, dict) and isinstance(own, dict)):
        return own
    return part | {name: _merge(part.get(name), value) for name, value in own.items()}
