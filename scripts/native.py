"""Send an authored model.sysml to the same local SysON reader used by v4.

No inventory or simulated execution. An import receipt never certifies the
design, behavior, or requirements. Existing output files are not overwritten.
"""
import argparse
from pathlib import Path

from local4 import upload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory containing model.sysml")
    parser.add_argument("--view", action="append", default=[], help="exact declared view name, repeatable")
    parser.add_argument("--package", help="direct owner package of the selected views")
    parser.add_argument("--keep", help="create a persistent new project instead of a temporary check")
    args = parser.parse_args()
    root = args.directory.resolve(strict=True)
    if not root.is_dir() or not (root / "model.sysml").is_file():
        parser.error("expected a directory containing model.sysml")
    if not (root / "model.sysml").read_text(encoding="utf-8-sig").strip():
        parser.error("empty model.sysml")
    if any((root / name).exists() or (root / name).is_symlink() for name in
           ("syson.json", "persistent.json", "syson-export.zip", "elements.json.gz")):
        parser.error("use a fresh directory for each import")
    if args.keep is not None and not args.keep.strip():
        parser.error("blank project name")
    if args.package and not args.view:
        parser.error("--package requires --view")
    upload(root, view=args.view, keep=args.keep, package=args.package)
    print("SysON import receipt:", root / "syson.json")
    print("Inspect elements.json.gz against the expected semantics. No behavioral verdict.")


if __name__ == "__main__":
    main()
