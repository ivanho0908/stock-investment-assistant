"""Common starting conditions for interactive portfolio comparisons."""
from backend.settings import load_parameters

STARTING_CONDITIONS = {'budget_usd': 10_000.0, 'investment_horizon_months': 12}


def interactive_profiles() -> dict:
    _, document = load_parameters()
    return {**document, 'profiles': [
        {**profile, **STARTING_CONDITIONS} for profile in document['profiles']
    ]}
