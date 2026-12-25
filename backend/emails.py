"""Sending email: one message through Gmail, the look every email has, and the sign-in link."""
import re
import smtplib
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid

import app as core
from app import SITE_NAME


def email_text(html_body):
    """An email's plain-text copy: links written out, tags gone. Mail
    providers trust a message more when it has one."""
    import html
    text = re.sub(r'<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', lambda m: f"{m.group(2)}: {m.group(1)}", html_body, flags=re.S)
    text = re.sub(r'<br\s*/?>|</p>|</h\d>|</li>', '\n', text)
    text = re.sub(r'<[^>]+>', '', text)
    return '\n'.join(line.strip() for line in html.unescape(text).splitlines() if line.strip())


EMAIL_RETRY_WAITS = (1, 3)       # seconds before trying again after a network failure


def email_failure(e):
    """What went wrong sending an email: 'password' (Gmail refused the login:
    a changed or revoked app password), 'lookup' (smtp.gmail.com's address
    couldn't be looked up: the server's DNS), or 'network' (anything else on
    the way: worth another try)."""
    import socket
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return 'password'
    if isinstance(e, socket.gaierror):
        return 'lookup'
    return 'network'


def _whose(address):
    """Enough of it for the log to say which: a…@gmail.com."""
    name, _, at = address.partition('@')
    return f'{name[:1]}…@{at}'


def send_email(to, subject, html_body):
    """Send an email via Gmail SMTP (HTML, with a plain-text copy). Without
    SMTP settings it's printed to the console instead. Returns False if the
    mail server refused it (the reason goes to the log), True otherwise."""
    if not to:
        return False  # Discord-only accounts have no email address
    subject = ' '.join(str(subject).split())        # one line: a name can't add headers
    if not core.SMTP_EMAIL or not core.SMTP_PASSWORD:
        print("\nEMAIL (console fallback — set core.SMTP_EMAIL & core.SMTP_PASSWORD to send for real)")
        print(f"   To: {to}")
        print(f"   Subject: {subject}")
        print(f"   Body: {html_body[:200]}...")
        # Print links in full — locally this is how you open sign-in links.
        for link in re.findall(r'href="([^"]+)"', html_body):
            print(f"   Link: {link}")
        print(flush=True)  # don't let stdout buffering hide the link
        return True

    msg = MIMEMultipart('alternative')
    msg['From'] = f"{SITE_NAME} <{core.SMTP_EMAIL}>"
    msg['To'] = to
    msg['Subject'] = subject
    msg['Date'] = formatdate()
    msg['Message-ID'] = make_msgid(domain=core.SMTP_EMAIL.rpartition('@')[2] or None)
    msg.attach(MIMEText(email_text(html_body), 'plain'))
    msg.attach(MIMEText(html_body, 'html'))          # the last part is the one mail apps show
    for attempt, wait in enumerate(EMAIL_RETRY_WAITS + (None,), 1):
        try:
            with smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=20) as server:
                server.login(core.SMTP_EMAIL, core.SMTP_PASSWORD)
                server.sendmail(core.SMTP_EMAIL, to, msg.as_string())
            print(f"Email sent to {_whose(to)}: {subject}" + (f" (try {attempt})" if attempt > 1 else ''), flush=True)
            return True
        except Exception as e:
            kind = email_failure(e)
            print(f"Email failed to {_whose(to)} ({kind}): {str(e).replace(to, _whose(to))}", flush=True)
            if kind == 'password' or wait is None:
                return False
            time.sleep(wait)                         # a name lookup or the network hiccuped: try again
    return False


# The site's colors (frontend/src/index.css), written out: mail apps don't have its stylesheet.
VELVET, PANEL, GOLD, IVORY, MUTED, INK = '#22090f', '#34111b', '#dcb15c', '#f5ecd7', '#c4a59a', '#22090f'


def email_page(body):
    """Every email's HTML, in the site's colors: its name at the top, then `body` (HTML)."""
    import html
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{VELVET}" style="background:{VELVET};">'
            f'<tr><td align="center" style="padding:24px 12px;">'
            f'<div style="max-width:480px;margin:auto;text-align:left;font-family:\'DM Sans\',Helvetica,Arial,sans-serif;font-size:15px;line-height:1.5;color:{IVORY};">'
            f'<h2 style="margin:0 0 16px;font-family:Fraunces,Georgia,serif;color:{GOLD};">{html.escape(SITE_NAME)}</h2>{body}</div></td></tr></table>')


def email_button(href, label):
    """The gold button emails link with."""
    return (f'<p><a href="{href}" style="display:inline-block;padding:12px 24px;background:{GOLD};color:{INK};'
            f'text-decoration:none;border-radius:6px;font-weight:bold;">{label}</a></p>')


def email_small(words):
    """The small print at the end (HTML)."""
    return f'<p style="margin-top:20px;color:{MUTED};font-size:13px;">{words}</p>'


def email_rows(items):
    """[{headline, detail, url, poster_url, picture}] as rows, each with its film's poster beside it, or its picture (a bingo card) under it."""
    import html
    esc = lambda text: html.escape(text or '', quote=True)
    image = lambda url, style: f'<img src="{esc(url)}" alt="" style="{style}">' if str(url or '').startswith('https://') else ''
    return ''.join(
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{PANEL}" style="margin-bottom:10px;background:{PANEL};border-radius:10px;"><tr>'
        + (f'<td width="56" valign="top" style="padding:12px 0 12px 12px;">{poster}</td>'
           if (poster := image(i.get('poster_url'), 'display:block;width:56px;border-radius:4px;')) else '')
        + f'<td valign="top" style="padding:12px;"><p style="margin:0;"><a href="{esc(i["url"])}" style="color:{GOLD};font-weight:bold;text-decoration:none;">{esc(i["headline"])}</a></p>'
        + (f'<p style="margin:4px 0 0;color:{IVORY};">{esc(i["detail"])}</p>' if i.get('detail') else '')
        + (f'<p style="margin:12px 0 0;">{card}</p>' if (card := image(i.get('picture'), 'display:block;width:100%;border-radius:8px;')) else '')
        + '</td></tr></table>' for i in items)


def email_signin_link(to_email, link_url, purpose):
    """The sign-in (or confirm-your-account) email. False if it couldn't be sent."""
    if purpose == 'signup':
        subject, intro, button = (f'Confirm your {SITE_NAME} account',
                                  'Confirm your email to finish creating your account.',
                                  'Confirm &amp; Sign In')
    elif purpose == 'delete':
        subject, intro, button = (f'Delete your {SITE_NAME} account?',
                                  "Use this link to confirm it's you. Nothing is deleted until you press Delete on the page it opens.", "It's me")
    else:
        subject, intro, button = (f'Your {SITE_NAME} sign-in link',
                                  'Use this link to sign in.', 'Sign In')
    return core.send_email(to_email, subject, email_page(
        f"""<p>{intro} It works once and expires in 15 minutes.</p>{email_button(link_url, button)}
        {email_small("If you didn't ask for this, you can ignore this email. Nobody can " + ('delete it' if purpose == 'delete' else 'sign in') + " without this link.")}"""))
