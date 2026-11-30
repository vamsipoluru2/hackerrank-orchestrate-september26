"""Check existing sample fixtures and CLI flags without touching submission files."""
import contextlib
import csv
import io
import runpy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import main
import llm_provider
import message_extraction
import vision_extraction

ROOT = Path(__file__).resolve().parents[2]
HISTORICAL_FIXTURE = ROOT / "code/evaluation/fixtures/sample_output.csv"
FIXTURE = ROOT / "code/evaluation/fixtures/phase4d_public_predictions.csv"


@unittest.skipUnless(FIXTURE.exists() and HISTORICAL_FIXTURE.exists() and (ROOT / "dataset/sample_requests.csv").exists(),
                     "Repository sample fixtures are required for CSV parity checks")
class CsvCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="buyorwait-csv-test-")
        self.addCleanup(self.directory.cleanup)
        self.work = Path(self.directory.name)
        for name, module in (("messages", message_extraction), ("images", vision_extraction)):
            cache = self.work / (name + ".json")
            shutil.copy2(module.CACHE_PATH, cache)
            patcher = patch.object(module, "CACHE_PATH", cache)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.model_mocks = []
        for name in ("call_text", "call_vision"):
            patcher = patch.object(llm_provider, name, side_effect=AssertionError("Live model calls forbidden"))
            self.model_mocks.append(patcher.start())
            self.addCleanup(patcher.stop)

    def assert_fixture(self, output):
        # The Phase 4D snapshot includes coverage language. Preserve the
        # historical contract on every amount, date and payment field.
        self.assertEqual(output.read_bytes(), FIXTURE.read_bytes().replace(b"\r\n", b"\n"))
        before = list(csv.DictReader(HISTORICAL_FIXTURE.read_text(encoding="utf-8").splitlines()))
        actual = list(csv.DictReader(output.read_text(encoding="utf-8").splitlines()))
        self.assertEqual(len(actual), len(before))
        for old, new in zip(before, actual):
            old.pop("decision_explanation")
            new.pop("decision_explanation")
            self.assertEqual(old, new)
        for model in self.model_mocks:
            model.assert_not_called()

    def test_run_preserves_existing_25_row_fixture(self):
        output = self.work / "sample.csv"
        rows = main.run(ROOT / "dataset", "sample_requests.csv", output)
        self.assertEqual(len(rows), 25)
        self.assert_fixture(output)

    def test_cli_flags_and_csv_bytes_remain_supported(self):
        output = self.work / "cli.csv"
        argv = [str(ROOT / "code/main.py"), "--dataset-dir", str(ROOT / "dataset"),
                "--requests", "sample_requests.csv", "--output", str(output)]
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()) as stdout:
            runpy.run_path(str(ROOT / "code/main.py"), run_name="__main__")
        self.assertIn("Wrote 25 rows", stdout.getvalue())
        self.assert_fixture(output)


if __name__ == "__main__":
    unittest.main()
