"""SQLite storage and read-only, parameterized historical-price queries."""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import pandas as pd

from scripts.validation import ROOT, DataValidationError, iso_date, validate_prices

DEFAULT_DB = ROOT / "stocks.db"
SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    ticker TEXT NOT NULL,
    date TEXT NOT NULL CHECK(length(date) = 10),
    open REAL NOT NULL CHECK(open > 0),
    high REAL NOT NULL CHECK(high >= open AND high >= close AND high >= low),
    low REAL NOT NULL CHECK(low > 0 AND low <= open AND low <= close),
    close REAL NOT NULL CHECK(close > 0),
    volume INTEGER NOT NULL CHECK(volume >= 0 AND typeof(volume) = 'integer'),
    PRIMARY KEY (ticker, date)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY NOT NULL,
    value TEXT NOT NULL
) WITHOUT ROWID;
"""
SELECT_COLUMNS = "date, ticker, open, high, low, close, volume"


def connect_readonly(db_path: Path = DEFAULT_DB) -> sqlite3.Connection:
    path = Path(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Database not found: {path}")
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def store_prices(frame: pd.DataFrame, db_path: Path, config: dict) -> None:
    """Replace the complete historical snapshot transactionally; repeated imports are idempotent."""
    data, _ = validate_prices(frame, config)
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    metadata = {
        "schema_version": 1, "experiment_id": config["experiment_id"],
        "tickers": config["tickers"], "currency": config["currency"],
        "history_start": config["history"]["start_date"],
        "historical_cutoff": config["history"]["cutoff_date"],
        "test_start": config["test_period"]["start_date"],
        "test_end": config["test_period"]["end_date"],
        "price_basis": config["price_basis"], "row_count": len(data),
    }
    connection = sqlite3.connect(path)
    try:
        connection.executescript(SCHEMA)
        with connection:
            connection.execute("DELETE FROM prices")
            connection.execute("DELETE FROM metadata")
            connection.executemany(
                f"INSERT INTO prices ({SELECT_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                data.itertuples(index=False, name=None),
            )
            connection.executemany(
                "INSERT INTO metadata (key, value) VALUES (?, ?)",
                [(key, json.dumps(value, ensure_ascii=False)) for key, value in metadata.items()],
            )
    finally:
        connection.close()


def get_metadata(db_path: Path = DEFAULT_DB) -> dict:
    connection = connect_readonly(db_path)
    try:
        return {key: json.loads(value) for key, value in connection.execute("SELECT key, value FROM metadata")}
    finally:
        connection.close()


def query_prices(
    ticker: str,
    start_date: str | None = None,
    end_date: str | None = None,
    db_path: Path = DEFAULT_DB,
) -> pd.DataFrame:
    """Return date-sorted OHLCV. Both date bounds are inclusive; outside-history requests fail."""
    metadata = get_metadata(db_path)
    if not isinstance(ticker, str) or ticker.upper() not in metadata["tickers"]:
        raise DataValidationError(f"Unknown ticker: {ticker!r}; allowed: {metadata['tickers']}")
    ticker = ticker.upper()
    start = metadata["history_start"] if start_date is None else start_date
    end = metadata["historical_cutoff"] if end_date is None else end_date
    iso_date(start)
    iso_date(end)
    if start > end:
        raise DataValidationError("start_date must not exceed end_date")
    if start < metadata["history_start"] or end > metadata["historical_cutoff"]:
        raise DataValidationError("Query outside historical window; test-period queries are forbidden")
    connection = connect_readonly(db_path)
    try:
        return pd.read_sql_query(
            f"SELECT {SELECT_COLUMNS} FROM prices WHERE ticker = ? AND date >= ? AND date <= ? ORDER BY date",
            connection, params=(ticker, start, end),
        )
    finally:
        connection.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticker", required=True)
    parser.add_argument("--start", dest="start_date")
    parser.add_argument("--end", dest="end_date")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    try:
        frame = query_prices(args.ticker, args.start_date, args.end_date, args.db)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"ERROR: {exc}\n")
    print(frame.to_string(index=False))
    print(f"Rows: {len(frame)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
