"""Local 2025 holdout prices, independent of the model's historical knowledge base."""
from scripts.validation import ROOT, load_experiment, read_prices_csv, validate_prices

START = '2025-01-01'
END = '2025-12-31'
END_EXCLUSIVE = '2026-01-01'
PRICE_FILE = ROOT / 'data' / 'simulation_prices_2025.csv'


def validate_simulation_prices(frame):
    config, _, _ = load_experiment()
    return validate_prices(frame, {**config, 'history': {'start_date': START, 'cutoff_date': END}})


def load_simulation_prices(path=PRICE_FILE):
    return validate_simulation_prices(read_prices_csv(path))[0]
