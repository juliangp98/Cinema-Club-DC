"""What every demo script shares: a database of its own (tests/demo/scratch, never
committed) and every outside service switched off. Import this before the app.

DEMO_DB names another database file. DEMO_TMDB=1 lets it look films up with the TMDB token in
backend/.env.development; nothing else is ever switched on."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SCRATCH = os.path.join(HERE, 'scratch')
DB = os.environ.get('DEMO_DB') or os.path.join(SCRATCH, 'demo.db')
SITE = 'http://localhost:5173'
GROUP, GUILD, TOKEN = 1, '900', 'demo-internal-token'
# Everyone in the demo club: (user id, name, email, role, Discord id, color). Dee and Cam have only ever used the bot.
MEMBERS = {
    'morgan': (4, 'Morgan', 'morgan@example.test', 'admin', 7000, '#dcb15c'),
    'dee': (10, 'Dee', None, 'member', 7003, '#d98ab8'),
    'ana': (11, 'Ana', 'ana@example.test', 'member', 7001, '#5fa392'),
    'ben': (12, 'Ben', 'ben@example.test', 'organizer', 7002, '#8fb3e8'),
    'cam': (13, 'Cam', None, 'member', 7004, '#a58bd0'),
}
U = {who: m[0] for who, m in MEMBERS.items()}
DISCORD = {who: m[4] for who, m in MEMBERS.items()}

os.makedirs(os.path.dirname(DB), exist_ok=True)
os.environ.update({k: '' for k in (
    'SMTP_EMAIL', 'SMTP_PASSWORD', 'DISCORD_BOT_TOKEN', 'DISCORD_CLIENT_ID', 'DISCORD_CLIENT_SECRET', 'VAPID_PUBLIC_KEY',
    'VAPID_PRIVATE_KEY', 'GROQ_API_KEY', 'TMDB_API_KEY', 'TMDB_API_TOKEN', 'OMDB_API_KEY', 'AMC_API_KEY')})
os.environ.update({
    'DATABASE_URL': f'sqlite:///{DB}', 'BACKUP_DIR': os.path.join(os.path.dirname(DB), 'backups'), 'WARM_PUBLIC_CACHE': '0',
    'DEFAULT_GROUP_ID': str(GROUP), 'INTERNAL_API_TOKEN': TOKEN, 'SECRET_KEY': 'demo', 'FRONTEND_URL': SITE})
TMDB = os.environ.get('DEMO_TMDB') == '1'
sys.path[:0] = [os.path.join(ROOT, d) for d in ('backend', 'bot', 'tests', 'tests/bot')]
os.chdir(os.path.join(ROOT, 'backend'))
if TMDB:
    from dotenv import dotenv_values
    os.environ['TMDB_API_TOKEN'] = dotenv_values('.env.development').get('TMDB_API_TOKEN') or ''
else:                                              # the internet isn't there at all, as in the tests
    import offline
    offline.install()
