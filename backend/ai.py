"""The site's shared AI (R6a): one place that talks to the model provider, used
by the site (poll drafts, …) and by the bot's @-mention chatbot (through
/api/internal/ai/*). Moved here from bot/llm.py so every feature shares the
same model choice, fallbacks and rate-limit handling.

Uses Groq (free tier, OpenAI-shaped API); this is the only module that knows
the provider. Groq retires hosted models every few months — sometimes a whole
family at once — so models are chosen from Groq's live catalogue instead of
being hard-coded:

  * refresh() lists Groq's models (free, no tokens), keeps text-chat models and
    ranks them by MODEL_PREFERENCE. It runs in the background — when a server
    process starts with no choice made yet, and once a day — and immediately
    when a model turns out to be retired. A request never waits for it unless
    no model has ever been chosen (and none is pinned).
  * Primary and fallback come from different model families, so one retirement
    wave can't take out both.
  * A model is test-called before it's adopted. Reasoning models that spend
    the whole reply budget "thinking" get reasoning turned down; anything that
    still returns nothing is skipped.
  * Precedence: an override from Discord (AI models, in /setup; saved as a setting), then the GROQ_MODEL /
    GROQ_FALLBACK_MODEL env pins, then the ranking — each only while Groq
    still serves it. A fallback pinned to "none" disables the fallback.
  * configure(on_switch=…) is told whenever the choice changes, so the owner
    hears about it.

chat() answers from what the model already knows. search() can look things up
on the web first, with the search Groq builds into some models (SEARCH_MODELS),
and hands back the pages it read so a caller can check the answer against them.
Any feature can use it once it's in SEARCHES_PER_DAY: one search costs as much
as dozens of chat replies, and every feature shares the same daily tokens.
look() reads a picture, with a model that takes them (PICTURES_PER_DAY).

The choice is shared by every server process (configure(load_shared=…,
save_shared=…), a setting in the database): a process re-reads it every
SHARED_RELOAD_SEC, so a check or a change from Discord in one reaches the others,
and only one process checks at a time (claim_check). Calls are thread-safe.
"""

import os
import re
import threading
import time
from typing import NamedTuple

ENV_PRIMARY = os.environ.get('GROQ_MODEL', '').strip()
ENV_FALLBACK = os.environ.get('GROQ_FALLBACK_MODEL', '').strip()

# Model families in order of preference (regex on the model id). Models from an
# unknown future family rank after these, largest context window first.
MODEL_PREFERENCE = [
    ('qwen', r'qwen'),
    ('gpt-oss', r'gpt-oss-120b'),
    ('llama', r'llama'),
    ('gpt-oss', r'gpt-oss'),
    ('kimi', r'kimi'),
    ('deepseek', r'deepseek'),
    ('mistral', r'mistral|mixtral'),
    ('gemma', r'gemma'),
]
# Text-in/text-out models that aren't chat models (moderation, classifiers).
_NOT_CHAT = re.compile(r'guard|whisper|tts|orpheus|playai', re.I)
# The models Groq gives its built-in web search to, best first.
SEARCH_MODELS = [r'gpt-oss-120b', r'gpt-oss']
SEARCH_TOOL = {'type': 'browser_search'}
SEARCH_TIMEOUT = 50           # seconds: it opens a few pages before it answers
SEARCHES_PER_DAY = {'polls': 20}        # which features may search the web, and how often (UTC days)
PICTURES_PER_DAY = {'photos': 40, 'older photos': 20}       # …and may have pictures read (Groq's free plan: 100 requests a day to the one model that can, and the chatbot uses it too)
PICTURE_MODELS = [r'qwen3\.\d', r'llama-4']     # the models that take pictures, best first; any other that says it does comes after
MIN_CONTEXT = 8192            # the chatbot's system prompt alone is ~2k tokens
REFRESH_EVERY_SEC = 24 * 3600
SHARED_RELOAD_SEC = 30        # how often a process re-reads the shared choice
BACKGROUND = True             # checks run on their own thread (tests run them inline)

# gpt-oss models spend hidden reasoning tokens before answering; at short reply
# caps, default reasoning returns an empty reply.
_LOW_REASONING_PREFIXES = ('openai/gpt-oss',)
_LOW_REASONING = {'extra_body': {'reasoning_effort': 'low'}}
_MODEL_GONE_CODES = ('model_not_found', 'model_decommissioned')

# A test prompt shaped like the chatbot's (persona + a casual ask), short reply
# cap: it exposes reasoning models that return nothing.
PROBE_MESSAGES = [
    {'role': 'system', 'content': "You're CinemaBot, a movie-obsessed member of a film club's Discord. "
                                  'Reply in one or two short, casual sentences.'},
    {'role': 'user', 'content': 'what should i see this weekend?'},
]

