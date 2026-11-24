"""Offline regression tests for leakage boundaries, bad data and database behavior."""
from __future__ import annotations

import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from scripts.data_pipeline import download_history, normalize_yfinance, run_pipeline
from scripts.database import connect_readonly, query_prices, store_prices
from scripts.validation import (
    PRICE_COLUMNS, ROOT, DataValidationError, expected_sessions,
    load_experiment, validate_config, validate_prices,
)


class ProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full_config, cls.profiles, _ = load_experiment()

    def setUp(self):
        self.config = copy.deepcopy(self.full_config)
        self.config["history"]["start_date"] = "2024-12-23"
        self.data = pd.DataFrame([
            [day, ticker, 100.0, 110.0, 90.0, 105.0, 1000]
            for ticker in self.config["tickers"]
            for day in sorted(expected_sessions(self.config))
        ], columns=PRICE_COLUMNS)

    def test_valid_fixture_and_christmas_holiday(self):
        clean, quality = validate_prices(self.data, self.config)
        self.assertEqual(len(clean), 30)
        self.assertEqual(quality["expected_sessions_per_ticker"], 6)
        self.assertNotIn("2024-12-25", set(clean["date"]))

    def test_missing_value_rejected(self):
        self.data.loc[0, "close"] = float("nan")
        with self.assertRaisesRegex(DataValidationError, "Missing values"):
            validate_prices(self.data, self.config)

    def test_duplicate_rejected(self):
        bad = pd.concat([self.data, self.data.iloc[[0]]], ignore_index=True)
        with self.assertRaisesRegex(DataValidationError, "Duplicate"):
            validate_prices(bad, self.config)

    def test_missing_session_rejected(self):
        with self.assertRaisesRegex(DataValidationError, "missing trading sessions"):
            validate_prices(self.data.iloc[1:], self.config)

    def test_missing_ticker_rejected(self):
        bad = self.data[self.data["ticker"] != "AAPL"]
        with self.assertRaisesRegex(DataValidationError, "ticker set"):
            validate_prices(bad, self.config)

    def test_test_period_row_rejected(self):
        self.data.loc[0, "date"] = "2025-01-02"
        with self.assertRaisesRegex(DataValidationError, "leakage"):
            validate_prices(self.data, self.config)

    def test_invalid_date_rejected(self):
        self.data.loc[0, "date"] = "2024-02-30"
        with self.assertRaisesRegex(DataValidationError, "Invalid calendar date"):
            validate_prices(self.data, self.config)

    def test_non_iso_date_rejected(self):
        self.data.loc[0, "date"] = "12/23/2024"
        with self.assertRaisesRegex(DataValidationError, "YYYY-MM-DD"):
            validate_prices(self.data, self.config)

    def test_holiday_row_rejected(self):
        self.data.loc[0, "date"] = "2024-12-25"
        with self.assertRaisesRegex(DataValidationError, "unexpected dates"):
            validate_prices(self.data, self.config)

    def test_invalid_ohlc_rejected(self):
        self.data.loc[0, "high"] = 80
        with self.assertRaisesRegex(DataValidationError, "OHLC ordering"):
            validate_prices(self.data, self.config)

    def test_nonpositive_price_rejected(self):
        self.data.loc[0, "low"] = 0
        with self.assertRaisesRegex(DataValidationError, "positive"):
            validate_prices(self.data, self.config)

    def test_infinite_price_rejected(self):
        self.data.loc[0, "close"] = float("inf")
        with self.assertRaisesRegex(DataValidationError, "non-finite"):
            validate_prices(self.data, self.config)

    def test_bad_volume_rejected(self):
        for value in (-1.0, 0.5, float(2**63)):
            with self.subTest(volume=value):
                bad = self.data.astype({"volume": "float64"})
                bad.loc[0, "volume"] = value
                with self.assertRaisesRegex(DataValidationError, "Volume"):
                    validate_prices(bad, self.config)

    def test_extra_column_rejected(self):
        with self.assertRaisesRegex(DataValidationError, "columns"):
            validate_prices(self.data.assign(test_close=123), self.config)

    def test_overlapping_config_rejected(self):
        self.config["test_period"]["start_date"] = "2024-12-31"
        with self.assertRaisesRegex(DataValidationError, "overlap"):
            validate_config(self.config, self.profiles)

    def test_wrong_exclusive_end_rejected(self):
        self.config["download"]["end_exclusive"] = "2025-01-02"
        with self.assertRaisesRegex(DataValidationError, "exclusive"):
            validate_config(self.config, self.profiles)

    def test_invalid_profile_cap_rejected(self):
        bad = copy.deepcopy(self.profiles)
        bad["profiles"][0]["max_single_stock_weight"] = 1.5
        with self.assertRaisesRegex(DataValidationError, "weight"):
            validate_config(self.config, bad)

    def test_modified_frozen_config_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("experiment_config.json", "profiles.json", "experiment_lock.json"):
                (root / name).write_bytes((ROOT / name).read_bytes())
            config = json.loads((root / "experiment_config.json").read_text(encoding="utf-8"))
            config["project"] = "modified after freeze"
            (root / "experiment_config.json").write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(DataValidationError, "Frozen configuration changed"):
                load_experiment(root)

    def test_yfinance_multiindex_normalization(self):
        columns = pd.MultiIndex.from_product([["Open", "High", "Low", "Close", "Volume"], ["MSFT"]], names=["Price", "Ticker"])
        raw = pd.DataFrame([[100, 110, 90, 105, 1000]], index=pd.to_datetime(["2024-12-23"]), columns=columns)
        actual = normalize_yfinance(raw, "MSFT")
        self.assertEqual(list(actual.columns), PRICE_COLUMNS)
        self.assertIsNone(actual.columns.name)
        self.assertEqual(actual.iloc[0]["date"], "2024-12-23")

    def test_download_never_requests_test_period(self):
        raw = pd.DataFrame([[100, 110, 90, 105, 1000]],
                           index=pd.to_datetime(["2024-12-23"]),
                           columns=["Open", "High", "Low", "Close", "Volume"])
        with patch("yfinance.download", return_value=raw) as download, patch("yfinance.set_tz_cache_location"):
            download_history(self.config)
        self.assertEqual(download.call_count, 5)
        for call in download.call_args_list:
            self.assertEqual(call.kwargs["end"], "2025-01-01")
            self.assertFalse(call.kwargs["auto_adjust"])
            self.assertTrue(call.kwargs["keepna"])

    def test_failed_download_has_bounded_retries(self):
        with patch("yfinance.download", return_value=pd.DataFrame()) as download, patch("time.sleep"), patch("yfinance.set_tz_cache_location"):
            with self.assertRaisesRegex(RuntimeError, "after 3 attempts"):
                download_history(self.config)
        self.assertEqual(download.call_count, 3)

    def test_database_roundtrip_idempotency_and_constraints(self):
        with tempfile.TemporaryDirectory() as temporary:
            db = Path(temporary) / "stocks.db"
            store_prices(self.data, db, self.config)
            store_prices(self.data, db, self.config)
            result = query_prices("msft", "2024-12-23", "2024-12-24", db)
            self.assertEqual(result["date"].tolist(), ["2024-12-23", "2024-12-24"])
            connection = connect_readonly(db)
            try:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM prices").fetchone()[0], 30)
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                with self.assertRaises(sqlite3.OperationalError):
                    connection.execute("DELETE FROM prices")
            finally:
                connection.close()
            connection = sqlite3.connect(db)
            try:
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute("INSERT INTO prices VALUES ('MSFT','2024-12-23',100,110,90,105,1000)")
            finally:
                connection.close()

    def test_query_boundaries_unknown_ticker_and_empty_weekend(self):
        with tempfile.TemporaryDirectory() as temporary:
            db = Path(temporary) / "stocks.db"
            store_prices(self.data, db, self.config)
            self.assertTrue(query_prices("MSFT", "2024-12-28", "2024-12-29", db).empty)
            for ticker, start, end in [
                ("MSFT", "2025-01-01", "2025-03-31"),
                ("MSFT", "2024-12-24", "2024-12-23"),
                ("MSFT", "2024-12-22", "2024-12-23"),
                ("MSFT'; DROP TABLE prices;--", "2024-12-23", "2024-12-24"),
                ("UNKNOWN", "2024-12-23", "2024-12-24"),
            ]:
                with self.subTest(ticker=ticker, start=start, end=end):
                    with self.assertRaises(DataValidationError):
                        query_prices(ticker, start, end, db)
            self.assertEqual(len(query_prices("MSFT", db_path=db)), 6)

    def test_missing_database_does_not_create_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            db = Path(temporary) / "missing.db"
            with self.assertRaises(FileNotFoundError):
                query_prices("MSFT", db_path=db)
            self.assertFalse(db.exists())

    def test_invalid_input_preserves_existing_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            existing = root / "stocks.db"
            existing.write_bytes(b"existing output must survive")
            bad_csv = root / "bad.csv"
            self.data.iloc[:1].to_csv(bad_csv, index=False)
            with self.assertRaises(DataValidationError):
                run_pipeline(root, bad_csv)
            self.assertEqual(existing.read_bytes(), b"existing output must survive")


if __name__ == "__main__":
    unittest.main(verbosity=2)
