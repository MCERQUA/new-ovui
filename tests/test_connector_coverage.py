"""Keep the published app list and totals in step with the shipped directory."""
import subprocess
import sys
from pathlib import Path


def test_directory_matches_published_tables():
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "tools/connector_coverage.py"], cwd=root, check=True)