_client = None
_lock = threading.RLock()
_checking = threading.Lock()  # one background check at a time in this process
# checked_at / loaded_at: wall-clock seconds (shared between processes)
_state = {'primary': None, 'fallback': None, 'how': {}, 'available': [], 'sees': None, 'checked_at': 0.0, 'loaded_at': 0.0}
_extras = {}      # per-model request settings learned while probing
_config = {'on_switch': None, 'load_overrides': None, 'load_shared': None, 'save_shared': None, 'claim_check': None,
           'in_context': None, 'spend_search': None}


class RateLimited(Exception):
    """Groq returned 429 — the free tier's per-day (or per-minute) token cap is
    spent. Carries retry_after_sec (best-effort) so callers can say when it'll
    be back instead of a generic error."""
    def __init__(self, retry_after_sec=None, message=''):
        super().__init__(message or 'rate limited')
        self.retry_after_sec = retry_after_sec


class Unavailable(Exception):
    """No model could answer (no API key, Groq down, nothing usable)."""


class Unreadable(Unavailable):
    """The models are there, and turned this picture down."""


class Found(NamedTuple):
    """search()'s answer, and the pages it read to get there: [{url, text}]."""
    text: str
    pages: list


def _get_client():
    global _client
    if _client is None:
        from groq import Groq
        if not os.environ.get('GROQ_API_KEY'):
            raise Unavailable('GROQ_API_KEY is not set')
        # A slow Groq shouldn't outlast the bot's patience: 20 s a call, one retry.
        _client = Groq(timeout=20.0, max_retries=1)
    return _client


def configure(on_switch=None, load_overrides=None, load_shared=None, save_shared=None, claim_check=None,
              in_context=None, spend_search=None):
    """on_switch(message): told whenever the model choice changes.
    load_overrides(): {'primary': str, 'fallback': str} saved by AI models in /setup.
    load_shared() / save_shared(dict): the choice every server process uses.
    claim_check(): True if this process may run the background check now.
    in_context(fn): fn wrapped to run on another thread (the app's context).
    spend_search(feature, limit): count one web search today; False when `limit` are used up."""
    for key, fn in (('on_switch', on_switch), ('load_overrides', load_overrides), ('load_shared', load_shared),
                    ('save_shared', save_shared), ('claim_check', claim_check), ('in_context', in_context),
                    ('spend_search', spend_search)):
        if fn:
            _config[key] = fn


def _overrides():
    try:
        o = (_config['load_overrides'] or (lambda: {}))() or {}
    except Exception as e:
        print(f'ai: loading overrides failed: {e}')
        o = {}
    return {'primary': (o.get('primary') or '').strip(), 'fallback': (o.get('fallback') or '').strip()}


def family(model_id):
    for name, rx in MODEL_PREFERENCE:
        if re.search(rx, model_id or '', re.I):
            return name
    return (model_id or '').split('/')[0]


def _usable(m):
    return (getattr(m, 'active', True) is not False
            and 'text' in (getattr(m, 'input_modalities', None) or ['text'])
            and 'text' in (getattr(m, 'output_modalities', None) or ['text'])
            and (getattr(m, 'context_window', 0) or 0) >= MIN_CONTEXT
            and not _NOT_CHAT.search(m.id))


def _seeing(listing):
    return [m.id for m in listing.data if _usable(m) and 'image' in (getattr(m, 'input_modalities', None) or ())]


def _rank(m):
    rank = next((i for i, (_, rx) in enumerate(MODEL_PREFERENCE) if re.search(rx, m.id, re.I)),
                len(MODEL_PREFERENCE))
    return rank, -(getattr(m, 'context_window', 0) or 0), m.id


def _retry_after_from(err):
    """Seconds to wait from a Groq 429: the Retry-After header, else the
    '...try again in 11m12.192s' hint in the message."""
    try:
        ra = err.response.headers.get('retry-after')
        if ra:
            return float(ra)
    except Exception:
        pass
    m = re.search(r'try again in (?:(\d+)m)?([\d.]+)s', str(err))
    if m:
        return (int(m.group(1) or 0) * 60) + float(m.group(2))
    return None


def _model_gone(err):
    return any(code in str(err) for code in _MODEL_GONE_CODES)


