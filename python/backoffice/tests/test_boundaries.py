"""Each domain of the back office stands on its own: what several need is in a neutral module.

A domain is a package inside a line, such as ``economy.finances``. The links, between countries of
any line, are one too. See "Les domaines" in the README.
"""

import ast
from pathlib import Path

import pytest

import worldincontext
from worldincontext.themes import LINES

ROOT = Path(worldincontext.__file__).parent
GROUPS = {line.code for line in LINES}
#: What every domain can use.
NEUTRAL = {
    "configured",
    "figures",
    "progress",
    "providers",
    "publication",
    "sources",
    "territories",
    "themes",
}
#: The map: every subject is attached to it.
MAP = "geography.borders"
#: The neutral modules that domains are built on. They must not know any of them, except the map.
FOUNDATIONS = {"configured", "figures", "publication", "sources", "territories", "themes"}
#: Who may use another domain, and why. Do not add a line to make this test pass without asking
#: first if the code that is shared belongs in a neutral module.
ALLOWED = {
    ("nature.floods", "nature.climate"): "The same grids and outlines.",
    ("culture.press", "links"): "The owners of the media are links.",
    ("economy.fortunes", "links"): "The fortunes and their companies are links.",
    ("politics.leaders", "politics.people"): "A leader is recorded as any other person.",
    # OrganizationAtlas holds every organization: public, private or not for profit.
    ("politics.parliament", "economy.companies"): "Both are organizations, recorded alike.",
    # To be undone.
    ("links", "culture.press"): "To leave the media out of its topics.",
    ("politics.people", "politics.leaders"): "To count the careers of the leaders.",
    ("geography.emblems", "politics.government"): "To find a territory by its code.",
}


def domain_of(module):
    """The domain of ``economy.finances.pipelines``, or the neutral module that it is."""
    line, *rest = module.split(".")
    return ".".join([line, *rest[:1]]) if line in GROUPS else line


def imports_of(source, package):
    """The modules of ``worldincontext`` that a file uses, wherever it imports them."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            parts = package.split(".")
            base = parts[: len(parts) - node.level + 1] if node.level else []
            path = ".".join([*base, *filter(None, [node.module])])
            # ``from worldincontext.economy import finances`` names a domain too.
            names = [f"{path}.{alias.name}" for alias in node.names]
        else:
            continue
        for name in names:
            if name.startswith("worldincontext."):
                yield name.removeprefix("worldincontext.")


def uses():
    """Pairs of a domain and another one that it uses, with the files that do."""
    found = {}
    for file in ROOT.rglob("*.py"):
        path = file.relative_to(ROOT)
        user = domain_of(".".join(path.with_suffix("").parts))
        package = ".".join(["worldincontext", *path.parent.parts])
        for name in imports_of(file.read_text(), package):
            if (used := domain_of(name)) != user:
                found.setdefault((user, used), set()).add(str(path))
    return found


def is_domain(name):
    return name == "links" or name.partition(".")[0] in GROUPS


def test_a_domain_does_not_use_another_one():
    crossed = {
        pair: files
        for pair, files in uses().items()
        if is_domain(pair[0]) and pair[1] not in NEUTRAL | {MAP}
    }
    unexpected = {pair: files for pair, files in crossed.items() if pair not in ALLOWED}
    assert not unexpected, "Move what they share to a neutral module, such as figures."
    assert not ALLOWED.keys() - crossed.keys(), "No longer needed: remove it from ALLOWED."


def test_what_the_domains_share_does_not_depend_on_them():
    wrong = {
        pair: files
        for pair, files in uses().items()
        if pair[0] in FOUNDATIONS and is_domain(pair[1]) and pair[1] != MAP
    }
    assert not wrong


@pytest.mark.parametrize(
    "source",
    [
        "from worldincontext.society.safety.pipelines import HOMICIDES",
        "from worldincontext.society import safety",
        "import worldincontext.society.safety.pipelines",
        "from ...society.safety import pipelines",
        "def later():\n    from worldincontext.society.safety import pipelines",
    ],
)
def test_every_way_to_import_is_seen(source):
    found = imports_of(source, "worldincontext.economy.employment")
    assert {domain_of(name) for name in found} == {"society.safety"}
