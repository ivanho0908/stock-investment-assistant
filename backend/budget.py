"""Project-wide $5 local spend guard. Reservations precede every live SDK call.

Account billing is external. Unknown outcomes keep their full reservation;
possible hidden SDK retry costs stay reserved even after a successful response.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import fcntl
import json
import os
from pathlib import Path
import tempfile

LIMIT_USD = Decimal('5.00')


class BudgetError(RuntimeError):
    pass


def decimal_cost(value) -> Decimal:
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise BudgetError('Invalid recorded cost; reconcile the local ledger first.') from exc
    if not result.is_finite() or result < 0:
        raise BudgetError('Invalid recorded cost; reconcile the local ledger first.')
    return result


def input_token_bound(messages: list[dict]) -> int:
    # Byte-based ceiling, deliberately above ordinary text token counts. Includes
    # JSON escaping plus per-message and request framing allowance; no cache credit.
    return len(json.dumps(messages, ensure_ascii=True, separators=(',', ':')).encode()) + 32 * len(messages) + 256


def estimate_reservation(messages: list[dict], output_limit: int, retries: int, pricing: dict) -> dict:
    if not 1 <= output_limit <= 2000 or not 0 <= retries <= 2:
        raise BudgetError('Output/retry limit is outside the approved local guard bounds.')
    bound = input_token_bound(messages)
    if bound + output_limit > 128000:
        raise BudgetError('Conservative context bound exceeds the GPT-4o context limit.')
    single = (Decimal(bound) * decimal_cost(pricing['input_per_million'])
              + Decimal(output_limit) * decimal_cost(pricing['output_per_million'])) / 1000000
    single = single.quantize(Decimal('0.00000001'), rounding=ROUND_CEILING)
    return {'input_tokens_upper_bound': bound, 'max_output_tokens': output_limit,
            'max_retries': retries, 'per_attempt_upper_usd': float(single),
            'reserved_usd': float(single * (retries + 1))}


class BudgetGuard:
    def __init__(self, audit_dir: Path, limit: Decimal = LIMIT_USD):
        self.audit_dir = Path(audit_dir)
        self.directory = self.audit_dir / 'budget'
        self.limit = min(decimal_cost(limit), LIMIT_USD)
        self.path = self.directory / 'ledger.json'

    @contextmanager
    def locked(self):
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.directory / 'ledger.lock', os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def read(self) -> dict:
        if not self.path.exists():
            return {'schema_version': 1, 'limit_usd': float(self.limit), 'entries': {}}
        try:
            ledger = json.loads(self.path.read_text())
            if ledger['schema_version'] != 1 or not isinstance(ledger['entries'], dict):
                raise ValueError('schema')
            self.limit = min(self.limit, decimal_cost(ledger['limit_usd']))
            return ledger
        except (ValueError, KeyError, TypeError) as exc:
            raise BudgetError('Budget ledger is unreadable; no paid call is allowed.') from exc

    def save(self, ledger: dict) -> None:
        ledger['limit_usd'] = float(self.limit)
        fd, name = tempfile.mkstemp(prefix='.ledger-', dir=self.directory)
        try:
            with os.fdopen(fd, 'w') as stream:
                json.dump(ledger, stream, indent=2, allow_nan=False)
                stream.write('\n')
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    def accounting(self, ledger: dict) -> dict:
        total = sum((decimal_cost(entry['budget_charge_usd']) for entry in ledger['entries'].values()), Decimal(0))
        known = sum((decimal_cost(entry['estimated_cost_usd']) for entry in ledger['entries'].values()
                     if entry.get('estimated_cost_usd') is not None), Decimal(0))
        previous = Decimal(0)
        for path in self.audit_dir.glob('*.json'):
            try:
                row = json.loads(path.read_text())
            except (OSError, ValueError) as exc:
                raise BudgetError('An audit record is unreadable; reconcile before paid calls.') from exc
            if row.get('mode') != 'live' or row.get('run_id', path.stem) in ledger['entries']:
                continue
            if row.get('estimated_cost_usd') is None:
                raise BudgetError('A previous live call has unknown cost; reconcile it before further paid calls.')
            previous += decimal_cost(row['estimated_cost_usd']).quantize(Decimal('0.00000001'), rounding=ROUND_CEILING)
        return {'limit_usd': float(self.limit), 'prior_verified_local_cost_usd': float(previous),
                'known_guarded_cost_usd': float(known), 'charged_or_reserved_usd': float(total + previous),
                'remaining_local_budget_usd': float(self.limit - total - previous),
                'note': 'Retry/unknown-outcome reserves are not invoices. Account limits remain separate.'}

    def status(self) -> dict:
        with self.locked():
            return self.accounting(self.read())

    def reserve(self, run_id: str, messages: list[dict], output_limit: int, retries: int, pricing: dict) -> dict:
        estimate = estimate_reservation(messages, output_limit, retries, pricing)
        with self.locked():
            ledger = self.read()
            if run_id in ledger['entries']:
                raise BudgetError('Run ID already has a budget reservation; refusing duplicate call.')
            status = self.accounting(ledger)
            if decimal_cost(estimate['reserved_usd']) > Decimal(str(status['remaining_local_budget_usd'])):
                raise BudgetError('The request and retry reserve would exceed the project US$5 cumulative budget.')
            entry = {**estimate, 'budget_charge_usd': estimate['reserved_usd'], 'estimated_cost_usd': None,
                     'status': 'reserved', 'timestamp_utc': datetime.now(timezone.utc).isoformat(),
                     'pricing': dict(pricing)}
            ledger['entries'][run_id] = entry
            self.save(ledger)
            return dict(entry)

    def finish(self, run_id: str, actual_cost: float | None, *, not_sent: bool = False) -> None:
        with self.locked():
            ledger = self.read()
            entry = ledger['entries'][run_id]
            if entry['status'] != 'reserved':
                raise BudgetError('Budget reservation has already been finalized.')
            if not_sent:
                entry.update(status='not_sent', budget_charge_usd=0.0, estimated_cost_usd=0.0)
            elif actual_cost is None:
                entry['status'] = 'unknown_outcome_reserved'
            else:
                cost = decimal_cost(actual_cost)
                retry_liability = decimal_cost(entry['per_attempt_upper_usd']) * entry['max_retries']
                entry.update(status='completed', estimated_cost_usd=float(cost),
                             budget_charge_usd=float((cost + retry_liability).quantize(Decimal('0.00000001'), rounding=ROUND_CEILING)),
                             possible_retry_liability_usd=float(retry_liability))
            self.save(ledger)
