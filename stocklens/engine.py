"""Exact inventory arithmetic and the evidence behind each decision."""

import csv
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Tuple


class InputError(ValueError):
    """An export cannot be reconciled without losing information."""


@dataclass(frozen=True)
class Product:
    name: str
    case_size: int


@dataclass(frozen=True)
class Count:
    line: int
    bin: str
    quantity: str
    unit: str
    pieces: Optional[int]
    problem: str


@dataclass(frozen=True)
class Finding:
    sku: str
    name: str
    case_size: Optional[int]
    status: str
    reason: str
    shop: Optional[int]
    warehouse: Optional[int]
    difference: Optional[int]
    shop_rows: List[Count]
    warehouse_rows: List[Count]


def _records(path: Path, columns: Iterable[str]) -> Iterator[Tuple[int, Dict[str, str]]]:
    """Yield physical start lines, including for records with quoted newlines."""
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle, strict=True)
        try:
            keys = [key.strip().lower() for key in next(reader, [])]
            missing = sorted(set(columns) - set(keys))
            if missing:
                raise InputError(f"{path}: missing columns {', '.join(missing)}")
            if len(keys) != len(set(keys)) or "" in keys:
                raise InputError(f"{path}: column names must be unique and non-empty")
            while True:
                line = reader.line_num + 1
                record = next(reader, None)
                if record is None:
                    return
                if not record:
                    continue
                if len(record) != len(keys):
                    raise InputError(f"{path}:{line}: expected {len(keys)} fields, got {len(record)}")
                row = dict(zip(keys, (v.strip() for v in record)))
                if not row["sku"]:
                    raise InputError(f"{path}:{line}: empty SKU")
                yield line, row
        except csv.Error as exc:
            raise InputError(f"{path}:{reader.line_num}: {exc}") from exc


def _catalog(path: Path) -> Dict[str, Product]:
    result = {}
    for line, row in _records(path, ("sku", "name", "case_size")):
        sku, size = row["sku"], row["case_size"]
        if sku in result:
            raise InputError(f"{path}:{line}: duplicate catalog SKU {sku}")
        if not re.fullmatch(r"[0-9]{1,6}", size) or int(size) == 0 or not row["name"]:
            raise InputError(f"{path}:{line}: expected a product name and case size from 1 to 999999")
        result[sku] = Product(row["name"], int(size))
    return result


def _snapshot(path: Path, products: Dict[str, Product]) -> Dict[str, List[Count]]:
    counts = defaultdict(list)
    seen = {}
    for line, row in _records(path, ("sku", "bin", "quantity", "unit")):
        sku, location = row["sku"], row["bin"]
        qty, unit = row["quantity"], row["unit"].lower()
        key = (sku, location)
        problems = []
        if not location:
            problems.append("Missing bin")
        elif key in seen:
            problems.append(f"Duplicate bin (first seen on line {seen[key]})")
        seen.setdefault(key, line)
        if sku not in products:
            problems.append("SKU absent from catalog")
        if not re.fullmatch(r"[0-9]{1,9}", qty):
            problems.append("Expected a whole count from 0 to 999999999")
        if unit not in {"case", "each"}:
            problems.append("Expected each or case")
        pieces = None
        if not problems:
            multiplier = products[sku].case_size if unit == "case" else 1
            pieces = int(qty) * multiplier
        counts[sku].append(Count(line, location, qty, unit, pieces, ". ".join(problems)))
    return counts


def _total(rows: List[Count]) -> Optional[int]:
    if not rows or any(row.problem for row in rows):
        return None
    return sum(row.pieces for row in rows if row.pieces is not None)


def _compare(sku: str, product: Optional[Product], shop: List[Count],
             warehouse: List[Count]) -> Finding:
    a, b = _total(shop), _total(warehouse)
    diff = None
    errors = [r.problem for r in shop + warehouse if r.problem]
    if errors:
        status, reason = "review", errors[0]
    elif a is None or b is None:
        status = "missing"
        reason = "Missing from shop" if a is None else "Missing from warehouse"
    else:
        diff = b - a
        if diff:
            status = "delta"
            reason = "Shop overstates stock" if diff < 0 else "Shop understates stock"
        else:
            status, reason = "match", "Counts agree"
    return Finding(sku, product.name if product else "Unknown product",
                   product.case_size if product else None, status, reason,
                   a, b, diff, shop, warehouse)


def reconcile(shop: Path, warehouse: Path, catalog: Path) -> dict:
    """Compare the union of observed SKUs. A missing row never means zero."""
    products = _catalog(catalog)
    a, b = _snapshot(shop, products), _snapshot(warehouse, products)
    findings = [_compare(k, products.get(k), a.get(k, []), b.get(k, []))
                for k in a.keys() | b.keys()]
    order = {"delta": 0, "review": 1, "missing": 2, "match": 3}
    findings.sort(key=lambda r: (order[r.status], -abs(r.difference or 0), r.sku))
    counts = Counter(r.status for r in findings)
    return {
        "schema": 1,
        "files": {"shop": shop.name, "warehouse": warehouse.name, "catalog": catalog.name},
        "summary": {status: counts[status] for status in order},
        "items": [asdict(r) for r in findings],
    }


def check_shortage(report: dict, limit: int) -> dict:
    """Count only proven shortages. Unresolved counts prevent a passing check."""
    if limit < 0:
        raise ValueError("shortage limit must be non-negative")
    shortage = affected = unresolved = 0
    for item in report["items"]:
        gap = item["difference"]
        if gap is None:
            unresolved += 1
        elif gap < 0:
            # Extra pieces of another SKU cannot fulfill this SKU's orders.
            shortage -= gap
            affected += 1
    empty = not report["items"]
    return {
        "max_pieces": limit,
        "shortage_pieces": shortage,
        "shortage_skus": affected,
        "unresolved_skus": unresolved,
        "no_counts": empty,
        "passed": not empty and unresolved == 0 and shortage <= limit,
    }
