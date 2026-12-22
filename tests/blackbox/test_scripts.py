"""The commands in the README, run the way a reader would run them."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def script(name, *arguments, root=ROOT):
    command = [sys.executable, str(root / "scripts" / name), *arguments]
    return subprocess.run(command, capture_output=True, text=True, cwd=root, check=False)


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("run_experiment.py", []),
        ("run_experiment.py", ["--period", "tomorrow"]),
        ("run_checks.py", ["everything"]),
        ("check_site_model.py", ["--period", "tomorrow"]),
        ("plant_bugs.py", ["--workers", "many"]),
    ],
)
def test_wrong_arguments_stop_with_usage(name, arguments):
    result = script(name, *arguments)
    assert result.returncode == 2
    assert "usage:" in result.stderr and "Traceback" not in result.stderr


@pytest.mark.parametrize("name", ["run_experiment.py", "run_checks.py"])
def test_help_explains_the_choices(name):
    result = script(name, "--help")
    assert result.returncode == 0
    assert "README" in result.stdout or "weather" in result.stdout


def test_summary_can_be_rebuilt_from_the_saved_scores(tmp_path):
    for folder in ("scripts", "results"):
        shutil.copytree(ROOT / folder, tmp_path / folder)
    (tmp_path / "figures").mkdir()
    (tmp_path / "results" / "summary.csv").unlink()
    result = script("summarize.py", root=tmp_path)
    assert result.returncode == 0, result.stderr
    rebuilt = (tmp_path / "results" / "summary.csv").read_text()
    assert rebuilt == (ROOT / "results" / "summary.csv").read_text()
    assert (tmp_path / "figures" / "history_length.png").stat().st_size > 10_000
    assert "stores count equally      20.0" in result.stdout
