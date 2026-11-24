"""Verify the original unknown OpenAI entry after authorized append-only spending."""
import json

ORIGINAL_OPENAI_RUN='50cf7134-2f67-4f3c-baae-3dc3c5efb2d5'


def original_ledger_bytes(path):
    ledger=json.loads(path.read_text())
    # Preserve all original top-level values and the complete original entry.
    # New explicitly approved Poe runs are not part of the historic byte snapshot.
    ledger['entries']={ORIGINAL_OPENAI_RUN:ledger['entries'][ORIGINAL_OPENAI_RUN]}
    return (json.dumps(ledger,indent=2)+'\n').encode()
