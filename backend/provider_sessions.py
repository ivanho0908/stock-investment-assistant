"""Bind a conversation to provider/model/mode without changing frozen Chat logic."""
from backend.conversations import SessionError
from backend.interactive_profiles import STARTING_CONDITIONS
from backend.settings import MODEL


class ProviderContextChanged(SessionError):
    def __init__(self):
        super().__init__('Provider, model or mode changed. Start a new conversation to keep contexts separate.', 409)


class ProfileConditionsChanged(SessionError):
    def __init__(self):
        super().__init__('This profile now uses a $10,000 budget and 12-month horizon.', 409)


def identity(client) -> dict:
    return {'provider':getattr(client,'provider','openai'),'model':getattr(client,'model',MODEL),'mode':client.mode}


class ProviderScopedStore:
    def __init__(self,store,client, *, interactive=False):
        self.store=store
        self.context=identity(client)
        self.interactive=interactive

    def locked(self,session_id):return self.store.locked(session_id)

    def read_unlocked(self,session_id):
        state=self.store.read_unlocked(session_id)
        if self.interactive and state['profile_id'] and any(
            (state.get('conditions') or {}).get(key) != value for key, value in STARTING_CONDITIONS.items()
        ):
            raise ProfileConditionsChanged()
        old=state.get('provider_context')
        if old is None and state['messages']:
            # Every legacy session predates OpenRouter; never import that context silently.
            last=next((m for m in reversed(state['messages']) if m['role']=='assistant'),{})
            old={'provider':'openai','model':MODEL,'mode':last.get('mode','mock')}
        if old is not None and old!=self.context:
            raise ProviderContextChanged()
        state['provider_context']=self.context
        return state

    def save(self,state):return self.store.save(state)
