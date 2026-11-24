"""Offline acceptance check: delivered data, SQLite, reconstruction and regression tests."""
from __future__ import annotations

import argparse
import json
import platform
import re
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from scripts.database import SELECT_COLUMNS, connect_readonly, get_metadata, query_prices, store_prices
from scripts.validation import (
    ROOT, DataValidationError, load_experiment, read_prices_csv,
    sha256_file, validate_prices,
)


def verify_delivery() -> dict:
    checks = []

    def check(condition: bool, name: str) -> None:
        if not condition:
            raise DataValidationError(f"FAIL: {name}")
        checks.append(name)
        print(f"PASS: {name}", flush=True)

    config, _, lock = load_experiment()
    check(True, "frozen_configuration_and_profiles")
    csv_path, db_path = ROOT / "historical_prices.csv", ROOT / "stocks.db"
    clean, quality = validate_prices(read_prices_csv(csv_path), config)
    check(True, "complete_ohlcv_schema_and_all_trading_sessions")
    report = json.loads((ROOT / "data_quality_report.json").read_text(encoding="utf-8"))
    check(report["status"] == "PASS" and report["total_rows"] == len(clean), "quality_report_row_count")
    check(report["frozen_config_sha256"] == lock["sha256"], "report_matches_frozen_parameters")
    check(report["history_window"] == config["history"] and report["test_period"] == config["test_period"],
          "report_matches_experiment_dates")
    check(report["test_prices_downloaded"] is False, "historical_only_provenance")
    check(report["pipeline_started_at_utc"] >= lock["frozen_at_utc"], "freeze_precedes_pipeline_run")
    for name in ("historical_prices.csv", "stocks.db"):
        check(sha256_file(ROOT / name) == report["sha256"][name], f"sha256_{name}")
    connection = connect_readonly(db_path)
    try:
        check(connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "sqlite_integrity")
        stored = pd.read_sql_query(f"SELECT {SELECT_COLUMNS} FROM prices ORDER BY ticker, date", connection)
        pk = {row[1]: row[5] for row in connection.execute("PRAGMA table_info(prices)") if row[5]}
        check(pk == {"ticker": 1, "date": 2}, "sqlite_composite_primary_key")
        test_rows = connection.execute("SELECT COUNT(*) FROM prices WHERE date > ?",
                                       (config["history"]["cutoff_date"],)).fetchone()[0]
        check(test_rows == 0, "sqlite_has_zero_post_cutoff_prices")
    finally:
        connection.close()
    pd.testing.assert_frame_equal(clean, stored)
    check(True, "csv_equals_sqlite_exactly")
    metadata = get_metadata(db_path)
    check(metadata["tickers"] == config["tickers"]
          and metadata["history_start"] == config["history"]["start_date"]
          and metadata["historical_cutoff"] == config["history"]["cutoff_date"]
          and metadata["test_start"] == config["test_period"]["start_date"]
          and metadata["test_end"] == config["test_period"]["end_date"], "sqlite_metadata_dates_and_universe")
    for ticker in config["tickers"]:
        result = query_prices(ticker, db_path=db_path)
        expected = clean[clean["ticker"] == ticker].reset_index(drop=True)
        pd.testing.assert_frame_equal(result, expected)
        days = expected["date"].tolist()
        first, last = days[len(days) // 2], days[len(days) // 2 + 10]
        ranged = query_prices(ticker, first, last, db_path)
        pd.testing.assert_frame_equal(ranged, expected[expected["date"].between(first, last)].reset_index(drop=True))
    check(True, "five_tickers_full_and_inclusive_date_range_queries")
    try:
        query_prices(config["tickers"][0], config["test_period"]["start_date"],
                     config["test_period"]["end_date"], db_path)
    except DataValidationError:
        check(True, "test_period_query_rejected")
    else:
        check(False, "test_period_query_rejected")
    with tempfile.TemporaryDirectory(prefix="dsai4207-acceptance-") as temporary:
        out = Path(temporary)
        rebuilt = subprocess.run(
            [sys.executable, "-m", "scripts.data_pipeline", "--from-csv", str(csv_path), "--output-dir", str(out)],
            cwd=ROOT, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=120,
        )
        if rebuilt.returncode:
            raise DataValidationError(f"Offline rebuild failed:\n{rebuilt.stdout}\n{rebuilt.stderr}")
        rebuilt_csv, _ = validate_prices(read_prices_csv(out / "historical_prices.csv"), config)
        pd.testing.assert_frame_equal(clean, rebuilt_csv)
        for ticker in config["tickers"]:
            pd.testing.assert_frame_equal(query_prices(ticker, db_path=out / "stocks.db"),
                                          query_prices(ticker, db_path=db_path))
        check(True, "offline_cli_csv_to_sqlite_reconstruction")
        store_prices(clean, out / "stocks.db", config)
        check(len(query_prices(config["tickers"][0], db_path=out / "stocks.db"))
              == quality["expected_sessions_per_ticker"], "repeat_import_is_idempotent")
    tests = subprocess.run([sys.executable, "-m", "unittest", "tests.test_project", "-v"],
                           cwd=ROOT, text=True, encoding="utf-8", errors="replace",
                           capture_output=True, timeout=120)
    if tests.returncode:
        raise DataValidationError(f"Regression tests failed:\n{tests.stdout}\n{tests.stderr}")
    matched = re.search(r"Ran (\d+) tests", tests.stderr)
    if not matched:
        raise DataValidationError("Unable to confirm regression test count")
    count = int(matched.group(1))
    check(count >= 25, "offline_regression_tests")
    result = {
        "status": "PASS", "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "python_version": platform.python_version(), "platform": platform.platform(),
        "sqlite_version": sqlite3.sqlite_version, "checks_passed": len(checks),
        "checks": checks, "regression_tests_passed": count,
        "total_rows": len(clean), "rows_per_ticker": quality["expected_sessions_per_ticker"],
        "data_range": {"start": quality["first_date"], "end": quality["last_date"]},
        "test_period_prices_in_delivery": 0,
        "configuration_frozen_at_utc": lock["frozen_at_utc"],
        "data_sha256": report["sha256"],
        "core_file_sha256": {name: sha256_file(ROOT / name) for name in (
            "experiment_config.json", "profiles.json", "experiment_lock.json", "requirements.txt",
            "scripts/data_pipeline.py", "scripts/database.py", "scripts/validation.py",
            "tests/test_project.py", "scripts/verify_delivery.py",
        )},
        "network_required_for_verification": False,
    }
    print(f"ALL PASS: {len(checks)} acceptance checks; {count} regression tests; {len(clean)} price rows")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Optionally write the self-check result as JSON")
    args = parser.parse_args()
    try:
        result = verify_delivery()
    except (ValueError, OSError, sqlite3.Error, AssertionError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"ERROR: {exc}\n")
    if args.report:
        args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
