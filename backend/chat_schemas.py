"""Conversational demo contracts, deliberately separate from baseline schemas."""
from typing import Literal
from uuid import UUID
from pydantic import Field, field_validator
from backend.schemas import StrictSchema


class SessionCreate(StrictSchema):
    # null starts a separate custom scenario with missing preferences, not a new fixed profile.
    profile_id: Literal['P1', 'P2', 'P3'] | None = 'P1'
    variant: Literal['baseline', 'advanced'] = 'baseline'


class ChatRequest(StrictSchema):
    session_id: str
    request_id: str
    message: str = Field(min_length=1, max_length=2000)
    profile_id: Literal['P1', 'P2', 'P3'] | None = None
    variant: Literal['baseline', 'advanced'] | None = None
    expected_revision: int | None = Field(default=None, ge=0)

    @field_validator('session_id', 'request_id')
    @classmethod
    def uuid_string(cls, value: str) -> str:
        return str(UUID(value))

    @field_validator('message')
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('Message must not be blank')
        return value.strip()


class ChatStock(StrictSchema):
    ticker: str = Field(min_length=1, max_length=8)
    amount_usd: float = Field(ge=0)
    allocation_percentage: float = Field(ge=0, le=100)
    investment_reason: str = Field(min_length=1, max_length=1000)
    key_risks: list[str] = Field(min_length=1, max_length=5)


class ChatPortfolio(StrictSchema):
    stocks: list[ChatStock] = Field(max_length=5)
    remaining_cash: float = Field(ge=0)


class ChatModelReply(StrictSchema):
    assistant_message: str = Field(min_length=1, max_length=6000)
    portfolio: ChatPortfolio | None


class HistoricalAnalysisPlan(StrictSchema):
    operation: Literal['answer', 'year_trend', 'daily_close', 'following_closes', 'period_report']
    ticker: Literal['MSFT', 'AMZN', 'JPM', 'TSLA', 'AAPL'] | None
    year: int | None = Field(ge=2000, le=2100)
    date: str | None = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    end_date: str | None = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    interval: Literal['daily', 'weekly', 'monthly', 'quarterly', 'yearly'] | None
    sessions: int | None = Field(ge=1, le=20)


class PortfolioReview(StrictSchema):
    approved: bool
    findings: list[str]
