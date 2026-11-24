from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)


class Conditions(StrictSchema):
    budget_usd: float = Field(gt=0, le=1_000_000_000)
    risk_preference: Literal['low', 'medium', 'high']
    investment_horizon_months: int = Field(gt=0, le=1200)
    max_single_stock_weight: float = Field(gt=0, le=1)
    allowed_tickers: list[str] = Field(min_length=5, max_length=5)


class RecommendRequest(StrictSchema):
    profile_id: Literal['P1', 'P2', 'P3'] | None = None
    conditions: Conditions | None = None

    @model_validator(mode='after')
    def exactly_one_source(self) -> 'RecommendRequest':
        if (self.profile_id is None) == (self.conditions is None):
            raise ValueError('Provide exactly one of profile_id or conditions')
        return self


class Allocation(StrictSchema):
    ticker: str = Field(min_length=1)
    amount_usd: float = Field(ge=0)
    allocation_percentage: float = Field(ge=0, le=100)
    reason: str = Field(min_length=1)


class Portfolio(StrictSchema):
    recommended_stocks: list[Allocation] = Field(max_length=5)
    remaining_cash_usd: float = Field(ge=0)
    basic_purchase_steps: list[str] = Field(min_length=1)


class RecommendationResult(StrictSchema):
    run_id: str
    mode: Literal['mock', 'live']
    baseline_version: str
    model_requested: str
    model_returned: str
    profile_id: str | None
    conditions: Conditions
    raw_response: str
    recommendation: Portfolio | None
    issues: list[str]
    usage: dict | None
    estimated_cost_usd: float | None
