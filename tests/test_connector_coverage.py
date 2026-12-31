"""Keep the published app list and totals in step with the shipped directory."""
import subprocess
import sys
from pathlib import Path


def test_directory_matches_published_tables():
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "tools/connector_coverage.py"], cwd=root, check=True)


def test_table_cells_escape_backslashes_before_pipes():
    from tools.connector_coverage import cell

    assert cell(r'a\|b') == r'a\\\|b'
    assert cell(r'a\\|b') == r'a\\\\\|b'
    assert cell('a|b\nc') == r'a\|b c'
