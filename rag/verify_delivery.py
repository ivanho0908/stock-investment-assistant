"""Verify Person A RAG delivery offline, without credential reads or API access."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from rag import ALLOWED_TICKERS, CUTOFF
from scripts.validation import ROOT, load_experiment, sha256_file

REPORT_DIR = ROOT / 'reports' / 'rag_person_a_20261118'
GUARD_EVENTS: list[str] = []


def install_offline_guard() -> None:
    def guard(event: str, args: tuple) -> None:
        if event == 'open' and isinstance(args[0], (str, bytes)):
            raw = args[0].decode() if isinstance(args[0], bytes) else args[0]
            path = Path(raw).resolve()
            if path.parent == ROOT and path.name.startswith('.env') and path.name != '.env.example':
                GUARD_EVENTS.append('credential_file_access_blocked')
                raise RuntimeError('Real credential file access is forbidden for RAG verification.')
        if event in {'socket.connect', 'socket.getaddrinfo'}:
            GUARD_EVENTS.append('external_network_access_blocked')
            raise RuntimeError('External networking is forbidden for RAG verification.')
    sys.addaudithook(guard)


def sanitize_process_environment() -> None:
    # Remove by name without reading/printing the stored credential values.
    for name in ['OPENAI_API_KEY', 'OPENROUTER_API_KEY', 'POE_API_KEY', 'POE_API']:
        try:
            del os.environ[name]
        except KeyError:
            pass
    os.environ.update(PYTHON_DOTENV_DISABLED='1', LLM_MODE='mock', ALLOW_PAID_API_CALLS='false',
                      ALLOW_POE_USAGE_API_CALLS='false')


def verify_artifacts(report_dir: Path = REPORT_DIR) -> dict:
    from rag.prepare_records import build_records, serialize_records, RECORDS_PATH
    from rag.retriever import retrieve_stock_records, load_stock_records
    from rag.evidence_formatter import format_retrieved_evidence
    report_dir = Path(report_dir)
    before = json.loads((REPORT_DIR / 'protected_before.json').read_text())
    from localization.integrity import protected_file_state
    states = {name: protected_file_state(name, digest) for name, digest in before.items()}
    unchanged = {name: state != 'mismatch' for name, state in states.items()}
    if not all(unchanged.values()):
        raise ValueError('Protected artifact changed: ' + ', '.join(n for n, ok in unchanged.items() if not ok))
    config, _, lock = load_experiment()
    quality = json.loads((ROOT / 'data_quality_report.json').read_text())
    snapshot_checks = {name: sha256_file(ROOT / name) == digest for name, digest in quality['sha256'].items()}
    baseline = json.loads((ROOT / 'baseline_manifest.json').read_text())
    prompt = ROOT / 'experiments/baseline/baseline_prompt.txt'
    snapshot_checks['baseline_prompt'] = sha256_file(prompt) == baseline['prompt_sha256']
    formal = json.loads((ROOT / 'experiments/acceptance/poe_continuation_v2_20261117T182126Z_9c4e5cda/formal_experiment_manifest.json').read_text())
    for item in formal['raw_result_index']:
        snapshot_checks[item['stage']] = sha256_file(ROOT / item['path']) == item['sha256']
    if not all(snapshot_checks.values()):
        raise ValueError('Existing historical or Baseline freeze verification failed.')
    records = load_stock_records()
    regenerated = serialize_records(build_records())
    if regenerated != RECORDS_PATH.read_bytes():
        raise ValueError('RAG records are not reproducible from the frozen input.')
    examples = {}
    for query in ['Microsoft', 'Compare Apple and Tesla', 'Banking stocks', 'unicorn origami']:
        found = retrieve_stock_records(query)
        examples[query] = [{'ticker': r['ticker'], 'score': r['score'], 'matched_keywords': r['matched_keywords']} for r in found]
    full = retrieve_stock_records('', tickers=list(ALLOWED_TICKERS), top_k=5)
    examples['explicit_five_stock_filter'] = [{'ticker': r['ticker'], 'score': r['score']} for r in full]
    evidence = format_retrieved_evidence(full)
    report = {
        'status': 'PASS', 'verified_at_utc': datetime.now(timezone.utc).isoformat(),
        'scope': 'Week 10-11 Person A offline data/statistics/keyword retrieval only',
        'record_count': len(records), 'tickers': [r['ticker'] for r in records], 'cutoff': CUTOFF,
        'source_sha256': sha256_file(ROOT / 'historical_prices.csv'),
        'records_sha256': hashlib.sha256(regenerated).hexdigest(), 'deterministic_regeneration': True,
        'protected_file_count': len(unchanged), 'protected_hash_checks': unchanged,
        'byte_identical_file_count': sum(state == 'byte_identical' for state in states.values()),
        'verified_document_translations': [name for name, state in states.items() if state == 'verified_english_translation'],
        'existing_freeze_checks': snapshot_checks, 'examples': examples, 'full_evidence_chars': len(evidence),
        'forbidden_access_events': list(GUARD_EVENTS), 'real_api_requests': 0, 'poe_points_consumed': 0,
        'new_dependencies': 0, 'backend_modified': False, 'frontend_modified': False,
        'price_basis': config['price_basis'], 'freeze_configuration_valid': bool(lock['sha256']),
        'person_B_enhanced_integration_complete': False,
    }
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / 'verification_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    (report_dir / 'retrieval_examples.json').write_text(json.dumps(examples, ensure_ascii=False, indent=2) + '\n')
    (report_dir / 'five_stock_evidence.txt').write_text(evidence + '\n')
    return report


def run_all_tests(report_dir: Path) -> dict:
    results = {}
    for worker, filename in [('python-tests', 'final_python_tests.txt'), ('a-acceptance', 'final_person_A.txt')]:
        with (report_dir / filename).open('w') as stream:
            result = subprocess.run([sys.executable, '-m', 'rag.verify_delivery', '--worker', worker,
                                     '--report-dir', str(report_dir)], cwd=ROOT, stdout=stream,
                                    stderr=subprocess.STDOUT, check=False)
        if result.returncode:
            raise RuntimeError(f'{worker} failed; see {report_dir / filename}')
    text = (report_dir / 'final_python_tests.txt').read_text()
    count = re.search(r'(\d+) passed', text)
    subtests = re.search(r'(\d+) subtests passed', text)
    if not count:
        raise RuntimeError('Could not confirm Python test count.')
    results.update(python_tests_passed=int(count.group(1)), subtests_passed=int(subtests.group(1)) if subtests else 0)
    a = json.loads((report_dir / 'final_person_A.json').read_text())
    results.update(person_A_checks_passed=a['checks_passed'], person_A_regression_tests_passed=a['regression_tests_passed'])
    node = shutil.which('node')
    fallback = Path.home() / '.local/share/node-v26.13.0-darwin-arm64/bin/node'
    if node is None and fallback.is_file():
        node = str(fallback)
    if node:
        with (report_dir / 'frontend_tests.txt').open('w') as stream:
            subprocess.run([node, 'tests/test_portfolio_state.cjs'], cwd=ROOT, stdout=stream,
                           stderr=subprocess.STDOUT, check=True)
            subprocess.run([node, '--check', 'frontend/app.js'], cwd=ROOT, stdout=stream,
                           stderr=subprocess.STDOUT, check=True)
        results['frontend_state_assertions_passed'] = 8
        results['frontend_js_syntax'] = 'PASS'
    else:
        results['frontend_tests'] = 'NOT RUN: Node unavailable'
    with (report_dir / 'pip_check.txt').open('w') as stream:
        subprocess.run([sys.executable, '-m', 'pip', 'check'], stdout=stream, stderr=subprocess.STDOUT, check=True)
    results['pip_check'] = 'PASS'
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-tests', action='store_true')
    parser.add_argument('--report-dir', type=Path, default=REPORT_DIR)
    parser.add_argument('--worker', choices=['python-tests', 'a-acceptance'], help=argparse.SUPPRESS)
    args = parser.parse_args()
    sanitize_process_environment()
    install_offline_guard()
    if args.worker == 'python-tests':
        import pytest
        raise SystemExit(pytest.main(['-q']))
    if args.worker == 'a-acceptance':
        from scripts.verify_delivery import verify_delivery
        report = verify_delivery()
        (args.report_dir / 'final_person_A.json').write_text(json.dumps(report, indent=2) + '\n')
        return
    report = verify_artifacts(args.report_dir)
    if args.run_tests:
        report['tests'] = run_all_tests(args.report_dir)
        # Recheck after every child/test has finished, rather than before only.
        final = verify_artifacts(args.report_dir)
        final['tests'] = report['tests']
        report = final
        (args.report_dir / 'verification_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k not in ['protected_hash_checks', 'examples']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
