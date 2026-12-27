"""Self-contained reports. Untrusted cell text never becomes markup."""

import csv
import io
import json
from importlib.resources import files


def as_json(report: dict, indent=None) -> str:
    # Preserve large integers even when a browser would round them to 53 bits.
    def for_browser(value):
        if isinstance(value, dict):
            return {k: for_browser(v) for k, v in value.items()}
        if isinstance(value, list):
            return [for_browser(v) for v in value]
        if isinstance(value, int) and abs(value) > 2**53 - 1:
            return str(value)
        return value

    return json.dumps(for_browser(report), ensure_ascii=False, indent=indent)


def as_html(report: dict) -> str:
    def resource(name: str) -> str:
        return files("stocklens").joinpath(name).read_text(encoding="utf-8")

    template = resource("report.html")
    template = template.replace("__CSS__", resource("report.css"))
    template = template.replace("__JS__", resource("report.js"))
    # Insert untrusted data last so placeholder-like cell values stay intact.
    data = as_json(report).replace("<", r"\u003c")
    return template.replace("__DATA__", data)


def as_csv(report: dict) -> str:
    """Export only unresolved SKUs. Defend spreadsheet text cells from formulas."""
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    columns = ("sku", "name", "status", "shop", "warehouse", "difference", "reason")
    writer.writerow(columns)

    def cell(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    for row in report["items"]:
        if row["status"] != "match":
            writer.writerow(cell(row[col]) for col in columns)
    return output.getvalue()
