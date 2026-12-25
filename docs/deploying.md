# Deploying

The site runs as three Docker containers — `cinemaclub-backend` (Flask + Gunicorn, the scrapers),
`cinemaclub-frontend` (the React build on nginx, port 8080) and `cinemaclub-bot` (the Discord bot) —
from `docker-compose.yml`. Ours runs on a Synology NAS with Container Manager, reached through a
Cloudflare Tunnel; any machine with Docker and Compose works the same way.

## 1. Get the code onto the machine

Enable SSH on the NAS (Control Panel → Terminal & SNMP), then:

```bash
ssh your-nas-user@NAS-IP
cd /volume1/docker
git clone https://github.com/juliangp98/Cinema-Club-DC.git cinema-club-dc
cd cinema-club-dc
```

## 2. Settings

```bash
cp .env.production.example .env.production
vi .env.production
```

Fill in at least `SECRET_KEY`, `FRONTEND_URL`, `SMTP_EMAIL` / `SMTP_PASSWORD`, `INTERNAL_API_TOKEN` and, on
a fresh install, `ADMIN_EMAIL`. Every setting and where to get it: [configuration.md](configuration.md).
The bot's own steps: [discord-bot.md](discord-bot.md).

**DNS.** The containers look names up at `192.168.0.1`, our router. If yours has another address, change
it in `docker-compose.yml` (the bot's `dns:` list and `DNS_UPSTREAM`) and `dns/resolv.backend.conf`.
Why it's set up this way: [DNS](#everyday-tasks), below.

## 3. Build and start

```bash
sudo docker-compose up -d --build
```

The first build takes a few minutes. On start the backend brings the database up to date (tables,
migrations, one-time backfills, the theatres, the first admin) and prints any unset settings:

```bash
sudo docker-compose ps
sudo docker logs cinemaclub-backend      # look for "Settings not set" and what each means
sudo docker logs cinemaclub-bot
```

Open `http://NAS-IP:8080` and sign in with `ADMIN_EMAIL`; the link arrives by email.

## 4. Showtimes

The first scrape fills the calendar (10–15 minutes):

```bash
sudo docker exec cinemaclub-backend python scraper.py
```

Then schedule it — DSM → Control Panel → Task Scheduler → Create → Scheduled Task → User-defined
script, user `root`:

| Task | Repeat | Script |
|---|---|---|
| Cinema Club scraper | every 6 hours | `docker exec cinemaclub-backend python scraper.py >> /volume1/docker/cinema-club-dc/scraper.log 2>&1` |
| Cinema Club Suns | every 30 minutes | `docker exec cinemaclub-backend python scraper.py --only suns >> /volume1/docker/cinema-club-dc/scraper-suns.log 2>&1` |

Suns posts films a week before tickets go on sale, so the 30-minute run sends on-sale alerts quickly
(it also reads members' Letterboxd diaries when they're due). On any other machine, cron does the same.
How the scrapers pace themselves: [scrapers.md](scrapers.md).

## 5. After the first deploy

- **Film details for older films** — `sudo docker exec cinemaclub-backend python backfill_enrichment.py --refresh`
  adds OMDb ratings and genres to films already in the database. OMDb's free key allows 1,000 calls a
  day; re-run it daily until it reports nothing left (it resumes where it stopped).
- **Films for the games** — nothing to do. Once TMDB's best-known films are in (after the first scrape), the backend looks
  up who's in each one, with photos and stills, so no game waits on TMDB: about 4,000 films, a few at a time over an hour or
  so, adding some 15 to 20 MB to the database. A restart picks up where it stopped, and films that arrive later are found
  within ten minutes. `sudo docker logs cinemaclub-backend | grep "Film facts"` says how it's going. The rest is read
  more slowly, so those games get better over the first days: the reviews for Guess from the reviews take about a day and a
  half (120 films an hour), and OMDb's plots, for trivia and the emoji plots, come 80 a day at most, so they don't use up the scraper's calls.
- **TMDB's six months** — nothing to do. TMDB's terms don't allow keeping what it says about a film any longer, so the
  backend asks again after five months, under 600 films a day, and that renews the film pages, games, polls, stubs and
  diaries. If TMDB can't be reached until the six months are up, its texts and pictures go. Films get them back when it
  answers; old polls keep only their words. Theatres' own details and everything members wrote stay, and so does every
  bingo square a film filled, with its kernels. What was looked up
  before this update and doesn't say when has 30 days from the update, and a description, year or length that may be a
  theatre's stays until TMDB has answered about the film. The site's owner gets a DM when TMDB hasn't answered for a
  day or its key is missing, and another when film details had to go. The first time anything goes, a copy of the database
  is made first (`before-update`); if that fails, nothing goes. Copies of the database are kept by number, not by age, so
  delete any in `backups/` older than six months.
- **Films TMDB drops** — a film TMDB says it no longer has, twice and a day apart, loses its details and keeps its page,
  and the owner gets a DM with the titles, one a day at most. The backend looks for it at TMDB by title and year every week
  until its year has to go too, usually three or four weeks later, and puts the details back on the same page if TMDB has it
  under a new number. If the site has a page for that one already, or TMDB has two films with the title and year, nothing
  changes. The owner's DM has the addresses and the command that says which film it is, for that page alone:
  `sudo docker exec cinemaclub-backend python backfill_enrichment.py --film 123 --tmdb 45678`. If two pages become one that
  way, it can't be undone.
- **Push alerts** — `sudo docker exec cinemaclub-backend python vapid_keys.py`, paste the two lines into
  `.env.production`, set `VAPID_SUBJECT`, and rebuild.
- **Someone can't sign in** — `sudo docker exec cinemaclub-backend python account_check.py person@example.com`
  shows their account (active? Discord linked? recent sign-in requests). Add `--send` to send a real
  sign-in email and see whether Gmail took it, `--link` to print a one-time link to pass on yourself, or
  run it with just `--smtp` to test the mail login; it says whether Gmail refused the password or
  couldn't be reached (DNS, below). If the site says it couldn't send the email, the backend log has the
  reason (`sudo docker logs cinemaclub-backend 2>&1 | grep "Email failed"`).
- **DNS** — it works this way, and not the usual way, because Docker's own DNS forwarder (127.0.0.11)
  fails about 1 lookup in 5 on this NAS ("Temporary failure in name resolution") while the router
  answers every time:
  - The backend skips the forwarder. `dns/resolv.backend.conf` is mounted as its `/etc/resolv.conf`: the
    router, then our caching resolver. It only looks up outside names, so it can.
  - The bot has to use the forwarder, which is what knows the name `backend`. So a failed lookup is
    tried again a few times over about 3 seconds (`net_retry.py`; the backend does it too).
  - The caching resolver is the `dns` service. It asks the router and answers from memory when the
    router doesn't. It has a fixed address (172.29.53.53) on a small network of its own, `lookups`.
    If Docker says 172.29.53.0/24 overlaps another network, pick another `/24` and change it in
    `docker-compose.yml` and `dns/resolv.backend.conf`.
- **Search engines** — in Google Search Console add a Domain property for your domain, verify it with the
  TXT record in your DNS, and submit `https://your-domain/sitemap.xml`. Private pages are `noindex` and
  `robots.txt` keeps crawlers out of them.
- **Other clubs' Discord servers** — Discord Developer Portal → your application → Bot → turn on **Public
  Bot**, so club admins can add it from Club settings → Discord server. The bot registers its own (home) server
  when it starts; `docker logs cinemaclub-bot` says how many servers it's in.

## A domain through Cloudflare (no port forwarding)

1. **DNS on Cloudflare.** Add your site to a free Cloudflare account and point your registrar's
   nameservers at the two Cloudflare gives you.
2. **A tunnel.** Zero Trust → Networks → Tunnels → Create a tunnel; copy its token. Delete any A or AAAA
   records for the root domain first (they clash with the tunnel's CNAME). Add a public hostname:
   your domain → service **HTTP** → `cinemaclub-frontend:80`.
3. **Run cloudflared on the same Docker network:**

   ```bash
   sudo docker run -d --name cloudflared --restart unless-stopped \
     --network cinema-club-dc_default \
     cloudflare/cloudflared:latest tunnel --no-autoupdate --protocol http2 run --token YOUR_TUNNEL_TOKEN
   ```

   `--protocol http2` is needed on Synology (QUIC fails with `sendmsg: invalid argument`). The network
   name must match `sudo docker network ls`.
4. **SSL/TLS → Overview → Flexible.** nginx serves plain HTTP inside; "Full" gives Error 525.
5. **www.** Add a proxied CNAME `www` → your domain, and a redirect rule from `www.your-domain` to
   `https://your-domain/${http.request.uri.path}` (301, keep the query string).
6. Set `FRONTEND_URL` and `SITE_URL` to `https://your-domain` and rebuild.

(Without Cloudflare: Synology DDNS, forward port 443 to the NAS, and a DSM reverse proxy from
`https://your-domain` to `http://localhost:8080` with a Let's Encrypt certificate.)

## Updating

```bash
cd /volume1/docker/cinema-club-dc
git pull
sudo docker-compose up -d --build
```

The rebuild restarts all three containers; the bot re-registers its slash commands as it starts. Then
purge Cloudflare's cache (Caching → Configuration → Purge Everything) so visitors get the new frontend.
Database changes apply themselves on start.

## Backups

The database is one SQLite file in the `db-data` volume. The backend copies it to `backups/` in the
project folder every night at 4 (the newest 14 are kept), before the day's first start, so before an
update's migrations (the newest 5), again before an update rewrites what's saved (`before-update`, the newest 3), and
before a club is deleted (`before-delete`, the newest 5). The pictures people uploaded go along in `backups/media/`, each once,
and a restore puts back any that are missing. Each copy is checked before it gets its name. They hold members' emails:
`backups/gone.txt` has the numbers of accounts people deleted, so that putting back an older copy deletes them again when the backend
starts: keep it with the copies. `backups/` stays out of git and the images, so add it to Hyper Backup to have a copy off the NAS.
`sudo docker logs cinemaclub-backend | grep -i backup` says when the last ones were made, or why one failed.

```bash
sudo docker exec cinemaclub-backend python backup.py                    # one now
sudo docker exec cinemaclub-backend python backup.py restore cinemaclub-2026-12-30-nightly.db.gz
sudo docker-compose restart backend bot                                 # after a restore
```

A restore copies the current database first (`before-restore`). Uploaded pictures are in the same volume
and aren't in these copies.

`sudo docker-compose down -v` deletes the volume — and the database with it.

## Troubleshooting

| Problem | What to do |
|---|---|
| A container won't start | `sudo docker logs cinemaclub-backend` (or `-bot`, `-frontend`) |
| "Settings not set" in the logs | Each line says what goes without it; see [configuration.md](configuration.md) |
| Scrapes or the bot fail with "Temporary failure in name resolution" | Docker's DNS: check your router's address is the one in `docker-compose.yml` and `dns/resolv.backend.conf` |
| Port 8080 in use | Change `"8080:80"` in `docker-compose.yml` |
| The site loads but the API fails | `sudo docker-compose ps` — is the backend up? |
| Cloudflare Error 525 | SSL/TLS mode **Flexible** |
| Tunnel errors `sendmsg: invalid argument` | `--protocol http2` on cloudflared |
| "A, AAAA, or CNAME record already exists" | Delete the root domain's A/AAAA records before adding the tunnel hostname |
| `www.` shows a blank page | The `www` CNAME and redirect rule above |
| cloudflared can't reach the frontend | Same Docker network: `--network cinema-club-dc_default` |
| A theatre's showtimes stopped updating | The owner gets a DM about scraper errors (once a day per theatre); `scraper.log` has details; see [scrapers.md](scrapers.md) |
| Slash commands don't appear in a new server | Global commands can take up to an hour the first time |
| The bot (or the site) is slow or fails on the first try after a quiet spell | Turn off **HDD hibernation** (Synology: Control Panel → Hardware & Power): spinning the disks back up takes longer than Discord's 3 seconds. Then the bot's log says where time goes: `slow interaction: /x … reached the bot 2.4s after it was sent` (the bot itself was busy or the network slow), `api: GET /api/internal/… took 4.1s` (the backend was slow), `api: … failed` / `timed out` (it couldn't answer) |
