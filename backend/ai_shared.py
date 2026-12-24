"""The AI for this server (ai.py owns the model choice): the overrides from Discord, the choice the server
processes share, telling the owner when it changes, and each feature's web searches for the day.
The site's poll drafts and the bot's chatbot (/api/internal/ai/chat) both come through `_ai()`."""
import json as _json
import hashlib
import os
import time

from app import _utcnow_naive, ActivityEvent, app, BotSetting, db


def _ai_overrides():
    rows = {r.key: r.value for r in BotSetting.query.filter(BotSetting.key.in_(('llm_primary', 'llm_fallback')))}
    return {'primary': rows.get('llm_primary', ''), 'fallback': rows.get('llm_fallback', '')}


def _ai_switched(choice, message):
    """Each server process refreshes on its own; tell the owner once per change."""
    import json
    key = '|'.join(str(x) for x in choice) + '|' + hashlib.sha256(
        '\n'.join(l for l in message.split('\n') if l.startswith('• Note')).encode()).hexdigest()[:12]
    row = db.session.get(BotSetting, 'ai_choice')
    if row and row.value == key:
        return
    row = row or BotSetting(key='ai_choice')
    row.value = key
    db.session.add(row)
    db.session.add(ActivityEvent(kind='llm_switch', payload_json=json.dumps({'message': message})))
    db.session.commit()


# The model choice is shared by the server processes (ai.py): a setting each
# re-reads, and a lease so only one checks Groq at a time. Their own
# connections, so they never commit (or wait on) a request's work.
AI_CHECK_LEASE = 10 * 60


def _ai_load_shared():
    with db.engine.connect() as conn:
        value = conn.execute(db.text("SELECT value FROM bot_setting WHERE key = 'ai_models'")).scalar()
    return _json.loads(value) if value else None


def _ai_save_shared(state):
    with db.engine.begin() as conn:
        conn.execute(db.text("INSERT OR REPLACE INTO bot_setting (key, value) VALUES ('ai_models', :v)"),
                     {'v': _json.dumps(state)})


def _ai_claim_check():
    return claim('ai_check_at', AI_CHECK_LEASE)


def claim(key, seconds):
    """Whether a job is this process's to do now: only one gets it, and nobody again for that many seconds."""
    now = time.time()
    with db.engine.begin() as conn:
        conn.execute(db.text("INSERT OR IGNORE INTO bot_setting (key, value) VALUES (:k, '0')"), {'k': key})
        took = conn.execute(db.text('UPDATE bot_setting SET value = :now WHERE key = :k AND CAST(value AS REAL) < :cut'),
                            {'k': key, 'now': str(now), 'cut': now - seconds})
    return took.rowcount == 1


def _ai_spend_search(feature, limit):
    """Count one of a feature's web searches for today (UTC), or False when they're used up."""
    return spend_today(f'ai_searches_{feature}', limit)


def spend_today(key, limit):
    """Count one of something there's `limit` of a day (UTC) for all the server processes, or False when they're used up."""
    today = _utcnow_naive().date().isoformat()
    with db.engine.begin() as conn:
        conn.execute(db.text("INSERT OR IGNORE INTO bot_setting (key, value) VALUES (:k, '')"), {'k': key})
        day, _, used = (conn.execute(db.text("SELECT value FROM bot_setting WHERE key = :k"), {'k': key}).scalar() or '').partition(' ')
        used = int(used) if day == today and used.isdigit() else 0
        if used >= limit:
            return False
        conn.execute(db.text("UPDATE bot_setting SET value = :v WHERE key = :k"), {'k': key, 'v': f'{today} {used + 1}'})
    return True


def _ai_in_context(fn):
    def run():
        with app.app_context():
            fn()
    return run


def _ai():
    import ai
    ai.configure(on_switch=_ai_switched, load_overrides=_ai_overrides, load_shared=_ai_load_shared,
                 save_shared=_ai_save_shared, claim_check=_ai_claim_check, in_context=_ai_in_context,
                 spend_search=_ai_spend_search)
    return ai


def start_ai_check():
    """A server process starting: adopt the shared model choice, or check
    Groq in the background, so the first chat never waits on it."""
    import threading

    def run():
        time.sleep(5)
        try:
            with app.app_context():
                if os.environ.get('GROQ_API_KEY'):
                    _ai().prepare()
        except Exception as e:
            print(f'ai: start-up check failed: {e}')
    threading.Thread(target=run, name='ai-prepare', daemon=True).start()
