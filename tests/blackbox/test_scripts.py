"""The commands in the README, run the way a reader would run them."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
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


def test_site_files_match_the_saved_results():
    """The page quotes these numbers, so an old copy of them would be a false claim."""
    page = pd.DataFrame(json.loads((ROOT / "web" / "results.json").read_text()))
    summary = pd.read_csv(ROOT / "results" / "summary.csv")
    site = pd.read_csv(ROOT / "results" / "site_model.csv")
    for column in ("own", "adaptive", "own_days_low", "own_days_high"):
        both = page[column].notna()
        np.testing.assert_allclose(page[column][both], summary[column][both])
        assert np.isinf(summary[column][~both]).all()
    week = site[(site["days"] == 7) & (site["quantile"] == 0.5)].iloc[0]
    html = (ROOT / "web" / "index.html").read_text()
    assert f'<span id="site-worth">{week["own_days_needed"]:.0f}</span>' in html

    scores = pd.read_csv(ROOT / "results" / "restaurant.csv")
    scores = scores[(scores["days"] == 7) & (scores["quantile"] == 0.5)]
    error = (scores["cost"] / scores["demand"]).groupby(scores["method"]).mean()
    assert f"{error['adaptive']:.1%} of sales" in html
    assert f"{error['own ridge']:.1%} from" in html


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
