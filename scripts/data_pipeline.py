"""Download only the frozen historical window, validate it and build CSV/SQLite artifacts."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import sqlite3
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from scripts.database import SELECT_COLUMNS, connect_readonly, store_prices
from scripts.validation import (
    PRICE_COLUMNS, ROOT, DataValidationError, load_experiment,
    read_prices_csv, sha256_file, validate_prices,
)


def normalize_yfinance(raw: pd.DataFrame, ticker: str) -> pd.DataFrame:
    if raw is None or raw.empty:
        raise DataValidationError(f"Yahoo returned no data for {ticker}")
    frame = raw.copy()
    if isinstance(frame.columns, pd.MultiIndex):
        if set(frame.columns.get_level_values(-1)) != {ticker}:
            raise DataValidationError(f"Unexpected ticker columns in Yahoo response for {ticker}")
        frame.columns = frame.columns.get_level_values(0)
    required = ["Open", "High", "Low", "Close", "Volume"]
    if any(column not in frame.columns for column in required):
        raise DataValidationError(f"Incomplete OHLCV response for {ticker}")
    index = pd.DatetimeIndex(frame.index)
    if index.tz is not None:
        index = index.tz_convert("America/New_York").tz_localize(None)
    data = frame[required].rename(columns=str.lower).copy()
    data.insert(0, "ticker", ticker)
    data.insert(0, "date", index.strftime("%Y-%m-%d"))
    data.columns.name = None
    return data.reset_index(drop=True)[PRICE_COLUMNS]


def download_history(config: dict) -> pd.DataFrame:
    # Lazy import keeps offline reconstruction independent of Yahoo connectivity.
    import yfinance as yf

    yf.set_tz_cache_location(str(Path(tempfile.gettempdir()) / "dsai4207-yfinance-cache"))
    frames = []
    for ticker in config["tickers"]:
        last_error = None
        for attempt in range(1, 4):
            try:
                print(f"Downloading {ticker} (attempt {attempt}/3)", flush=True)
                raw = yf.download(
                    ticker,
                    start=config["history"]["start_date"],
                    end=config["download"]["end_exclusive"],
                    interval="1d", auto_adjust=False, back_adjust=False,
                    repair=False, actions=False, prepost=False, keepna=True,
                    threads=False, progress=False, timeout=30,
                    multi_level_index=True,
                )
                frames.append(normalize_yfinance(raw, ticker))
                break
            except Exception as exc:
                last_error = exc
                if attempt < 3:
                    time.sleep(2 ** attempt)
        else:
            raise RuntimeError(f"Download failed for {ticker} after 3 attempts: {last_error}") from last_error
    return pd.concat(frames, ignore_index=True)


def run_pipeline(output_dir: Path = ROOT, from_csv: Path | None = None) -> dict:
    config, _, lock = load_experiment()
    started_at = datetime.now(timezone.utc).isoformat()
    if datetime.fromisoformat(lock["frozen_at_utc"]) > datetime.now(timezone.utc):
        raise DataValidationError("Configuration freeze timestamp is in the future")
    if from_csv is None:
        frame = download_history(config)
        source = {"mode": "online_download", "provider": "Yahoo Finance via yfinance"}
    else:
        frame = read_prices_csv(from_csv)
        source = {"mode": "offline_csv_rebuild", "input_file": Path(from_csv).name,
                  "input_sha256": sha256_file(from_csv)}
    clean, quality = validate_prices(frame, config)
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    # No delivered file is replaced until downloading and every validation pass.
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=output_dir) as temporary:
        staging = Path(temporary)
        csv_path, db_path = staging / "historical_prices.csv", staging / "stocks.db"
        clean.to_csv(csv_path, index=False, encoding="utf-8", lineterminator="\n")
        roundtrip, _ = validate_prices(read_prices_csv(csv_path), config)
        pd.testing.assert_frame_equal(clean, roundtrip)
        store_prices(roundtrip, db_path, config)
        connection = connect_readonly(db_path)
        try:
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise DataValidationError("SQLite integrity check failed")
            stored = pd.read_sql_query(f"SELECT {SELECT_COLUMNS} FROM prices ORDER BY ticker, date", connection)
        finally:
            connection.close()
        pd.testing.assert_frame_equal(roundtrip, stored)
        quality.update({
            "experiment_id": config["experiment_id"], "source": source,
            "pipeline_started_at_utc": started_at,
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
            "configuration_frozen_at_utc": lock["frozen_at_utc"],
            "frozen_config_sha256": lock["sha256"],
            "history_window": config["history"], "test_period": config["test_period"],
            "test_prices_downloaded": False,
            "download_end_exclusive": config["download"]["end_exclusive"],
            "sha256": {"historical_prices.csv": sha256_file(csv_path), "stocks.db": sha256_file(db_path)},
            "versions": {package: importlib.metadata.version(package)
                         for package in ("pandas", "yfinance", "exchange-calendars")},
            "sqlite_integrity": "ok", "csv_sqlite_equal": True,
        })
        (staging / "data_quality_report.json").write_text(
            json.dumps(quality, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        # The report is the final commit marker; verify_delivery checks file hashes.
        for name in ("historical_prices.csv", "stocks.db", "data_quality_report.json"):
            os.replace(staging / name, output_dir / name)
    print(f"PASS: {quality['total_rows']} rows, {quality['ticker_count']} tickers, "
          f"{quality['first_date']} through {quality['last_date']}")
    print(f"Artifacts: {output_dir}")
    return quality


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-csv", type=Path, help="Rebuild offline from a complete historical CSV")
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        run_pipeline(args.output_dir, args.from_csv)
    except (ValueError, OSError, RuntimeError, sqlite3.Error, AssertionError) as exc:
        parser.exit(1, f"ERROR: {exc}\nExisting validated output is kept if failure occurs before publication.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
