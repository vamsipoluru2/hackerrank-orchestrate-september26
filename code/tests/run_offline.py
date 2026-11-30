"""Run the suite with temporary extraction caches and live-model calls blocked."""
import argparse
import hashlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
import llm_provider
import message_extraction
import vision_extraction


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pattern", default="test_*.py")
    args = parser.parse_args()
    protected = [ROOT / name for name in ("output.csv", "code.zip", "code/evaluation/fixtures/sample_output.csv",
                  "code/evaluation/usage_report.md", "code/cache/message_facts.json", "code/cache/image_facts.json")]
    hashes = {p: hashlib.sha256(p.read_bytes()).digest() for p in protected if p.exists()}
    with tempfile.TemporaryDirectory(prefix="buyorwait-offline-tests-") as work:
        message_cache, image_cache = Path(work) / "messages.json", Path(work) / "images.json"
        shutil.copy2(message_extraction.CACHE_PATH, message_cache)
        shutil.copy2(vision_extraction.CACHE_PATH, image_cache)
        with patch.object(message_extraction, "CACHE_PATH", message_cache), \
             patch.object(vision_extraction, "CACHE_PATH", image_cache), \
             patch.object(llm_provider, "call_text", side_effect=AssertionError("Live model forbidden")) as text, \
             patch.object(llm_provider, "call_vision", side_effect=AssertionError("Live model forbidden")) as vision:
            suite = unittest.defaultTestLoader.discover(str(ROOT / "code/tests"), pattern=args.pattern)
            result = unittest.TextTestRunner(verbosity=1).run(suite)
            text.assert_not_called()
            vision.assert_not_called()
    for path, before in hashes.items():
        if hashlib.sha256(path.read_bytes()).digest() != before:
            raise AssertionError("Protected artifact/cache changed: " + str(path.relative_to(ROOT)))
    print("Protected artifact/cache hashes unchanged:", len(hashes), "; live model calls: 0")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