def _complete(model, messages, max_tokens, extra=None, json_mode=False, within=None, temperature=None):
    if extra is None:
        extra = _extras.get(model, _LOW_REASONING if model.startswith(_LOW_REASONING_PREFIXES) else {})
    kwargs = dict(extra)
    if temperature is not None:
        kwargs['temperature'] = min(max(float(temperature), 0), 2)
    if json_mode:
        kwargs['response_format'] = {'type': 'json_object'}
    client = _get_client().with_options(timeout=within, max_retries=0) if within else _get_client()
    resp = client.chat.completions.create(model=model, max_tokens=max_tokens, messages=messages, **kwargs)
    return (resp.choices[0].message.content or '').strip()


def _probe(model):
    """Adopt a model only if it actually answers; if it returns nothing (all
    reasoning), retry once with reasoning turned down."""
    attempts = [_LOW_REASONING] if model.startswith(_LOW_REASONING_PREFIXES) else [{}, _LOW_REASONING]
    for extra in attempts:
        try:
            text = _complete(model, PROBE_MESSAGES, 150, extra)
        except Exception as e:
            print(f'ai: probe of {model} failed: {e}')
            return False
        if text:
            _extras[model] = extra
            return True
    print(f'ai: {model} returned no text — skipping it')
    return False


def _choose(pins, ranked, available, notes, exclude=()):
    """First pinned model that's still served and answers, else the best-ranked."""
    for model, how in pins:
        if not model or model in exclude:
            continue
        if model not in available:
            notes.append(f'the {how} model `{model}` is no longer served by Groq')
            continue
        if _probe(model):
            return model, how
        notes.append(f'the {how} model `{model}` gave no reply in a test call')
    for model in ranked:
        if model not in exclude and _probe(model):
            return model, 'auto'
    return None, None


def refresh(reason='scheduled'):
    """Re-select primary + fallback from Groq's current catalogue."""
    with _lock:
        old = (_state['primary'], _state['fallback'])
        overrides = _overrides()
        try:
            listing = _get_client().models.list()
        except Exception as e:
            print(f'ai: listing Groq models failed: {e}')
            _state['checked_at'] = time.time()
            if not _state['primary']:    # Groq unreachable on first run: trust the pins
                _use_pins(overrides)
            return status()

        available = [m.id for m in sorted(filter(_usable, listing.data), key=_rank)]
        notes = []
        primary, how_p = _choose([(overrides['primary'], 'override'), (ENV_PRIMARY, 'env')], available, available, notes)
        fallback = how_f = None
        disabled = (overrides['fallback'] or ENV_FALLBACK) == 'none'
        if primary and not disabled:
            other_family = [m for m in available if family(m) != family(primary)]
            same_family = [m for m in available if family(m) == family(primary)]
            fallback, how_f = _choose([(overrides['fallback'], 'override'), (ENV_FALLBACK, 'env')],
                                      other_family + same_family, available, notes, exclude={primary})

        _state['available'] = available
        _state['sees'] = _seeing(listing)
        _state['checked_at'] = time.time()
        if primary:
            _state.update(primary=primary, fallback=fallback, how={'primary': how_p, 'fallback': how_f})
        new = (_state['primary'], _state['fallback'])
        print(f'ai: refresh ({reason}) → primary={new[0]} fallback={new[1]}')
        _save_shared()

        if _config['on_switch'] and (new != old or notes):
            lines = [f'**AI models** ({reason}): primary `{new[0]}`, fallback `{new[1]}`']
            lines += [f'• Note: {n}.' for n in notes]
            if notes:
                lines.append('`/setup`, then AI models, picks others. Or update the env pins.')
            try:
                _config['on_switch'](new, '\n'.join(lines))
            except Exception as e:
                print(f'ai: on_switch notify failed: {e}')
        return status()


def _use_pins(overrides=None):
    """No choice yet: the override from Discord or the env pin, if there is one."""
    o = overrides or _overrides()
    primary = o['primary'] or ENV_PRIMARY or None
    fallback = o['fallback'] or ENV_FALLBACK or None
    _state.update(primary=primary, fallback=None if fallback == 'none' else fallback,
                  how={'primary': 'pinned', 'fallback': 'pinned' if fallback else None})
    return primary


def _load_shared():
    """Adopt the choice another process (or this one, earlier) saved, if it's newer."""
    _state['loaded_at'] = time.time()
    try:
        got = (_config['load_shared'] or (lambda: None))()
    except Exception as e:
        print(f'ai: loading the shared choice failed: {e}')
        return
    if got and got.get('primary') and got.get('checked_at', 0) >= _state['checked_at']:
        _state.update(primary=got['primary'], fallback=got.get('fallback'), how=got.get('how') or {},
                      available=got.get('available') or [], sees=got.get('sees'), checked_at=got['checked_at'])
        _extras.update(got.get('extras') or {})


