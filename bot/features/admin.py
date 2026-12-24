"""AI models, in /setup: which ones the chatbot and the site use. The AI is the whole site's, so it's
only in the home server, for whoever can manage it (the backend checks both).
"""
import club_embeds
import llm
from .shared import SITE_NAME, api, is_home_guild
from . import menu

HOME_ONLY_MSG = f"The AI models are the whole site's. They're changed from the {SITE_NAME} server."
SLOTS = {'primary': 'Primary', 'fallback': 'Fallback'}


def _theirs(m):
    if not is_home_guild(m.interaction.guild_id):
        raise menu.Sorry(HOME_ONLY_MSG)
    if not m.manages:
        raise menu.Sorry('Only someone who can manage this server can see this.')


def _list(slot, s):
    """The models Groq offers, best first; pinning one, or leaving it to the site."""
    now, offered = s['overrides'][slot] or 'auto', s['available'][:22]
    options = [('Automatic', 'auto', 'The best one that answers a test call')] + ([('None', 'none', 'No second try when the first is busy')] if slot == 'fallback' else [])
    options += [(m, m) for m in offered]
    if now not in [o[1] for o in options]:
        options.append((now, now, 'Pinned, and Groq doesn\'t offer it right now' if now not in s['available'] else None))
    return menu.pick(f'{SLOTS[slot]} model', options, menu.to('ai-set', slot=slot, model=menu.PICK), chosen=now)


@menu.screen('ai', parent='setup', slow=True)
async def models(m):
    _theirs(m)
    s = await llm.status()
    return menu.Card(club_embeds.models_embed(s), [_list('primary', s), _list('fallback', s)])


@menu.action('ai-set', slow=True)
async def set_model(m, slot, model):
    """Pin one, or 'auto' to let the site choose; 'none' turns the fallback off."""
    _theirs(m)
    offered = (await llm.status())['available']
    if slot not in SLOTS or model not in {'auto', *offered, *(['none'] if slot == 'fallback' else [])}:
        raise menu.Sorry("Groq doesn't offer that one right now. Pick another.")
    value = '' if model == 'auto' else model
    await api.post('/api/internal/settings', {'key': f'llm_{slot}', 'value': value, 'guild_id': str(m.interaction.guild_id), 'can_manage': m.manages})
    now = (await llm.refresh(f'set by {m.name}'))[slot]
    m.say(f"`{value}` didn't answer a test call, so it's `{now or 'none'}` for now." if value and value != 'none' and now != value
          else f"{SLOTS[slot]}: `{now or 'none'}`.")
    return 'ai'
