"""Updates and compiles the translations of the packages. Needs gettext.

    python dev/messages.py            every package that has a "locale" folder
    python dev/messages.py --check    changes nothing, and fails if something is missing

Run it from python/, after changing a text. Fill in the new entries of the django.po files, then run
it again.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from shutil import copytree

import django
from django.conf import settings
from django.core.management import call_command

PYTHON = Path(__file__).resolve().parents[1]


def update(package):
    """Look for the texts of ``package``, and compile their translations."""
    os.chdir(package)
    languages = [folder.name for folder in Path("locale").iterdir() if folder.is_dir()]
    call_command(
        "makemessages", locale=languages, no_obsolete=True, add_location="file", no_wrap=True,
        verbosity=0,
    )  # fmt: skip
    for file in Path("locale").glob("*/LC_MESSAGES/django.po"):
        # This date would change each time.
        lines = file.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [line for line in lines if not line.startswith('"POT-Creation-Date')]
        file.write_text("".join(kept), encoding="utf-8")
        subprocess.run(
            ["msgfmt", "--check-format", "-o", file.with_suffix(".mo"), file],
            check=True,
        )


def find_problems(package):
    """What ``update`` would change, and what is not translated."""
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(copytree(package, Path(folder) / package.name))
        update(copy)
        for new in sorted(copy.glob("locale/*/LC_MESSAGES/django.po")):
            name = new.relative_to(copy)
            if new.read_bytes() != (package / name).read_bytes():
                yield f"{name} is out of date"
            elif _read(new.with_suffix(".mo")) != _read((package / name).with_suffix(".mo")):
                yield f"{name.with_suffix('.mo')} is out of date"
            for option in ("--untranslated", "--only-fuzzy"):
                if _run("msgattrib", option, new):
                    yield f"{name} has texts to translate ({option[2:]})"


def _read(compiled):
    """The content of a .mo file: its bytes depend on the version of gettext."""
    return _run("msgunfmt", compiled) if compiled.exists() else None


def _run(*command):
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def main():
    settings.configure()
    django.setup()
    packages = sorted(folder.parent for folder in PYTHON.glob("*/src/*/locale"))
    if "--check" not in sys.argv[1:]:
        for package in packages:
            update(package)
        return
    problems = [f"{one.name}: {text}" for one in packages for text in find_problems(one)]
    if problems:
        sys.exit("\n".join([*problems, "Run: make messages"]))


if __name__ == "__main__":
    main()
