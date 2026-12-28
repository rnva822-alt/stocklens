import csv
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from stocklens import InputError, reconcile
from stocklens.__main__ import main
from stocklens.outputs import as_csv, as_html, as_json


class InventoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.shop, self.store, self.catalog = [self.root / name for name in
                                              ("shop.csv", "warehouse.csv", "catalog.csv")]
        self.catalog.write_text("sku,name,case_size\n01,Pad,8\n02,Pen,2\n", encoding="utf-8")
        self.set_counts("01,A,16,each", "01,B,2,case")

    def set_counts(self, a, b):
        for path, rows in [(self.shop, a), (self.store, b)]:
            path.write_text("\ufeffsku,bin,quantity,unit\n" + rows + "\n", encoding="utf-8")

    def run_report(self):
        return reconcile(self.shop, self.store, self.catalog)

    def item(self):
        return self.run_report()["items"][0]

    def test_distinct_bins_add_and_convert(self):
        self.set_counts("01,X,18,each", "01,A,2,CASE\n01,B,2,each")
        self.assertEqual(self.item()["status"], "match")
        self.assertEqual(self.item()["warehouse"], 18)
        self.assertEqual(self.item()["warehouse_rows"][1]["line"], 3)

    def test_same_bin_for_other_skus_is_allowed(self):
        self.set_counts("01,A,16,each\n02,A,0,each", "01,A,2,case\n02,A,0,each")
        self.assertEqual(self.run_report()["summary"]["match"], 2)

    def test_absence_is_not_zero(self):
        self.set_counts("01,X,0,each", "02,X,0,each")
        rows = self.run_report()["items"]
        self.assertEqual([x["status"] for x in rows], ["missing", "missing"])
        self.assertEqual([x["difference"] for x in rows], [None, None])

    def test_duplicate_invalidates_that_side(self):
        self.set_counts("01,X,16,each", "01,A,1,case\n01,A,8,each")
        self.assertEqual(self.item()["status"], "review")
        self.assertIsNone(self.item()["warehouse"])
        self.assertIsNone(self.item()["difference"])
        self.assertIn("line 2", self.item()["reason"])

    def test_bad_cells_do_not_create_phantom_deltas(self):
        for line in ("01,,1,each", "01,X,-1,each", "01,X,1.5,case",
                     "01,X,13,boxes", "1,X,1,each", "01,X,1000000000,each"):
            with self.subTest(line=line):
                self.set_counts(line, "")
                self.assertEqual(self.item()["status"], "review")
                self.assertIsNone(self.item()["shop"])

    def test_csv_lines_include_multiline_records(self):
        self.set_counts('02,"X\n1",1,each\n01,X,20,each', "01,B,2,case")
        self.assertEqual(self.item()["shop_rows"][0]["line"], 4)
        self.assertEqual(self.item()["difference"], -4)

    def test_bad_catalog(self):
        for extra in ["01,Pad,4", "03,Clips,0", "04,,2"]:
            with self.subTest(extra=extra):
                self.catalog.write_text("sku,name,case_size\n01,Pad,8\n" + extra, encoding="utf-8")
                with self.assertRaises(InputError):
                    self.run_report()

    def test_bad_structure(self):
        for text in ["sku,bin,unit\n", "sku,bin,unit,quantity,SKU\n",
                     "sku,bin,quantity,unit\n,B,2,each", "sku,bin,quantity,unit\n01,B,2"]:
            with self.subTest(text=text):
                self.shop.write_text(text, encoding="utf-8")
                with self.assertRaises(InputError):
                    self.run_report()

    def test_untrusted_text_roundtrip(self):
        self.catalog.write_text("sku,name,case_size\n01,=</script><b>Pad,8\n", encoding="utf-8")
        self.set_counts("01,A,2,case", "01,B,13,each")
        report = self.run_report()
        csv_row = list(csv.DictReader(io.StringIO(as_csv(report))))[0]
        self.assertEqual(csv_row["name"], "'=</script><b>Pad")
        self.assertEqual(csv_row["difference"], "-3")
        html = as_html(report)
        self.assertNotIn("</script><b>", html)
        payload = html.split('type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(payload), report)

    def test_large_counts_have_the_same_json_representation(self):
        self.catalog.write_text("sku,name,case_size\n01,Pad,999999\n", encoding="utf-8")
        self.set_counts("01,A,10,each", "\n".join(f"01,{i},999999999,case" for i in range(12)))
        report = self.run_report()
        payload = as_html(report).split('type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(payload), json.loads(as_json(report)))
        self.assertEqual(json.loads(payload)["items"][0]["warehouse"], str(12 * 999999999 * 999999))

    def test_demo(self):
        folder = Path(__file__).resolve().parents[1] / "examples"
        report = reconcile(*(folder / f"{part}.csv" for part in ["shop", "warehouse", "catalog"]))
        self.assertEqual(report["summary"], {"delta": 3, "review": 1, "missing": 2, "match": 10})
        self.assertEqual(len(list(csv.DictReader(io.StringIO(as_csv(report))))), 6)

    def shortage_run(self, limit):
        html = self.root / "report.html"
        raw = self.root / "report.json"
        args = [self.shop, self.store, "--catalog", self.catalog,
                "--html", html, "--json", raw, "--max-shortage", limit]
        console = io.StringIO()
        with redirect_stdout(console), redirect_stderr(io.StringIO()):
            code = main(list(map(str, args)))
        report = json.loads(raw.read_text(encoding="utf-8"))
        embedded = html.read_text(encoding="utf-8").split('type="application/json">')[1]
        self.assertEqual(json.loads(embedded.split("</script>")[0]), report)
        self.assertIn("PASS" if code == 0 else "FAIL", console.getvalue())
        self.assertEqual(code == 0, report["shortage_check"]["passed"])
        return code, report["shortage_check"]

    def test_shortage_budget_does_not_net_different_skus(self):
        self.set_counts("01,A,3,case\n02,A,1,each", "01,B,19,each\n02,B,6,each")
        code, check = self.shortage_run(4)
        self.assertEqual(code, 1)
        self.assertEqual(check["shortage_pieces"], 5)
        self.assertEqual(check["shortage_skus"], 1)
        self.assertEqual(self.shortage_run(5)[0], 0)
        self.set_counts("01,A,3,case\n02,A,4,each", "01,B,19,each\n02,B,2,each")
        self.assertEqual(self.shortage_run(6)[1]["shortage_pieces"], 7)

    def test_shortage_budget_requires_known_counts(self):
        for rows in ("02,Y,0,each", "01,Y,3,each\n01,Y,3,each"):
            with self.subTest(rows=rows):
                self.set_counts("01,X,0,each", rows)
                code, check = self.shortage_run(1000)
                self.assertEqual(code, 1)
                self.assertGreater(check["unresolved_skus"], 0)
                self.assertEqual(check["shortage_pieces"], 0)
        self.set_counts("", "")
        code, check = self.shortage_run(0)
        self.assertEqual(code, 1)
        self.assertTrue(check["no_counts"])
        self.set_counts("01,X,0,each", "01,Y,4,each")
        self.assertEqual(self.shortage_run(0)[0], 0)

    def test_shortage_flag_validation(self):
        args = list(map(str, [self.shop, self.store, "--catalog", self.catalog, "--max-shortage"]))
        for extra in (["-1"], ["1.5"], ["2", "--fail-on-issues"]):
            with self.subTest(extra=extra), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main(args + extra)
                self.assertEqual(error.exception.code, 2)

    def test_cli(self):
        html, raw, issues = (self.root / f"out/test.{ext}" for ext in ["html", "json", "csv"])
        args = list(map(str, [self.shop, self.store, "--catalog", self.catalog, "--html",
                             html, "--json", raw, "--csv", issues, "--fail-on-issues"]))
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(args), 0)
            self.assertTrue(html.is_file() and issues.is_file())
            self.assertNotIn("shortage_check", json.loads(raw.read_text(encoding="utf-8")))
            self.set_counts("01,X,10,each", "01,Y,16,each")
            self.assertEqual(main(args), 1)
            self.assertEqual(json.loads(raw.read_text(encoding="utf-8"))["items"][0]["difference"], 6)
            before = self.shop.read_bytes()
            self.assertEqual(main(args + ["-o", str(self.shop)]), 2)
            alias = self.root / "other.csv"
            os.link(self.shop, alias)
            self.assertEqual(main(args + ["--csv", str(alias)]), 2)
            self.assertEqual(self.shop.read_bytes(), before)
