"""Independent demo endpoints; controlled baseline routes do not import chat state."""
from fastapi import APIRouter, Depends, HTTPException, Response
from backend.api_client import APIClient
from backend.provider_client import from_environment as provider_client
from backend.provider_sessions import ProfileConditionsChanged, ProviderContextChanged, ProviderScopedStore
from backend.chat import ChatService
from backend.chat_schemas import ChatRequest, SessionCreate
from backend.conversations import ConversationStore, SessionError

def no_cache(response: Response) -> None:
    response.headers['Cache-Control'] = 'no-store'


router=APIRouter(prefix='/api',tags=['Conversational demo'],dependencies=[Depends(no_cache)])


def get_store() -> ConversationStore:
    return ConversationStore()


def get_chat_client():
    client=provider_client()
    try:
        yield client
    finally:
        client.close()


def invoke(action):
    try:
        return action()
    except ProviderContextChanged as exc:
        raise HTTPException(exc.status_code, {'code': 'provider_context_changed', 'message': str(exc)}) from exc
    except ProfileConditionsChanged as exc:
        raise HTTPException(exc.status_code, {'code': 'profile_conditions_changed', 'message': str(exc)}) from exc
    except SessionError as exc:
        raise HTTPException(exc.status_code,str(exc)) from exc
    except OSError as exc:
        raise HTTPException(503,'Conversation or audit storage is unavailable.') from exc


@router.post('/sessions',status_code=201)
def create_session(request: SessionCreate, store: ConversationStore=Depends(get_store)) -> dict:
    return invoke(lambda:store.create(request.profile_id, request.variant, interactive=True))


@router.get('/sessions/{session_id}')
def history(session_id: str, store: ConversationStore=Depends(get_store)) -> dict:
    return invoke(lambda:store.get(session_id))


@router.delete('/sessions/{session_id}',status_code=204)
def clear_session(session_id: str, store: ConversationStore=Depends(get_store)) -> Response:
    invoke(lambda:store.delete(session_id))
    return Response(status_code=204)


@router.post('/chat')
def chat(request: ChatRequest, store: ConversationStore=Depends(get_store),
         client: APIClient=Depends(get_chat_client)) -> dict:
    service=ChatService
    if getattr(client,'provider',None)=='poe':
        from backend.poe_services import PoeChatService
        service=PoeChatService
    return invoke(lambda:service(client,ProviderScopedStore(store,client,interactive=True)).send(request))
