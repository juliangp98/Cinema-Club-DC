"""The demo (tests/demo) still builds and plays: its scripts run whole, on a database of their own."""
import os
import subprocess
import sys

DEMO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'demo')


def run(script, *args, db):
    env = {**os.environ, 'DEMO_DB': str(db)}
    env.pop('DEMO_TMDB', None)
    r = subprocess.run([sys.executable, os.path.join(DEMO, script), *args], env=env, capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout


def test_the_demo_builds_and_plays(tmp_path):
    db = tmp_path / 'demo.db'
    assert 'members: 5' in run('build.py', db=db)
    link = run('signin.py', 'ana', db=db)
    assert '/auth/verify?token=' in link
    played = run('play.py', 'A', 'H', 'J', 'K', 'L', db=db)    # a challenge across the site and Discord, a poll, the solo games, the records
    assert '✗' not in played and 'checks passed' in played, played
    assert (tmp_path / 'demo.db').exists() and not os.path.exists(os.path.join(DEMO, 'demo.db'))
