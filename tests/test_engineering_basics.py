"""Engineering-basics acceptance tests.

These tests deliberately land before the packaging/CI/scheduler implementation.
They use only existing runtime dependencies and synthetic repository metadata.
"""
from __future__ import annotations

import pathlib
import re

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_project_metadata_declares_installable_cli_and_dev_tools():
    path = ROOT / "pyproject.toml"
    assert path.is_file(), "pyproject.toml must define the installable project"
    project = tomllib.loads(path.read_text())["project"]
    assert project["name"] == "market-data-scanner"
    assert project["requires-python"] == ">=3.10"
    assert any(item.lower().startswith("pandas>=2.0,<3") for item in project["dependencies"])
    assert "stock-intel" in project["scripts"]
    assert project["scripts"]["stock-intel"] == "stock_intel.cli:main"

    dependencies = {re.split(r"[<>=!~\[]", item, maxsplit=1)[0].lower()
                    for item in project["dependencies"]}
    assert {"pandas", "numpy", "pyyaml"} <= dependencies

    dev = {re.split(r"[<>=!~\\[]", item, maxsplit=1)[0].lower()
           for item in project["optional-dependencies"]["dev"]}
    assert {"pytest", "ruff", "mypy", "tomli"} <= dev


def test_lockfile_pins_runtime_and_development_dependencies():
    lock = ROOT / "requirements.lock"
    assert lock.is_file(), "a reproducible dependency lock is required"
    pins = {}
    for line in lock.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^;\s]+)", line)
        assert match, f"lock entry must be an exact pin: {line}"
        pins[match.group(1).lower().replace("_", "-")] = match.group(2)
    assert {"pandas", "numpy", "pyyaml", "pytest", "ruff", "mypy", "tomli"} <= set(pins)


def test_pytest_configuration_keeps_legacy_test_scripts_supported():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    pytest_config = config["tool"]["pytest"]["ini_options"]
    assert pytest_config["testpaths"] == ["tests"]
    assert "test_*.py" in pytest_config["python_files"]
    smoke = (ROOT / "tests" / "test_smoke.py").read_text()
    assert 'if __name__ == "__main__":' in smoke


def test_scheduler_definitions_are_reviewable_and_timezone_explicit():
    path = ROOT / "config" / "schedules.yaml"
    assert path.is_file(), "scheduler definitions must live in the repository"
    schedule = yaml.safe_load(path.read_text())
    assert schedule["timezone"] == "Asia/Kolkata"
    jobs = {job["id"]: job for job in schedule["jobs"]}
    assert set(jobs) == {
        "repo-premarket-report",
        "repo-intraday-monitor",
        "repo-bse-eod-refresh",
    }
    assert jobs["repo-premarket-report"]["cron"] == "30 8 * * 1-5"
    assert jobs["repo-bse-eod-refresh"]["cron"] == "30 19 * * 1-5"
    assert jobs["repo-intraday-monitor"]["enabled"] is False
    assert jobs["repo-intraday-monitor"]["interval_minutes"] == 5
    assert jobs["repo-intraday-monitor"]["digest_minutes"] == 15
    assert jobs["repo-intraday-monitor"]["runner"] == "external_orchestrator"
    for job in jobs.values():
        assert job["execution"] == "signals_only"
        assert job["order_placement"] is False


def test_ci_runs_pytest_legacy_scripts_and_hardcoded_symbol_audit():
    workflow = ROOT / ".github" / "workflows" / "ci.yml"
    assert workflow.is_file(), "GitHub Actions CI workflow is required"
    text = workflow.read_text()
    assert "python -m pytest" in text
    assert "scripts/audit_hardcoded_symbols.py" in text
    assert "tests/test_*.py" in text, "legacy direct-script test path must remain in CI"
    assert (ROOT / "scripts" / "audit_hardcoded_symbols.py").is_file()


def test_gitignore_excludes_build_artifacts():
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    assert "build/" in ignored
    assert "*.egg-info/" in ignored


def test_cli_main_is_callable_for_console_entrypoint():
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    from stock_intel.cli import main

    assert callable(main)


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print(f"{len(tests)}/{len(tests)} PASS")