def _save_shared():
    try:
        (_config['save_shared'] or (lambda s: None))({
            'primary': _state['primary'], 'fallback': _state['fallback'], 'how': _state['how'],
            'available': _state['available'], 'sees': _state['sees'], 'checked_at': _state['checked_at'], 'extras': dict(_extras)})
        _state['loaded_at'] = time.time()
    except Exception as e:
        print(f'ai: saving the shared choice failed: {e}')


def current():
    """The models to use now. Only waits on Groq when no model was ever chosen
    — not by this process, not by another, and none pinned; otherwise a missing
    or day-old choice is checked in the background."""
    if time.time() - _state['loaded_at'] > SHARED_RELOAD_SEC:
        _load_shared()
    if not _state['primary']:
        if _use_pins():
            check_soon('first use')
        else:
            with _lock:                  # a check already running (prepare) chooses for us: wait for it
                if not _state['primary']:
                    refresh('first use')
    elif time.time() - _state['checked_at'] > REFRESH_EVERY_SEC:
        check_soon('daily check')
    return status()


def check_soon(reason):
    """Re-check the models in the background — one process at a time
    (claim_check), one check at a time in this one."""
    if not _checking.acquire(blocking=False):
        return

    def run():
        try:
            claim = _config['claim_check']
            if claim is None or claim():
                refresh(reason)
        except Exception as e:
            print(f'ai: background check failed: {e}')
        finally:
            _checking.release()
    if BACKGROUND:
        wrap = _config['in_context'] or (lambda fn: fn)
        threading.Thread(target=wrap(run), name='ai-check', daemon=True).start()
    else:
        run()


def prepare():
    """A server process starting: adopt the shared choice, and check it in
    the background if there's none or it's a day old — so the first chat
    never waits."""
    _load_shared()
    if not _state['primary'] or time.time() - _state['checked_at'] > REFRESH_EVERY_SEC:
        if not _state['primary']:
            _use_pins()
        check_soon('first use' if not _state['checked_at'] else 'daily check')


def status():
    return {
        'primary': _state['primary'],
        'fallback': _state['fallback'],
        'how': dict(_state['how']),
        'available': list(_state['available']),
        'overrides': _overrides(),
        'env': {'primary': ENV_PRIMARY, 'fallback': ENV_FALLBACK},
    }


def chat(messages, max_tokens=300, json_mode=False, spare=False, within=None, temperature=None):
    """messages: OpenAI-style [{role, content}] (system first). Uses the primary
    model; on a 429 or a retired model it moves to the fallback (re-selecting
    first when one was retired). `spare`: the fallback first, for small jobs that
    needn't use up the chatbot's (and the photos') day. `within`: how many seconds a model
    has, with no second try, for a job that can do without. `temperature`: lower keeps closer to what it's told. Raises RateLimited when every
    model tried is rate-limited, Unavailable when none can answer."""
    from groq import BadRequestError, NotFoundError, RateLimitError
    current()

    tried, rate_limited = set(), None
    for _ in range(3):
        model = next((m for m in sorted((_state['primary'], _state['fallback']), key=lambda m: spare and m == _state['primary'])
                      if m and m not in tried), None)
        if model is None:
            break
        tried.add(model)
        try:
            return _complete(model, messages, max_tokens, json_mode=json_mode, within=within, temperature=temperature)
        except RateLimitError as e:
            rate_limited = e
            print(f'ai: {model} is rate-limited; trying the other')
        except (NotFoundError, BadRequestError) as e:
            if json_mode and not _model_gone(e):
                # Some models reject JSON mode: one plain retry on the same model.
                try:
                    return _complete(model, messages, max_tokens, within=within, temperature=temperature)
                except Exception:
                    pass
            if not _model_gone(e):
                raise
            print(f'ai: {model} is no longer served; re-selecting models')
            refresh(f'`{model}` was retired')
    if rate_limited:
        raise RateLimited(_retry_after_from(rate_limited), str(rate_limited)) from rate_limited
    raise Unavailable('no Groq chat model is available')


def _search_models():
    """The models that can search the web, best first, from Groq's live list
    (or, before there is one, whichever of ours can)."""
    known = _state['available'] or [m for m in (_state['primary'], _state['fallback']) if m]
    out = []
    for rx in SEARCH_MODELS:
        out += [m for m in known if re.search(rx, m, re.I) and m not in out]
    return out


