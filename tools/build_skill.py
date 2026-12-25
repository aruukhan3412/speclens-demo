"""Build skills/speclens.skill from skills/speclens-report and the checker in tools/speclens.
The checker is not stored twice, so run this after changing either folder: python tools/build_skill.py"""

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'skills/speclens.skill'


def files():
    """Name in the package -> content."""
    out = {}
    for folder, inside in ((ROOT / 'skills/speclens-report', 'speclens'), (ROOT / 'tools/speclens', 'speclens/ci')):
        for path in sorted(folder.rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts:
                out[f'{inside}/{path.relative_to(folder).as_posix()}'] = path.read_bytes()
    out['speclens/ci/LICENSE'] = (ROOT / 'LICENSE').read_bytes()
    return out


def main():
    with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED) as package:
        for name, content in files().items():
            package.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), content, zipfile.ZIP_DEFLATED)
    print(f'{OUT.relative_to(ROOT)}: {len(files())} files')


if __name__ == '__main__':
    main()
