# Stock Selection and Experiment Design

## Selection objective and process

This experiment fixes MSFT, AMZN, JPM, TSLA, and AAPL as the five-stock candidate universe. The Stock Investment Assistant will use the same historical information to generate suggestions for fictional users with different budgets, risk preferences, investment horizons, and maximum allocations per stock.

An initial proposal covered five sectors. The user requested replacing Johnson & Johnson (JNJ) and Exxon Mobil (XOM) with Tesla and Apple, producing the final universe. Selection reflects the requested research scope, differences in business models, long listing histories, and daily price availability. First-quarter 2025 return rankings were not used as selection criteria.

## Rationale for each stock

| Stock | Business characteristics and experimental value | Risks to retain in the analysis |
|---|---|---|
| MSFT - Microsoft | Enterprise software, subscriptions, and cloud services provide an enterprise-focused technology example. It offers a comparison with consumer devices and business context for AI spending and earnings expectations. | Valuation, cloud competition, regulation, and capital spending can affect performance. Large size does not imply stable returns. |
| AMZN - Amazon | E-commerce, logistics, and AWS introduce consumer demand, fulfillment costs, and cloud activity with different drivers. This adds a business mix beyond software and devices. | Consumption cycles, margins, capital spending, and regulation matter. Cloud exposure overlaps with MSFT, so it is not an independent source of diversification. |
| JPM - JPMorgan Chase | Banking adds interest-rate, credit, deposit, lending, and capital-market exposure, giving the universe a clear financial-business example. | Credit losses, recession, changing rates, and regulation can cause substantial drawdowns. |
| TSLA - Tesla | Electric vehicles and energy businesses introduce production, pricing competition, and growth-expectation sensitivity. This helps test whether later recommendations respect user risk preferences and allocation limits. | Competition, demand, execution, and changing valuation expectations matter. TSLA is not assumed to have the highest risk or return; quantitative judgments must use only the historical window. |
| AAPL - Apple | Consumer devices and the services ecosystem introduce product cycles, customer retention, supply chains, and consumer demand, contrasting with Microsoft's enterprise focus. | Product cycles, supply chains, regional demand, and regulation matter. AAPL and MSFT share the Information Technology sector and may be strongly correlated. |

These descriptions explain selection; they are not evidence that a particular news item or financial statement was available on 2024-12-31. Any company facts, news, financial statements, or valuation inputs used by B must be demonstrably public before the historical cutoff.

## Fit with the assignment

1. All five companies were listed before 2020, allowing a shared historical window rather than unequal histories caused by listing dates. Each was checked against 1,258 expected sessions, with no missing sessions.
2. USD prices, daily fields, and ordinary US equity sessions can be standardized, simplifying CSV and SQLite delivery and avoiding currency conversion and cross-market calendars.
3. Enterprise software, consumer devices, e-commerce and cloud, banking, and electric vehicles offer explainable business differences for comparing recommendations across three profiles.
4. Five stocks keep manual inspection manageable and allow B to compare recommendation workflows under the same universe and historical conditions.

These reasons establish feasibility. They do not establish that the stocks will rise or form an optimal portfolio.

## Limitations of the universe

- **Only three sectors.** Under GICS, MSFT/AAPL are Information Technology, AMZN/TSLA are Consumer Discretionary, and JPM is Financials. This must not be described as a five-sector diversified portfolio.
- **Technology and growth concentration.** Cloud activity, consumer technology, and growth expectations may expose several stocks to the same interest-rate and sentiment changes. Position caps limit individual exposure but do not remove common risks.
- **Selection and survivorship bias.** The user chose well-known current companies; failed or delisted companies are absent. Results cannot establish applicability across the entire market.
- **No defensive asset classes.** The universe excludes bonds and similar assets. Later recommendations must address low-risk preferences carefully; permitting cash does not itself implement a low-risk strategy.

## Reasons for the windows and profiles

The historical window, 2020-01-01 through 2024-12-31, provides five years of daily observations across different market and economic conditions. The next complete calendar quarter, 2025-01-01 through 2025-03-31, is the test window, making the information/evaluation boundary explicit. A downloaded only historical-window prices and did not calculate test-period returns.

P1/P2/P3 use budgets of USD 10,000/25,000/50,000, low/medium/high risk preferences, horizons of 12/36/60 months, and single-stock caps of 20%/30%/40%. These scenarios are easy to interpret, but several inputs change together. Differences in recommendations therefore cannot be attributed to one variable alone. To isolate risk preference, B should create a separate controlled experiment that changes only that preference.

All allocation weights use the initial budget as the denominator, and cash is allowed. The three-month test window is a common comparison period; it cannot establish suitability over 12, 36, or 60 months.

## Retrospective and prospective claims

Parameters were frozen on 2026-11-13 (Asia/Shanghai). Although this project did not inspect the test period, that period had already occurred. This is a retrospective holdout experiment, not a prospective investment experiment genuinely locked before 2025.

Yahoo's current historical OHLC may include split normalization and later corrections. It is not a point-in-time archive preserved exactly as observed on each historical date. Configuration hashes, download boundaries, and query checks help control the price window; they do not replace historical information versioning. A later GPT-4o model may also know test-period events from training. Date restrictions in a prompt do not establish a prospective evaluation free of future knowledge.

These limitations do not prevent completion of the data-preparation assignment, but they must remain in later reporting to avoid overstating the conclusions.
