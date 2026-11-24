"""Build five deterministic historical records from the unchanged local CSV."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from rag import ALLOWED_TICKERS, CUTOFF, HISTORY_START, VERSION
from rag.historical_stats import summarize_stock
from scripts.validation import ROOT, load_experiment, read_prices_csv, sha256_file, validate_prices

RECORDS_PATH = Path(__file__).with_name('stock_records.json')
MANIFEST_PATH = Path(__file__).with_name('stock_records_manifest.json')

# Lexical taxonomy only, not assertions about company performance on a past date.
LEXICON = {
    'MSFT': {'aliases': ['Microsoft Corporation', 'Microsoft Corp'],
             'business': ['software', 'enterprise software', 'cloud', 'cloud computing'],
             'sector': ['Information Technology', 'technology']},
    'AMZN': {'aliases': ['Amazon.com', 'Amazon.com Inc', 'Amazon Inc'],
             'business': ['e-commerce', 'ecommerce', 'retail', 'logistics', 'AWS', 'cloud', 'cloud computing'],
             'sector': ['Consumer Discretionary']},
    'JPM': {'aliases': ['JPMorgan', 'JPMorgan Chase & Co', 'JP Morgan', 'JP Morgan Chase', 'J.P. Morgan'],
            'business': ['bank', 'banking', 'credit', 'capital markets'],
            'sector': ['Financials', 'financial sector']},
    'TSLA': {'aliases': ['Tesla Inc', 'Tesla Motors'],
             'business': ['electric vehicles', 'electric vehicle', 'EV', 'manufacturing', 'energy'],
             'sector': ['Consumer Discretionary']},
    'AAPL': {'aliases': ['Apple Inc', 'Apple Incorporated'],
             'business': ['consumer devices', 'devices', 'services', 'supply chain'],
             'sector': ['Information Technology', 'technology']},
}
LIMITATIONS = [
    'Historical descriptive measures only; not forecasts or guaranteed future risk levels.',
    'Yahoo-reported OHLC with auto_adjust=False; no dividend reinvestment or total-return calculation.',
    'Historical Yahoo data may contain corporate-action normalization or subsequent revisions; not a point-in-time vintage.',
    'Company, sector and business keywords are selection/index metadata, not independently dated investment evidence.',
    'The five-stock universe has technology/growth and survivorship concentration; retrospective evaluation and model pretraining remain limitations.',
]
METHODOLOGY = {
    'return': 'P_end / P_start - 1; first observed session on/after calendar boundary, last on/before cutoff.',
    'horizon_boundaries': 'Cutoff minus 1 or 3 calendar years, or frozen history start; no holiday interpolation.',
    'volatility': 'Sample std (ddof=1) of daily simple close returns over full historical window times sqrt(252).',
    'drawdown': 'Minimum close / cumulative maximum close - 1 over full historical window.',
    'trading_range': 'Minimum daily Low and maximum daily High over full historical window; distinct from close returns.',
    'numeric_storage': 'Unrounded finite float values in JSON; content uses 4-decimal USD and 4-decimal percentages.',
}


def render_content(record: dict) -> str:
    stats = record['historical_statistics']
    returns = stats['price_returns']
    pieces = []
    for label in ['one_year', 'three_year', 'full_window']:
        measure = returns[label]
        pieces.append(f"{label} price return {measure['value'] * 100:.4f}% "
                      f"({measure['actual_start_date']} to {measure['actual_end_date']})"
                      if measure['status'] == 'ok' else f"{label} price return unavailable: {measure['reason']}")
    vol, drawdown, span = stats['annualized_volatility'], stats['maximum_drawdown'], stats['trading_range']
    return (
        f"{record['ticker']} historical observations only, cutoff {CUTOFF}. "
        f"{record['historical_description']} "
        f"Window {vol['actual_start_date']} to {vol['actual_end_date']}: {vol['price_observations']} daily prices. "
        f"Latest historical close USD {stats['latest_close']['value']:.4f} on {stats['latest_close']['date']}. "
        + '; '.join(pieces) + '. '
        f"Full-window annualized sample volatility {vol['value'] * 100:.4f}% "
        f"({vol['return_observations']} simple returns, ddof=1, sqrt(252)). "
        f"Full-window maximum drawdown {drawdown['value'] * 100:.4f}% "
        f"(peak {drawdown['peak_date']}, trough {drawdown['trough_date']}). "
        f"Daily OHLC range: Low USD {span['lowest_daily_low']:.4f} on {span['low_date']}; "
        f"High USD {span['highest_daily_high']:.4f} on {span['high_date']}. "
        f"Price basis: {record['price_basis']} "
        'Descriptive price measures, excluding dividends; no future performance or suitability inference.'
    )


def build_records() -> dict:
    config, _, _ = load_experiment()
    if (tuple(config['tickers']) != ALLOWED_TICKERS or config['history'] !=
            {'start_date': HISTORY_START, 'cutoff_date': CUTOFF}):
        raise ValueError('RAG version requires the original frozen five-stock/window configuration.')
    source = ROOT / 'historical_prices.csv'
    source_hash = sha256_file(source)
    quality = json.loads((ROOT / 'data_quality_report.json').read_text())
    if source_hash != quality['sha256']['historical_prices.csv']:
        raise ValueError('Historical source does not match the delivered price snapshot.')
    data, _ = validate_prices(read_prices_csv(source), config)
    records = []
    for ticker in ALLOWED_TICKERS:
        prices = data.loc[data['ticker'] == ticker].reset_index(drop=True)
        stats = summarize_stock(prices)
        meta = config['stock_metadata'][ticker]
        record = {
            'record_id': f'{VERSION}:{ticker}:{CUTOFF}', 'ticker': ticker,
            'company_name': meta['company'], 'sector': meta['sector'], 'as_of_date': CUTOFF,
            'historical_window': {'requested_start_date': HISTORY_START, 'cutoff_date': CUTOFF,
                                  'actual_start_date': str(prices['date'].iloc[0]),
                                  'actual_end_date': str(prices['date'].iloc[-1]), 'observations': len(prices)},
            'source': config['download']['provider'], 'source_file': 'historical_prices.csv',
            'source_sha256': source_hash, 'config_sha256': sha256_file(ROOT / 'experiment_config.json'),
            'price_basis': config['price_basis'],
            'keywords': {'ticker': [ticker], 'company': [meta['company']], **deepcopy(LEXICON[ticker])},
            'keyword_provenance': 'Frozen experiment selection labels plus lexical aliases, not dated investment evidence.',
            'historical_description': f"Selection metadata only, not independently dated investment evidence: {meta['company']}; sector {meta['sector']}. No company-performance narrative supplied.",
            'historical_statistics': stats, 'methodology': deepcopy(METHODOLOGY),
            'evidence_dates': sorted({stats['latest_close']['date'],
                *(m['actual_start_date'] for m in stats['price_returns'].values() if m['status'] == 'ok'),
                *(m['actual_end_date'] for m in stats['price_returns'].values() if m['status'] == 'ok'),
                stats['maximum_drawdown']['peak_date'], stats['maximum_drawdown']['trough_date'],
                stats['trading_range']['low_date'], stats['trading_range']['high_date']}),
            'limitations': list(LIMITATIONS),
        }
        record['content'] = render_content(record)
        records.append(record)
    return {'schema_version': 1, 'version': VERSION, 'as_of_date': CUTOFF, 'records': records}


def serialize_records(document: dict) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')


def write_records(output: Path = RECORDS_PATH) -> dict:
    output = Path(output).resolve()
    if output == (ROOT / 'historical_prices.csv').resolve() or output.suffix != '.json':
        raise ValueError('Output must be a separate RAG JSON file.')
    # Avoid allowing the generation CLI to overwrite any existing unrelated artifact.
    if output.exists() and output != RECORDS_PATH.resolve():
        raise FileExistsError('Refusing to overwrite an existing non-default artifact.')
    manifest_path = MANIFEST_PATH if output == RECORDS_PATH.resolve() else output.with_name(output.stem + '_manifest.json')
    if manifest_path.exists() and manifest_path != MANIFEST_PATH:
        raise FileExistsError('Refusing to overwrite an unrelated manifest.')
    document = build_records()
    raw = serialize_records(document)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(raw)
    manifest = {'version': VERSION, 'records_file': output.name, 'records_sha256': hashlib.sha256(raw).hexdigest(),
                'record_count': len(document['records']), 'source_sha256': document['records'][0]['source_sha256'],
                'config_sha256': document['records'][0]['config_sha256'],
                'methodology': METHODOLOGY}
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=RECORDS_PATH)
    args = parser.parse_args()
    print(json.dumps(write_records(args.output), indent=2))
