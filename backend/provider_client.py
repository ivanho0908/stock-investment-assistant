"""Explicit provider factory. Legacy frozen OpenAI Client and Baseline stay intact."""
import argparse
import os
from dotenv import load_dotenv
from backend.api_client import APIClient,ModelError
from backend.providers import selected_provider
from backend.settings import ROOT


def from_environment() -> APIClient:
    load_dotenv(ROOT/'.env',override=False)
    try:provider=selected_provider()
    except ValueError as exc:raise ModelError(str(exc),503) from exc
    mode=os.getenv('LLM_MODE','mock')
    if provider=='poe':
        if mode == 'live':
            from backend.poe_responses import PoeResponsesClient
            return PoeResponsesClient()
        from backend.poe_client_v2 import PoeClientV2
        return PoeClientV2(mode)
    if provider=='openrouter':
        from backend.openrouter_client import OpenRouterClient
        return OpenRouterClient(mode)
    return APIClient(mode,max_retries=0)


def main():
    from backend.baseline import Baseline
    from backend.schemas import RecommendRequest
    parser=argparse.ArgumentParser(description='Provider-aware independent Baseline, using existing Prompt')
    parser.add_argument('--confirm-credits-usd',type=float,help='Only after personally checking available credits in the dashboard; no network call')
    parser.add_argument('--profile',choices=['P1','P2','P3'],default='P1')
    args=parser.parse_args()
    if args.confirm_credits_usd is not None:
        from backend.provider_credits import confirm_dashboard_credits
        confirm_dashboard_credits(args.confirm_credits_usd)
        print('Owner dashboard confirmation saved locally; no account or model request sent.')
        return
    client=from_environment()
    try:
        service=Baseline
        if getattr(client,'provider',None)=='poe':
            from backend.poe_services import PoeBaseline
            service=PoeBaseline
        print(service(client).recommend(RecommendRequest(profile_id=args.profile)).model_dump_json(indent=2))
    finally:client.close()


if __name__=='__main__':main()
