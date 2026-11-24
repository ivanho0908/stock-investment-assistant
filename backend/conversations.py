"""Local bounded session store. No access to Person A's database.

UUIDs are bearer identifiers for a local single-user demo, not authentication.
flock serializes each session across threads/processes, including clear/delete.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
from uuid import UUID, uuid4

from backend.api_client import write_record
from backend.baseline import resolve_conditions
from backend.interactive_profiles import STARTING_CONDITIONS
from backend.schemas import RecommendRequest
from backend.settings import ROOT

MAX_STORED_MESSAGES = 40


class SessionError(RuntimeError):
    def __init__(self, message: str, status_code: int = 404):
        super().__init__(message)
        self.status_code = status_code


class ConversationStore:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or ROOT / 'logs' / 'conversations'

    @contextmanager
    def locked(self, session_id: str):
        try:
            canonical = str(UUID(session_id))
        except ValueError as exc:
            raise SessionError('Invalid conversation ID', 422) from exc
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.directory / f'{canonical}.lock', os.O_CREAT | os.O_RDWR, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise SessionError('This conversation is busy. Wait, then restore its history before retrying.', 409) from exc
            yield canonical
        finally:
            os.close(fd)

    def read_unlocked(self, session_id: str) -> dict:
        path = self.directory / f'{session_id}.json'
        if not path.exists():
            raise SessionError('Conversation not found. Start a new conversation.')
        return json.loads(path.read_text())

    def save(self, state: dict) -> None:
        write_record(self.directory, state['session_id'], state)

    def create(self, profile_id: str | None, variant: str = 'baseline', *, interactive: bool = False) -> dict:
        conditions = resolve_conditions(RecommendRequest(profile_id=profile_id)).model_dump() if profile_id else None
        if interactive and conditions is not None:
            conditions.update(STARTING_CONDITIONS)
        state = {'session_id': str(uuid4()), 'profile_id': profile_id, 'conditions': conditions,
                 'variant': variant,
                 'custom_preferences': {}, 'cash_target_percentage': None,
                 'current_portfolio': None, 'portfolio_mode': None, 'messages': [], 'revision': 0,
                 'discarded_messages': 0, 'last_response': None,
                 'created_at_utc': datetime.now(timezone.utc).isoformat()}
        self.save(state)
        return self.public(state)

    def public(self, state: dict) -> dict:
        return {'variant': 'baseline', **{key: value for key, value in state.items() if key != 'last_response'}}

    def get(self, session_id: str) -> dict:
        with self.locked(session_id) as key:
            return self.public(self.read_unlocked(key))

    def delete(self, session_id: str) -> None:
        with self.locked(session_id) as key:
            self.read_unlocked(key)
            (self.directory / f'{key}.json').unlink()
            # Retain the tiny lock inode to avoid locking races with waiting workers.
