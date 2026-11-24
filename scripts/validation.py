"""Shared configuration, provenance and historical-price validation."""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, timedelta
from pathlib import Path

import exchange_calendars as xcals
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PRICE_COLUMNS = ["date", "ticker", "open", "high", "low", "close", "volume"]


class DataValidationError(ValueError):
    """Input fails a frozen experiment or price-quality requirement."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iso_date(value: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise DataValidationError(f"Expected YYYY-MM-DD, got {value!r}")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise DataValidationError(f"Invalid calendar date: {value!r}") from exc


def validate_config(config: dict, profiles: dict) -> None:
    try:
        tickers = config["tickers"]
        if (not isinstance(tickers, list) or len(tickers) != 5
                or len(set(tickers)) != 5
                or any(not re.fullmatch(r"[A-Z]{1,8}", t) for t in tickers)):
            raise DataValidationError("Exactly five unique uppercase tickers are required")
        start = iso_date(config["history"]["start_date"])
        cutoff = iso_date(config["history"]["cutoff_date"])
        test_start = iso_date(config["test_period"]["start_date"])
        test_end = iso_date(config["test_period"]["end_date"])
        if not start <= cutoff < test_start <= test_end:
            raise DataValidationError("Historical and test dates overlap or are out of order")
        download = config["download"]
        if iso_date(download["end_exclusive"]) != cutoff + timedelta(days=1):
            raise DataValidationError("Download end must be cutoff + one day (exclusive)")
        if download["interval"] != "1d" or config["data_columns"] != PRICE_COLUMNS:
            raise DataValidationError("Daily OHLCV schema is required")
        for flag in ("auto_adjust", "back_adjust", "repair", "actions", "prepost"):
            if download[flag] is not False:
                raise DataValidationError(f"This experiment requires {flag}=False")
        if download["keepna"] is not True:
            raise DataValidationError("keepna=True is required to expose missing observations")
        if config["currency"] != "USD" or profiles["currency"] != "USD":
            raise DataValidationError("This experiment uses USD")
        if config["session_calendar"] != "XNYS":
            raise DataValidationError("This US equity experiment uses XNYS session dates")
        if set(config["stock_metadata"]) != set(tickers):
            raise DataValidationError("Every selected ticker must have a rationale")
        users = profiles["profiles"]
        if profiles["fictional"] is not True or len(users) != 3:
            raise DataValidationError("Exactly three fictional profiles are required")
        if len({u["profile_id"] for u in users}) != 3:
            raise DataValidationError("Profile IDs must be unique")
        if {u["risk_preference"] for u in users} != {"low", "medium", "high"}:
            raise DataValidationError("Profiles must cover low, medium and high risk preferences")
        for user in users:
            for field in ("budget_usd", "max_single_stock_weight"):
                value = user[field]
                if (isinstance(value, bool) or not isinstance(value, (float, int))
                        or not math.isfinite(value) or value <= 0):
                    raise DataValidationError(f"Invalid {field} in {user['profile_id']}")
            if user["max_single_stock_weight"] > 1:
                raise DataValidationError("Stock weight must be in (0, 1]")
            months = user["investment_horizon_months"]
            if isinstance(months, bool) or not isinstance(months, int) or months <= 0:
                raise DataValidationError("Horizon must be a positive integer in months")
            if not isinstance(user["allow_cash"], bool):
                raise DataValidationError("allow_cash must be boolean")
    except (KeyError, TypeError) as exc:
        raise DataValidationError(f"Malformed experiment configuration: {exc}") from exc


def load_experiment(project_dir: Path = ROOT) -> tuple[dict, dict, dict]:
    project_dir = Path(project_dir)
    config = json.loads((project_dir / "experiment_config.json").read_text(encoding="utf-8"))
    profiles = json.loads((project_dir / "profiles.json").read_text(encoding="utf-8"))
    validate_config(config, profiles)
    lock = json.loads((project_dir / "experiment_lock.json").read_text(encoding="utf-8"))
    for name in ("experiment_config.json", "profiles.json"):
        if sha256_file(project_dir / name) != lock["sha256"][name]:
            raise DataValidationError(f"Frozen configuration changed: {name}; start a new experiment instead")
    return config, profiles, lock


def expected_sessions(config: dict) -> set[str]:
    start = iso_date(config["history"]["start_date"])
    end = iso_date(config["history"]["cutoff_date"])
    # Padding lets a holiday such as Jan 1 fall inside the calendar's bounds.
    calendar = xcals.get_calendar(
        config["session_calendar"],
        start=(start - timedelta(days=31)).isoformat(),
        end=(end + timedelta(days=31)).isoformat(),
    )
    return set(calendar.sessions_in_range(start.isoformat(), end.isoformat()).strftime("%Y-%m-%d"))


def read_prices_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"date": str, "ticker": str}, float_precision="round_trip")


def validate_prices(frame: pd.DataFrame, config: dict) -> tuple[pd.DataFrame, dict]:
    if list(frame.columns) != PRICE_COLUMNS:
        raise DataValidationError(f"CSV columns must be exactly {PRICE_COLUMNS}")
    if frame.empty:
        raise DataValidationError("Price dataset is empty")
    data = frame.copy()
    null_count = int(data.isna().sum().sum())
    if null_count:
        raise DataValidationError(f"Missing values: {null_count}; no imputation is permitted")
    if not data["date"].map(lambda x: isinstance(x, str)).all():
        raise DataValidationError("Dates must be YYYY-MM-DD strings")
    for value in data["date"].unique():
        iso_date(value)
    if set(data["ticker"]) != set(config["tickers"]):
        raise DataValidationError("Price ticker set differs from frozen five-stock universe")
    duplicate_count = int(data.duplicated(["ticker", "date"]).sum())
    if duplicate_count:
        raise DataValidationError(f"Duplicate ticker/date records: {duplicate_count}")
    start, cutoff = config["history"]["start_date"], config["history"]["cutoff_date"]
    if not data["date"].between(start, cutoff).all():
        raise DataValidationError("Price outside historical window; possible test-period leakage")
    for column in PRICE_COLUMNS[2:]:
        data[column] = pd.to_numeric(data[column], errors="coerce")
        if not data[column].map(lambda x: pd.notna(x) and math.isfinite(x)).all():
            raise DataValidationError(f"Non-numeric or non-finite {column}")
    if (data[["open", "high", "low", "close"]] <= 0).any().any():
        raise DataValidationError("OHLC prices must be positive")
    if ((data["high"] < data[["open", "close", "low"]].max(axis=1))
            | (data["low"] > data[["open", "close", "high"]].min(axis=1))).any():
        raise DataValidationError("Invalid OHLC ordering")
    volume = data["volume"]
    if ((volume < 0) | (volume % 1 != 0) | (volume >= 2**63)).any():
        raise DataValidationError("Volume must be a nonnegative 64-bit integer")
    data["volume"] = volume.astype("int64")
    for column in ("open", "high", "low", "close"):
        data[column] = data[column].astype("float64")
    expected = expected_sessions(config)
    per_ticker = {}
    for ticker in config["tickers"]:
        dates = set(data.loc[data["ticker"] == ticker, "date"])
        missing, extra = sorted(expected - dates), sorted(dates - expected)
        if missing or extra:
            raise DataValidationError(
                f"{ticker}: missing trading sessions={missing[:10]}, unexpected dates={extra[:10]}"
            )
        per_ticker[ticker] = {
            "rows": len(dates), "first_date": min(dates), "last_date": max(dates),
            "missing_sessions": missing, "unexpected_dates": extra,
        }
    data = data.sort_values(["ticker", "date"]).reset_index(drop=True)
    report = {
        "status": "PASS", "total_rows": len(data), "ticker_count": len(per_ticker),
        "expected_sessions_per_ticker": len(expected), "null_values": null_count,
        "duplicate_ticker_date_rows": duplicate_count, "out_of_window_rows": 0,
        "invalid_ohlc_rows": 0, "invalid_volume_rows": 0,
        "first_date": data["date"].min(), "last_date": data["date"].max(),
        "per_ticker": per_ticker,
    }
    return data, report