def _pages(message):
    """The pages a search answer opened, as plain text (Groq numbers the lines
    and wraps them, which would split a name in two)."""
    out = []
    for tool in getattr(message, 'executed_tools', None) or []:
        get = tool.get if isinstance(tool, dict) else lambda k, t=tool: getattr(t, k, None)
        text = get('output') or ''
        if 'open' not in (get('type') or '') or not text:
            continue
        text = re.sub(r'\s+', ' ', re.sub(r'(?m)^L\d+: ?', '', text)).strip()
        url = re.search(r'https?://[^\s\]\u3011]+', text)
        out.append({'url': url.group(0) if url else None, 'text': text})
    return out


def search(feature, messages, max_tokens=4000, need=False, within=SEARCH_TIMEOUT):
    """Like chat(), for a question whose answer may be newer than the model:
    it can look things up on the web first. `feature`: who's asking (one of
    SEARCHES_PER_DAY). Returns Found(text, pages); no pages means it answered
    from memory (`need`: it must look). `within`: seconds to give it. Raises
    RateLimited (the feature's searches for today are used up, or Groq's limit)
    or Unavailable."""
    from groq import APIConnectionError, BadRequestError, NotFoundError, RateLimitError
    until = time.monotonic() + min(within, SEARCH_TIMEOUT)
    limit = SEARCHES_PER_DAY[feature]
    current()
    spend = _config['spend_search']
    if spend and not spend(feature, limit):
        raise RateLimited(86400 - time.time() % 86400, f'{feature} has used its {limit} web searches for today')
    rate_limited = None
    for model in _search_models():
        try:
            # Not tried again by itself: a second go would outlast whoever's waiting.
            resp = _get_client().with_options(max_retries=0).chat.completions.create(
                model=model, max_tokens=max_tokens, messages=messages, tools=[SEARCH_TOOL],
                tool_choice='required' if need else 'auto', timeout=max(5, until - time.monotonic()), **_LOW_REASONING)
            m = resp.choices[0].message
            return Found((m.content or '').strip(), _pages(m))
        except RateLimitError as e:
            rate_limited = e
            if (_retry_after_from(e) or 999) <= 60:      # the best one is back in a moment: worth waiting for
                break
            print(f'ai: {model} is rate-limited for a search; trying the next')
        except (NotFoundError, BadRequestError) as e:
            print(f'ai: {model} could not search: {e}')
        except APIConnectionError as e:                      # took too long, or Groq can't be reached
            raise Unavailable(f'the web search did not answer ({type(e).__name__})') from e
    if rate_limited:
        raise RateLimited(_retry_after_from(rate_limited), str(rate_limited)) from rate_limited
    raise Unavailable('no Groq model with web search is available')


def look(feature, ask, picture, max_tokens=400):
    """What a model reads in a picture (JPEG bytes), as JSON text. `feature`: who's asking (one of
    PICTURES_PER_DAY). Raises RateLimited (today's are used up, or Groq's limit), Unreadable
    (this one never will be) or Unavailable."""
    import base64
    from groq import APIConnectionError, BadRequestError, NotFoundError, RateLimitError
    current()
    if _state['sees'] is None:                               # chosen before we asked which take pictures: ask now
        try:
            _state['sees'] = _seeing(_get_client().models.list())
        except APIConnectionError as e:
            raise Unavailable(f'the picture was not read ({type(e).__name__})') from e
        _save_shared()
    rank = lambda m: next((i for i, rx in enumerate(PICTURE_MODELS) if re.search(rx, m, re.I)), len(PICTURE_MODELS))
    models = sorted(_state['sees'], key=rank)
    if not models:
        raise Unavailable('no Groq model that reads pictures is available')
    limit, spend = PICTURES_PER_DAY[feature], _config['spend_search']
    if spend and not spend(feature, limit):
        raise RateLimited(86400 - time.time() % 86400, f'{feature} has used its {limit} pictures for today')
    messages = [{'role': 'system', 'content': ask}, {'role': 'user', 'content': [
        {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(picture).decode()}}]}]
    refused = False
    for model in models[:2]:
        for extra in ({'extra_body': {'reasoning_effort': 'none'}}, {}):       # (not every model can be told not to think first)
            try:
                return _complete(model, messages, max_tokens, extra, json_mode=True)
            except RateLimitError as e:
                raise RateLimited(_retry_after_from(e), str(e)) from e
            except NotFoundError as e:
                print(f'ai: {model} could not read a picture: {e}')
                break
            except BadRequestError as e:
                print(f'ai: {model} could not read a picture: {e}')
                refused = True
            except APIConnectionError as e:
                raise Unavailable(f'the picture was not read ({type(e).__name__})') from e
    raise (Unreadable if refused else Unavailable)('no Groq model could read the picture')
