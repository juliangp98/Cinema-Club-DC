"""frontend/nginx.conf: what the internet can reach, and what's written down.
(Read from the file: the patterns are tried here as nginx tries them.)"""
import re
from pathlib import Path

CONF = (Path(__file__).resolve().parents[2] / 'frontend' / 'nginx.conf').read_text()


def block(start):
    return CONF[CONF.index(start):].split('\n}', 1)[0]


def test_the_bots_api_is_closed_to_the_internet():
    """The bot asks the backend directly, over Docker's own network."""
    assert re.search(r'location \^~ /api/internal/ \{\s*return 404;\s*\}', CONF)
    compose = (Path(__file__).resolve().parents[2] / 'docker-compose.yml').read_text()
    assert 'BOT_API_BASE=http://backend:5001' in compose


def test_a_shared_link_to_the_home_page_gets_the_site_s_card():
    home = CONF[CONF.index('location = / {'):].split('\n    }', 1)[0]
    assert home.index('/api/og/showtimes/') < home.index('/api/og/site')         # a screening's own card first


def test_an_invite_links_preview_is_the_same_for_every_club():
    link = CONF[CONF.index('location ~ ^/join/'):].split('\n    }', 1)[0]
    assert '$og_bot' in link and '/api/og/join/$1' in link
    robots = (Path(__file__).resolve().parents[2] / 'frontend' / 'public' / 'robots.txt').read_text()
    assert 'Disallow: /join/' in robots


def test_a_link_to_a_poll_has_a_preview():
    sent = CONF[CONF.index('location ~ ^/(polls|challenges|tournaments)/'):].split('\n    }', 1)[0]
    assert '$og_bot' in sent and '/api/og/sent/$1/$2' in sent                   # (and its ?k= goes along: no ? at the end)


def logged(address):
    for anycase, pattern, shown in re.findall(r'"~(\*?)\^(.+?)(?<!\\)" "\$shown(.*?)";', block('map $request_uri $logged_uri')):
        m = re.match(pattern.replace('\\\\', '\\').replace('(?<shown>', '(?P<shown>'), address, re.I if anycase else 0)
        if m:
            return m['shown'] + shown
    return address


def test_nothing_that_opens_an_account_is_logged():
    for address in ('/invite/SECRET', '/api/auth/invite/SECRET', '/auth/verify?token=SECRET', '/signin?next=%2Finvite%2FSECRET',
                    '/signin?next=/invite/SECRET', '/signin?next=%2finvite%2fSECRET', '/api/auth/discord/callback?code=SECRET&state=SECRET', '/api/calendar/SECRET.ics',
                    '/api/calendar/club/SECRET.ics', '/join/SECRET', '/api/join/SECRET', '/api/og/join/SECRET', '/signin?next=%2Fjoin%2FSECRET', '/polls/3?k=SECRET', '/api/way-in?kind=poll&id=3&k=SECRET', '/api/og/sent/polls/3?k=SECRET',
                    '/signin?next=%2Fpolls%2F3%3Fk%3DSECRET', '/api/auth/discord/start?next=%2Fpolls%2F3%3Fk%3DSECRET', '/signin?next=/polls/3?k=SECRET', '/signin?next=/join/SECRET',
                    '/api/auth/discord/start?next=%2Fjoin%2FSECRET'):
        assert 'SECRET' not in logged(address) and logged(address).endswith('...'), address
    for plain in ('/films/12', '/browse?q=heat', '/browse?q=joint', '/api/groups/3/leaderboard?period=month', '/api/groups/film-club/join'):
        assert logged(plain) == plain
    assert re.search(r'^\s*error_log \S+ crit;', CONF, re.M)            # that one can't leave the address out of a failed request


def test_member_pages_stay_out_of_search_results():
    hidden = re.search(r'"~\^/\((.+?)\)" "noindex, nofollow";', CONF).group(1)
    pages = (Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'App.jsx').read_text()
    public = {'', 'discover', 'browse', 'calendar', 'films', 'theatres', 'help', 'privacy', 'about'}
    for path in set(re.findall(r'<Route path="/([^/":*]*)', pages)) - public:
        assert any(re.match(f'^/({hidden})', f'/{path}{end}') for end in ('', '/')), f'/{path} would be indexed: hide it, or list it as public here'
