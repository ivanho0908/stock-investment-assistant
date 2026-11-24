"""English working documents with verifiable originals and unchanged Unicode fixture."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import zipfile
from localization.integrity import protected_hash_matches, protected_file_state
from scripts.validation import ROOT

HAN = re.compile('[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003134f]')


def test_document_translations_preserve_verifiable_originals():
    manifest=json.loads((ROOT/'localization/manifest.json').read_text())
    assert len(manifest['documents'])==9
    for name,row in manifest['documents'].items():
        assert protected_file_state(name,row['original_sha256'])=='verified_english_translation'
        assert not HAN.search((ROOT/name).read_text()),name


def test_scientific_files_cannot_use_document_translation_exception():
    for name in ['profiles.json','historical_prices.csv','stocks.db','backend/baseline.py',
                 'experiments/baseline/baseline_prompt.txt','logs/budget/ledger.json']:
        assert not protected_hash_matches(name,'0'*64),name
        assert protected_hash_matches(name,hashlib.sha256((ROOT/name).read_bytes()).hexdigest())


def test_unicode_token_budget_fixture_keeps_same_runtime_value():
    tree=ast.parse((ROOT/'tests/test_final_acceptance.py').read_text())
    matches=[node for node in ast.walk(tree) if isinstance(node,ast.Constant) and
             node.value==chr(0x4e2d)+chr(0x6587)+'🙂']
    assert len(matches)==1


def test_project_working_text_has_no_chinese_literals():
    excluded={'.venv','.python','.git','.pytest_cache','__pycache__','.browser-tests','.cache'}
    found=[]
    for directory,folders,files in os.walk(ROOT):
        folders[:]=[f for f in folders if f not in excluded and not f.startswith('.staging-')]
        for filename in files:
            if filename.startswith('.env') or Path(filename).suffix.lower() in {'.zip','.db','.jpg','.jpeg','.png','.pdf','.pyc'}:
                continue
            path=Path(directory)/filename
            try:text=path.read_text()
            except (UnicodeError,OSError):continue
            if HAN.search(text):found.append(str(path.relative_to(ROOT)))
    assert found==[]
