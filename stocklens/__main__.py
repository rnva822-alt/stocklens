"""Command-line entry point."""

import argparse
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from .engine import InputError, check_shortage, reconcile
from .outputs import as_csv, as_html, as_json


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Compare shop and warehouse inventory snapshots.")
    parser.add_argument("shop", type=Path)
    parser.add_argument("warehouse", type=Path)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("-o", "--html", type=Path, default=Path("report.html"))
    parser.add_argument("--json", type=Path, help="Full report with source lines")
    parser.add_argument("--csv", type=Path, help="Only SKUs needing attention")
    policy = parser.add_mutually_exclusive_group()
    policy.add_argument("--fail-on-issues", action="store_true", help="Exit 1 on any discrepancy")
    policy.add_argument("--max-shortage", type=int, metavar="PIECES",
                        help="Exit 1 on a larger total shortage, unresolved counts or empty inputs")
    args = parser.parse_args(argv)
    if args.max_shortage is not None and args.max_shortage < 0:
        parser.error("--max-shortage must be non-negative")
    try:
        paths = [p for p in (args.shop, args.warehouse, args.catalog, args.html,
                             args.csv, args.json) if p is not None]
        existing = [p.stat() for p in paths if p.exists()]
        if (len({p.resolve() for p in paths}) != len(paths)
                or len({(f.st_dev, f.st_ino) for f in existing}) != len(existing)):
            raise InputError("use distinct paths for all inputs and outputs")
        report = reconcile(args.shop, args.warehouse, args.catalog)
        if args.max_shortage is not None:
            report["shortage_check"] = check_shortage(report, args.max_shortage)
        results = {args.html: as_html(report)}
        if args.csv:
            results[args.csv] = as_csv(report)
        if args.json:
            results[args.json] = as_json(report, indent=2) + "\n"
        for path, content in results.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            # Replacing the directory entry also protects hard-linked input files.
            with NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                    dir=path.parent, delete=False) as out:
                temp = Path(out.name)
                try:
                    out.write(content)
                    out.close()
                    temp.replace(path)
                finally:
                    temp.unlink(missing_ok=True)
    except (InputError, OSError, UnicodeError) as exc:
        print(f"stocklens: {exc}", file=sys.stderr)
        return 2

    count = len(report["items"])
    issues = count - report["summary"]["match"]
    print(f"{count} SKUs · {issues} need attention · {args.html}")
    if args.max_shortage is not None:
        check = report["shortage_check"]
        verdict = "PASS" if check["passed"] else "FAIL"
        detail = "no inventory rows" if check["no_counts"] else (
            f"{check['shortage_pieces']} pieces short across {check['shortage_skus']} SKUs"
            f" · limit {check['max_pieces']} · {check['unresolved_skus']} unresolved SKUs"
        )
        print(f"Shortage check {verdict} · {detail}")
        return 0 if check["passed"] else 1
    return 1 if args.fail_on_issues and issues else 0


if __name__ == "__main__":
    sys.exit(main())
