import copy
import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from timeline_export import export_rows, validate_timeline_prices


def timeline_records():
    """Synthetic metadata and price records are returned for offline checks."""
    base = "https://example.invalid/selectiontimeline/v1/"
    return [
        {"url": base + "metadata?eventId=event:a&subcategoryId=category:a", "status": 200,
         "capturedAt": "2020-01-02T01:00:00Z", "body": {
             "events": [{"id": "event:a", "name": "Example event", "status": "STARTED"}],
             "markets": [{"id": "market_a", "eventId": "event:a"}],
             "selections": [{"id": "selection:a", "marketId": "market_a", "name": "Example selection"}],
             "availableWindows": [{"type": "ALL", "label": "All"}], "defaultWindow": "ALL"}},
        {"url": base + "prices?selectionIds=selection%3Aa&window=ALL&projection=slim", "status": 200,
         "capturedAt": "2020-01-02T01:00:00Z", "body": {
             "granularity": "Day", "windowStart": "2020-01-01T00:00:00Z", "windowEnd": "2020-01-02T00:00:00Z",
             "selections": {"selection:a": {"points": [
                 {"timestamp": "2020-01-02T00:30:00Z", "close": {
                     "probability": .23, "displayOdds": {"american": "+310", "decimal": "4.10"}}},
                 {"timestamp": "2020-01-01T00:00:00Z", "close": {
                     "probability": .52, "displayOdds": {"american": "−110", "decimal": "1.90"}}},
             ]}}}},
    ]


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.captures = timeline_records()
        self.metadata, self.price = self.captures

    def test_export_keeps_each_point_and_bucket_semantics(self):
        rows, diagnostics = export_rows(self.captures)
        expected = sum(len(series["points"]) for r in self.captures if "/prices?" in r["url"]
                       for series in r["body"]["selections"].values())
        self.assertEqual(len(rows), expected)
        self.assertEqual(diagnostics, [])
        self.assertTrue(any(r["afterReportedWindowEnd"] for r in rows))
        self.assertTrue(any(r["decimalDisplay"] == "4.10" and r["providerProbability"] == .23 for r in rows))
        self.assertEqual(rows[0]["americanRaw"], "−110")
        self.assertEqual(rows[0]["american"], "-110")
        self.assertEqual(rows[0]["eventId"], "event:a")
        for selection in {r["selectionId"] for r in rows}:
            for window in {r["requestedWindow"] for r in rows}:
                times = [r["timestamp"] for r in rows if r["selectionId"] == selection and r["requestedWindow"] == window]
                self.assertEqual(times, sorted(times))

    def test_identity_shape_and_conflicting_time_errors_are_rejected(self):
        malformed = copy.deepcopy(self.price["body"])
        malformed["selections"] = []
        self.assertTrue(validate_timeline_prices(malformed))
        for mutation in ("duplicate", "timezone", "probability", "window"):
            body = copy.deepcopy(self.price["body"])
            series = next(iter(body["selections"].values()))
            if mutation == "duplicate": series["points"].append(copy.deepcopy(series["points"][0]))
            if mutation == "timezone": series["points"][0]["timestamp"] = "2026-10-11T02:00:00"
            if mutation == "probability": series["points"][0]["close"]["probability"] = 2
            if mutation == "window": body["windowStart"], body["windowEnd"] = body["windowEnd"], body["windowStart"]
            self.assertTrue(validate_timeline_prices(body), mutation)
        for shape in ("duplicate", "dictionary"):
            metadata = copy.deepcopy(self.metadata)
            if shape == "duplicate": metadata["body"]["selections"].append(metadata["body"]["selections"][0])
            else: metadata["body"]["selections"] = {}
            with self.assertRaises(ValueError): export_rows([metadata, self.price])
        for body in (None, [], {"selections": {1: {"points": []}}}):
            self.assertTrue(validate_timeline_prices(body))

    def test_empty_history_and_missing_selection_are_explicit(self):
        price = copy.deepcopy(self.price)
        next(iter(price["body"]["selections"].values()))["points"] = []
        rows, diagnostics = export_rows([self.metadata, price])
        self.assertEqual(rows, [])
        self.assertEqual(diagnostics[0]["kind"], "empty_series")
        price["body"]["selections"] = {}
        rows, diagnostics = export_rows([self.metadata, price])
        self.assertEqual(rows, [])
        self.assertEqual(diagnostics[0]["kind"], "missing_requested_selection")

    def test_missing_metadata_and_failed_reads_are_explicit(self):
        rows, diagnostics = export_rows([self.price])
        self.assertEqual(diagnostics, [{"kind": "missing_metadata", "selectionId": "selection:a"}])
        self.assertTrue(all(row["eventId"] is None for row in rows))
        self.price["status"] = 403
        self.assertEqual(export_rows(self.captures), ([], []))

    def test_csv_round_trip_preserves_punctuation_zero_and_missing_odds(self):
        metadata, price = copy.deepcopy(self.metadata), copy.deepcopy(self.price)
        metadata["body"]["selections"][0]["name"] = 'Team, "quoted"\nsecond line'
        point = next(iter(price["body"]["selections"].values()))["points"][0]
        point["close"] = {"probability": 0, "displayOdds": {"american": None}}
        rows, _ = export_rows([metadata, price])
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
        decoded = list(csv.DictReader(io.StringIO(stream.getvalue())))
        self.assertEqual(len(decoded), len(rows))
        self.assertEqual(decoded[0]["selectionName"], 'Team, "quoted"\nsecond line')
        edited = next(r for r in decoded if r["timestamp"] == point["timestamp"])
        self.assertEqual(edited["providerProbability"], "0")
        self.assertEqual(edited["american"], "")

    def test_cli_uses_explicit_paths_from_an_unrelated_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            output = Path(directory) / "prices.csv"
            source.write_text(json.dumps(self.captures), encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/timeline_export.py"),
                                     str(source), str(output)], cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["points"], 2)
            with output.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["selectionId"], "selection:a")
            self.assertEqual({p.name for p in Path(directory).iterdir()}, {"input.json", "prices.csv"})

    def test_cli_rejects_empty_history_and_input_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            output = Path(directory) / "prices.csv"
            source.write_text("[]", encoding="utf-8")
            for destination, message in ((output, "No price points"), (source, "must differ")):
                result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/timeline_export.py"),
                                         str(source), str(destination)], cwd=directory, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
            self.assertFalse(output.exists())
            self.assertEqual(source.read_text(encoding="utf-8"), "[]")


if __name__ == "__main__":
    unittest.main()
