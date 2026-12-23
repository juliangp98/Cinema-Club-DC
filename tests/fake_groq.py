"""A stand-in for Groq's client: a model catalogue, scripted replies, and the
real exception types (so ai.py's handling is exercised as written)."""
import types, httpx
from groq import RateLimitError, NotFoundError, BadRequestError

def _err(cls, status, msg, headers=None):
    req = httpx.Request('POST', 'https://api.groq.com/openai/v1/chat/completions')
    return cls(msg, response=httpx.Response(status, request=req, headers=headers or {}), body={'error': {'message': msg}})

class Fake:
    def __init__(self, models):
        self.models_ = models               # ids, in any order
        self.limited, self.gone, self.empty = set(), set(), set()
        self.calls, self.pages = [], []
        self.sees, self.must_think = set(), False      # models that take pictures; do they refuse to answer without thinking first?
        self.reply = lambda model, messages, kw: f'reply from {model}'
        fake = self
        class Models:
            def list(self):
                return types.SimpleNamespace(data=[types.SimpleNamespace(id=m, context_window=131072, active=True,
                                                                         input_modalities=['text', *(['image'] if m in fake.sees else [])], output_modalities=['text'])
                                                   for m in fake.models_ if m not in fake.gone])
        class Completions:
            def create(self, model, max_tokens, messages, **kw):
                fake.calls.append((model, messages[-1]['content'][:40], kw))
                if model in fake.gone:
                    raise _err(NotFoundError, 404, f'The model `{model}` model_decommissioned')
                if fake.must_think and 'extra_body' in kw:
                    raise _err(BadRequestError, 400, 'reasoning_effort is not supported')
                if model in fake.limited:
                    raise _err(RateLimitError, 429, 'Rate limit reached. Please try again in 11m12.5s.')
                text = '' if model in fake.empty else fake.reply(model, messages, kw)
                # A web search: the pages it opened come back beside the answer (fake.pages: [(url, text)]).
                tools = [types.SimpleNamespace(type='browser.open', output=f'L0: \nL1: URL: {url}\n' + '\n'.join(
                    f'L{i}: {line}' for i, line in enumerate(page.splitlines(), 2))) for url, page in fake.pages] if kw.get('tools') else None
                return types.SimpleNamespace(choices=[types.SimpleNamespace(
                    message=types.SimpleNamespace(content=text, executed_tools=tools))])
        self.models = Models()
        self.with_options = lambda **kw: self
        self.chat = types.SimpleNamespace(completions=Completions())