import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "dev")]

from devproject.manage import main  # noqa: E402

if __name__ == "__main__":
    main()
