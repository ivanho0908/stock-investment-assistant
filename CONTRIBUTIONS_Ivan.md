# Project contributions

This record covers my contributions to the DSAI4207 Stock Investment Assistant during this chat. I defined requirements, directed implementation, tested the chatbot and portfolio simulator, prepared the main evaluation sample, and shaped the presentation. I used Codex to assist with implementation, verification, documentation, and slide authoring.

## Research design

- Defined the research question: **Can retrieved evidence, a more detailed prompt, a skill document, and a self-review loop improve GPT-4o’s portfolio recommendations and reliability?**
- Specified two website workflows. Baseline uses its own prompt and can retrieve historical evidence. Advanced adds a detailed prompt, the RAG skill, analysis tools, and a review loop. I asked that the Baseline stay independent of those Advanced additions.
- Standardized the comparison across low, medium, and high risk. I required each fixed profile to start with **$10,000** and a **12-month** investment horizon, with Baseline and Advanced facing the same constraints within each profile.
- Required the main evaluation to use all 12 months of 2025. I reviewed the separate controlled design in which both GPT-4o arms use the same prompt and settings, with three retrieved records supplied only to the treatment arm.

## Product design and testing

- Directed the repository cleanup and asked that the initial reorganization preserve the frontend and backend.
- Specified how the conversational frontend should connect to FastAPI and live Poe GPT-4o. I requested model and risk selection, separate Baseline and Advanced conversations, and chat history that supports follow-up questions.
- Chose MongoDB Atlas for the historical knowledge base and specified evidence access for both chat variants. I requested an Advanced skill document to guide evidence retrieval, interpretation, and attribution.
- Tested and reported concrete chatbot failures, including simulated replies in live use, provider-context errors, invalid response JSON, out-of-universe stocks, incomplete historical answers, and chart replies without charts. My examples covered Tesla date and price follow-ups, weekly movement, multiyear performance, and Apple’s 2024 trend.
- Specified data-driven portfolio construction by risk preference. I tested scenarios such as requesting more Tesla exposure and asked for allocations that explain how the budget, cash, position caps, and historical risk affect the result.
- Requested an Advanced self-review loop so the chatbot checks its allocation and rationale before releasing a result.

## Simulation and evaluation

- Designed the Portfolio Simulation workflow around portfolios saved from either chatbot. I specified unique portfolio IDs, Hong Kong timestamps, user-selected capital and duration, and visualized performance.
- Required a separate local 2025 dataset covering the five project stocks. I specified automatic CSV recording with duplicate-run handling and fields for model variant, risk profile, starting and ending value, profit or loss, maximum drawdown, holding contributions, and allocation details.
- Prepared the **six website simulations** for the main comparison, with three Baseline and three Advanced portfolios across the three risk levels. I requested that earlier dummy results be cleared before collecting the evaluation sample.
- Reviewed the notebook and identified that the saved website simulations were missing from Method 1 and Report Evidence. I requested restoration and execution of the separate controlled design and clarification of why its no-evidence control differs from the website Baseline.
- Directed the reporting of returns, drawdowns, allocation compliance, and evidence citations. I asked to remove the factual-error metric when the experiment had no independent review scores to support it.
- Reviewed the interpretation of the observed results. Advanced had higher returns in two of three website profiles, with a mean paired difference of **+3.91 percentage points**. The controlled RAG arm improved returns in two of three profiles, with a mean paired difference of **−0.74 percentage points**. These are descriptive results from one market year. Allocation checks and record citations do not establish factual accuracy.

## Presentation and reproducibility

- Planned the presentation around background, hypothesis, chatbot capabilities, a live demo, simulation results, evaluation, and conclusion.
- Directed revisions to the deck, including the Baseline versus Advanced prompt comparison and a visual architecture slide showing the browser, FastAPI, MongoDB Atlas, Poe GPT-4o, and the Advanced review loop.
- Selected the live demo sequence: a matched portfolio request, a Tesla follow-up, and Apple analysis with a chart. I requested a clear conclusion and a final Thank You slide.
- Requested a PDF of the evaluation results for presentation tools and a README covering dependencies, data acquisition, API access, experiment setup, and offline reproduction.

## Implementation attribution

I led the research and product decisions, supplied test cases, manually prepared the six website simulations, and reviewed the outputs. Codex assisted with repository edits, backend and frontend integration, prompt and skill changes, regression tests, notebook reconstruction, the six live controlled Poe runs, the PDF, the slides, and the README. The website simulation results and controlled Poe replies are stored separately.

## Project artifacts

- [README](README.md)
- [Advanced prompt](prompts/advanced_prompt.txt) and [RAG skill](prompts/advanced_rag/SKILL.md)
- [Evaluation notebook](evaluation_results/baseline_vs_advanced.ipynb)
- [Website simulation results](evaluation_results/simulation_results.csv)
- [Evaluation results PDF](evaluation_results/evaluation_results_2025.pdf)
