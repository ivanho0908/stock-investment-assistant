"""Verify protected files, archived originals, and document translations."""
from pathlib import Path
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parent.parent
MOVED_ROOT_SCRIPTS = {
    'data_pipeline.py', 'database.py', 'test_project.py', 'validation.py', 'verify_delivery.py',
}


def protected_file_state(name: str, expected_hash: str) -> str:
    if name == 'README.md':
        original = ROOT / 'README_A_W8W9.md'
        if (ROOT / name).is_file() and original.is_file():
            if hashlib.sha256(original.read_bytes()).hexdigest() == expected_hash:
                return 'verified_archived_readme'
    path = ROOT / name
    if not path.is_file():
        if name in MOVED_ROOT_SCRIPTS:
            archive = ROOT / 'localization/original_root_scripts.zip'
            try:
                with zipfile.ZipFile(archive) as source:
                    archived_hash = hashlib.sha256(source.read(name)).hexdigest()
            except (OSError, KeyError, zipfile.BadZipFile):
                return 'mismatch'
            if archived_hash == expected_hash:
                return 'verified_archived_script'
        return 'mismatch'
    current_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    if current_hash == expected_hash:
        return 'byte_identical'
    # Scientific/code/data files cannot use this exception.
    if Path(name).suffix != '.md':
        return 'mismatch'
    manifest_path = ROOT / 'localization/manifest.json'
    if not manifest_path.is_file():
        return 'mismatch'
    manifest = json.loads(manifest_path.read_text())
    row = manifest['documents'].get(name)
    if not row or row['original_sha256'] != expected_hash or row['english_sha256'] != current_hash:
        return 'mismatch'
    archive = ROOT / manifest['archive']
    if hashlib.sha256(archive.read_bytes()).hexdigest() != manifest['archive_sha256']:
        return 'mismatch'
    with zipfile.ZipFile(archive) as source:
        original_hash = hashlib.sha256(source.read(name)).hexdigest()
    return 'verified_english_translation' if original_hash == expected_hash else 'mismatch'


def protected_hash_matches(name: str, expected_hash: str) -> bool:
    return protected_file_state(name, expected_hash) != 'mismatch'
