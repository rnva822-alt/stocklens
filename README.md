# StockLens

The shop lists 102 field notebooks. The warehouse has six cases of twelve and another twelve loose. **Can the shop promise all 102?**

**[Open the sample ledger](https://rnva822-alt.github.io/stocklens/)**

StockLens compares two inventory exports, converts cases to pieces, and traces each discrepancy to the bins that produced it. The report opens in a browser and works offline. Python 3.9+ is the only runtime dependency.

![An inventory ledger with six exceptions and the exact calculation for a shortage of eighteen notebooks](docs/ledger.png)

## Try the sample

Run this from the project root. No setup or network access is needed.

```sh
python3 -m stocklens examples/shop.csv examples/warehouse.csv \
  --catalog examples/catalog.csv --html out/report.html \
  --csv out/issues.csv --json out/result.json
```

Open **out/report.html**. The sample contains 16 products, of which six need a second look. Select **Steel bookend**. The numbers look right if you add them, but both warehouse rows refer to bin D-12. The tool withholds that total until somebody checks the source.

- The HTML report supports search, filtering and a breakdown by source line.
- The CSV includes only the products that need attention. Text that could start a spreadsheet formula gets a leading apostrophe.
- JSON keeps every count and both sets of source rows. Use it to preserve identifiers such as `00124` when another application might interpret them as numbers. Counts outside the exact integer range of JavaScript are decimal strings in both JSON exports.

For a reusable command, install with `python3 -m pip install .` in a virtual environment. Replace `python3 -m stocklens` with `stocklens`.

## Bring your own exports

Use comma-separated UTF-8 files with a header. Column order is flexible and extra columns are ignored. The [examples](examples) show a complete set.

| File | Required columns | Row meaning |
| --- | --- | --- |
| Shop and warehouse | `sku,bin,quantity,unit` | One count per SKU and bin in each snapshot |
| Catalog | `sku,name,case_size` | One product and its pieces per case |

Use `each` or `case`. A count is a non-negative integer of up to nine digits. A case holds 1–999999 pieces. If the shop has a single total for each product, use a constant bin such as `Online`. SKU and bin comparisons trim surrounding whitespace and preserve case.

**Gap = warehouse pieces − shop pieces.** A negative result means the shop advertises more units than the warehouse counted.

| Status | Meaning |
| --- | --- |
| Mismatch | Both counts are known and differ. |
| Review | A row has a bad quantity, unit, bin, unknown SKU or duplicate bin. This takes priority over missing data. |
| Missing | One snapshot has no row for this SKU. A recorded zero still counts as a row. |
| Matched | Both totals are known and equal. |

A missing SKU field or an ambiguous catalog stops the run. Products absent from both snapshots stay out of the report. Use snapshots from the same cutoff time and account for reservations upstream. A discrepancy alone cannot establish where stock went. StockLens never writes back to a shop or warehouse.

## Automate a check

Add `--fail-on-issues` to return exit code **1** when any SKU needs attention. Reports are still written. Normal completion returns **0**, while bad inputs or an output failure return **2**.

### Set a shortage limit

If the shop can tolerate a small shortage, use `--max-shortage PIECES` in place of `--fail-on-issues`. StockLens adds up the missing pieces across SKUs after converting cases. Five spare pens cannot cover a shortage of five notebooks.

```sh
python3 -m stocklens examples/shop.csv examples/warehouse.csv \
  --catalog examples/catalog.csv --max-shortage 25 \
  --html out/check.html --json out/check.json
```

The sample deliberately exits with **1**. It has 23 confirmed missing pieces across two SKUs, which fits the limit. Three other SKUs have unresolved counts, so the true shortage is still unknown. The HTML report shows the verdict and `shortage_check` in the JSON report records the limit, confirmed shortage, affected and unresolved SKU counts, and pass status.

| Situation | Exit code |
| --- | ---: |
| Every observed SKU has reliable counts and the total shortage is at or below the limit | 0 |
| The shortage exceeds the limit, a count is missing or under review, or both exports have no rows | 1 |
| The limit is invalid, the input cannot be parsed, or a report cannot be written | 2 |

Use `--max-shortage 0` to block overselling while allowing extra warehouse stock. A product omitted from both exports is invisible to the check. Compare the expected SKU list upstream if you need a completeness guarantee.

## Implementation and tests

The [engine](stocklens/engine.py) groups rows in memory and sorts the findings. Retaining all source lines makes the report auditable and means memory use grows with the two inputs. Keep reports private if the underlying exports contain sensitive stock data.

Run `python3 -m unittest discover -s tests -v` to check reconciliation, CLI behavior and export safety. GitHub Actions also installs the package and saves a sample report with each build.
