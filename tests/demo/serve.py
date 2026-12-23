"""The site's backend on the demo database, port 5001 (the frontend's dev server passes /api to it).

    tests/.venv/bin/python tests/demo/serve.py

Email goes to scratch/mail.txt. Letterboxd isn't asked: any name but "nobody" has the same three films in its diary."""
import os
from datetime import date

import settings

import app as A
import letterboxd
import media
from letterboxd_club import feed

FOLDER = os.path.dirname(settings.DB)


def keep_mail(to, subject, html):
    with open(os.path.join(FOLDER, 'mail.txt'), 'a') as f:
        f.write(f'TO {to}\nSUBJECT {subject}\n{html}\n---\n')
    return True


def diary(name):
    films = (('Moonstruck', 1987, 2039), ('Heat', 1995, 949), ('The Third Man', 1949, 1092))
    return (None, 'not_found') if name == 'nobody' else (
        letterboxd.parse(feed(*({'guid': i, 'title': t, 'year': y, 'tmdb': tmdb, 'rating': '4', 'day': date.today()}
                                for i, (t, y, tmdb) in enumerate(films)))), None)


A.send_email, letterboxd.fetch = keep_mail, diary
os.makedirs(os.path.join(FOLDER, 'media'), exist_ok=True)
media.media_dir = lambda _: os.path.join(FOLDER, 'media')
A.prepare_db()
A.app.run(port=5001, threaded=True)
