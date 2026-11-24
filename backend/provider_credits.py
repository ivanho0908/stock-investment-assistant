"""Owner-confirmed account balance + authenticated normal-key limits.

The /credits endpoint officially requires management privileges. Do not place a
management Key in this application. A short-lived local dashboard confirmation
supplies account balance; the normal API Key's limits are checked by the SDK.
"""
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import json
from pathlib import Path

from backend.api_client import ModelError, write_record
from backend.budget import decimal_cost
from backend.settings import ROOT


def confirmation_path(log_dir: Path) -> Path:
    return log_dir/'openrouter_account'/'credits_confirmation.json'


def confirm_dashboard_credits(amount: float, log_dir: Path = ROOT/'logs') -> None:
    value=decimal_cost(amount)
    if value<=0:raise ValueError('Confirm a positive available balance from the account dashboard.')
    write_record(log_dir/'openrouter_account','credits_confirmation',{
        'source':'owner_dashboard_confirmation','available_usd':float(value),
        'confirmed_at_utc':datetime.now(timezone.utc).isoformat(),
        'note':'Owner attestation, not an API-verified account balance. No Key is stored.'})


def read_confirmation(log_dir: Path, minimum: float) -> dict:
    path=confirmation_path(log_dir)
    if not path.is_file():
        raise ModelError('Confirm available OpenRouter dashboard credits locally before an authorized test; no model request sent.',503)
    receipt=json.loads(path.read_text())
    when=datetime.fromisoformat(receipt['confirmed_at_utc'])
    age=datetime.now(timezone.utc)-when
    if age<timedelta(0) or age>timedelta(hours=1):
        raise ModelError('OpenRouter dashboard credit confirmation expired; reconfirm before a real request.',503)
    if receipt.get('source')!='owner_dashboard_confirmation' or decimal_cost(receipt['available_usd'])<Decimal(str(minimum)):
        raise ModelError('Confirmed OpenRouter balance cannot cover this request.',503)
    return receipt
