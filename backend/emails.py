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


def send_email(to, subject, html_body):
    """Send an email via Gmail SMTP (HTML, with a plain-text copy). Without
    SMTP settings it's printed to the console instead. Returns False if the
    mail server refused it (the reason goes to the log), True otherwise."""
    if not to:
        return False  # Discord-only accounts have no email address
    subject = ' '.join(str(subject).split())        # one line: a name can't add headers
    if not core.SMTP_EMAIL or not core.SMTP_PASSWORD:
        print("\n📧 EMAIL (console fallback — set core.SMTP_EMAIL & core.SMTP_PASSWORD to send for real)")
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
            print(f"📧 Email sent to {to}: {subject}" + (f" (try {attempt})" if attempt > 1 else ''), flush=True)
            return True
        except Exception as e:
            kind = email_failure(e)
            print(f"⚠️  Email failed to {to} ({kind}): {e}", flush=True)
            if kind == 'password' or wait is None:
                return False
            time.sleep(wait)                         # a name lookup or the network hiccuped: try again
    return False


def email_page(body):
    """Every email's HTML: the site's name at the top, then `body` (HTML)."""
    import html
    return (f'<div style="font-family:sans-serif;max-width:480px;margin:auto;padding:24px;">'
            f'<h2 style="color:#e8a838;">🎬 {html.escape(SITE_NAME)}</h2>{body}</div>')


def email_button(href, label):
    """The gold button emails link with."""
    return (f'<p><a href="{href}" style="display:inline-block;padding:12px 24px;background:#e8a838;color:#0d0c09;'
            f'text-decoration:none;border-radius:6px;font-weight:bold;">{label}</a></p>')


def email_signin_link(to_email, link_url, purpose):
    """The sign-in (or confirm-your-account) email. False if it couldn't be sent."""
    if purpose == 'signup':
        subject, intro, button = (f'Confirm your {SITE_NAME} account',
                                  'Confirm your email to finish creating your account.',
                                  'Confirm &amp; Sign In')
    else:
        subject, intro, button = (f'Your {SITE_NAME} sign-in link',
                                  'Use this link to sign in.', 'Sign In')
    return core.send_email(to_email, subject, email_page(
        f"""<p>{intro} It works once and expires in 15 minutes.</p>{email_button(link_url, button)}
        <p style="color:#888;font-size:13px;">If you didn't ask for this, you can ignore this email.
        Nobody can sign in without this link.</p>"""))
