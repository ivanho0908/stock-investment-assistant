"""Same-origin frontend and API. This module never reads stock prices."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from dotenv import load_dotenv

from backend.api_client import APIClient, ModelError
from backend.provider_client import from_environment as provider_client
from backend.providers import public_provider_info
from backend.baseline import Baseline, PROMPT_SHA256
from backend.interactive_profiles import interactive_profiles
from backend.portfolio_simulation import router as simulation_router
from backend.schemas import RecommendationResult, RecommendRequest
from backend.settings import MAX_TOKENS, MODEL, ROOT, TEMPERATURE, VERSION, load_parameters


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv(ROOT / '.env', override=False)
    load_parameters()
    yield


app = FastAPI(title='Stock Investment Assistant — Baseline', version=VERSION, lifespan=lifespan)


def get_baseline():
    client = provider_client()
    try:
        if getattr(client,'provider',None)=='poe':
            from backend.poe_services import PoeBaseline
            yield PoeBaseline(client)
        else:
            yield Baseline(client)
    finally:
        client.close()


@app.exception_handler(RequestValidationError)
async def input_error_handler(request, exc: RequestValidationError):
    # Avoid echoing non-finite values or arbitrary submitted content in JSON errors.
    errors = [{key: error[key] for key in ('loc', 'msg', 'type')} for error in exc.errors()]
    return JSONResponse(status_code=422, content={'detail': errors})


@app.get('/health')
def health() -> dict:
    return {'status': 'ok', 'service': 'baseline', 'trading_enabled': False}


@app.get('/stocks')
def stocks() -> dict:
    config, _ = load_parameters()
    return {'currency': config['currency'], 'stocks': [
        {'ticker': ticker, 'company': config['stock_metadata'][ticker]['company'],
         'sector': config['stock_metadata'][ticker]['sector']} for ticker in config['tickers']]}


@app.get('/profiles')
def profiles() -> dict:
    return load_parameters()[1]


@app.get('/api/profiles')
def current_profiles() -> dict:
    return interactive_profiles()


@app.get('/model-info')
def model_info() -> dict:
    load_dotenv(ROOT / '.env', override=False)
    try:
        info = public_provider_info()
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from exc
    if info['provider'] == 'poe' and os.getenv('LLM_MODE', 'mock') == 'live':
        info = {**info, 'endpoint': '/v1/responses', 'experiment_track': 'poe-responses-live',
                'limitations': ['Portfolio JSON is validated by the app. Actual Poe charges are tracked by Poe.']}
    return {**info, 'provider_limitations': info.get('limitations'), 'baseline_version': VERSION, 'prompt_sha256': PROMPT_SHA256,
            'temperature': TEMPERATURE, 'max_completion_tokens': MAX_TOKENS,
            'mode': os.getenv('LLM_MODE', 'mock'),
            'paid_calls_enabled': os.getenv('LLM_MODE', 'mock') == 'live' and (
                info['provider'] == 'poe' or os.getenv('ALLOW_PAID_API_CALLS', '').lower() == 'true'),
            'experiment_type': 'retrospective_holdout',
            'limitations': 'Model pretraining knowledge is not a prospective prediction. No price retrieval.'}


@app.exception_handler(ModelError)
async def model_error_handler(request, exc: ModelError):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=exc.status_code, content={'detail': str(exc)})


@app.post('/recommend', response_model=RecommendationResult)
def recommend(request: RecommendRequest, baseline: Baseline = Depends(get_baseline)) -> RecommendationResult:
    try:
        return baseline.recommend(request)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(503, 'Audit storage is unavailable. Check the server logs directory.') from exc


# Register demo routes before the catch-all static frontend.
from backend.chat_routes import router as chat_router
app.include_router(chat_router)
app.include_router(simulation_router)


@app.get('/baseline.html', include_in_schema=False)
def simulation_redirect():
    return RedirectResponse('/portfolio-simulation.html')


@app.get('/fixed-baseline.html', include_in_schema=False)
def fixed_baseline_page():
    return FileResponse(ROOT / 'frontend' / 'baseline.html')


app.mount('/', StaticFiles(directory=ROOT / 'frontend', html=True), name='frontend')
