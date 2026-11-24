"""Read frozen parameters only. No price or database imports in the baseline path."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = 'gpt-4o'
VERSION = 'baseline-v1'
TEMPERATURE = 0.0
MAX_TOKENS = 2000


def load_parameters() -> tuple[dict, dict]:
    lock = json.loads((ROOT / 'experiment_lock.json').read_text())
    values = []
    for name in ('experiment_config.json', 'profiles.json'):
        raw = (ROOT / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != lock['sha256'][name]:
            raise RuntimeError(f'Frozen file changed: {name}')
        values.append(json.loads(raw))
    return values[0], values[1]
