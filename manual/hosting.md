[← Manual](README.md)

# Where to host it

Everything that belongs to the family is in `data/` and `.env`. So you can
start one way and change later (see
[Moving to another place](everyday.md#moving-to-another-place)).

| Option | Cost | Panel on the web | Notes |
|---|---|---|---|
| Only on my computer | free | yes, at home (same Wi-Fi) | the simplest way to start |
| My computer + Cloudflare Tunnel | free | yes, from anywhere | the computer must stay on |
| Static site on Cloudflare Pages | free | no (edit on the computer, then publish) | see [Publishing with a password](cloudflare-pages.md) |
| Paid server + your own domain | from about US$ 5/month | yes, always on | the most comfortable |

Before any option, install (see [Install](installing.md)) or bring the family
from another place (see [Moving to another place](everyday.md#moving-to-another-place)).
`instalar` writes `RAIZES_DATASET=real` and `RAIZES_DEBUG=false` in `.env`.
Debug mode shows pieces of the code when something goes wrong: it is only for
programmers.

`servir` does not start with `RAIZES_DEBUG=true` or `RAIZES_VIEW_GATE=false`:
the family site is never open without the password, and never shows the code.

`servir` runs a single process (wrong password attempts are counted in its
memory). Do not run two `servir` for the same site.

## Only on my computer

```
python manage.py servir
```

Open <http://localhost:8000/> (the site) and <http://localhost:8000/painel/>
(the panel). Only this computer can open them. To stop: `Ctrl+C`.

## On the home network

```
python manage.py servir --rede
```

The command shows an address like `http://192.168.0.7:8000/`. Open that
address on the phone or computer of anyone on the same Wi-Fi. The first
time, Windows asks whether Python may use the network: tick **Private
networks** and allow it.

- The home address may change when the router restarts: `servir --rede`
  shows the new one every time.
- On the home network the site opens with `http://` (no padlock). To open it
  from outside the house, use the next option.
- Without the padlock, passwords travel over the network unprotected. Use
  `--rede` only on your own home Wi-Fi, and never log in to the panel
  through it on a shared Wi-Fi (hotel, café, work): anyone on the same
  network could see the password. Away from home, use an `https://` address
  (the next options).

## My computer + Cloudflare Tunnel

The Cloudflare tunnel brings visits from an `https://` address to your
computer, without opening anything on the router. The computer must stay on.

1. Install `cloudflared`. On Windows:
   `winget install --id Cloudflare.cloudflared`. On macOS:
   `brew install cloudflared`. Or download it from
   <https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/>.
2. In one terminal, leave the site running on this computer only:

   ```
   python manage.py servir
   ```

3. **To try it** (the address changes every time), in a second terminal:

   ```
   cloudflared tunnel --url http://localhost:8000
   ```

   It shows an address like `https://random-words.trycloudflare.com`. Write
   in `.env`:

   ```
   RAIZES_PUBLIC_URL=https://random-words.trycloudflare.com
   RAIZES_PROXY_HEADER=CF-Connecting-IP
   ```

   Stop `servir` (`Ctrl+C`) and start it again, so it reads `.env`.
4. **To keep it** (a fixed address): you need your own domain on Cloudflare
   (the account is free; a domain costs about US$ 10 a year). Once:

   ```
   cloudflared tunnel login
   cloudflared tunnel create raizes
   cloudflared tunnel route dns raizes family.yourdomain.com
   ```

   And every time you turn the computer on:

   ```
   cloudflared tunnel run --url http://localhost:8000 raizes
   ```

   In `.env`: `RAIZES_PUBLIC_URL=https://family.yourdomain.com` and
   `RAIZES_PROXY_HEADER=CF-Connecting-IP`.

With `RAIZES_PROXY_HEADER` set, `servir` refuses `--rede`: the site listens
on this computer only, and everyone comes in through the tunnel, even people
at home.

## Paid server + domain

A small Linux server (Ubuntu or Debian) from any provider, and a domain
pointing to it. Caddy takes care of `https://` by itself.

1. On the server, install the basics and automatic security updates:

   ```bash
   sudo apt update && sudo apt install -y python3 python3-venv git caddy unattended-upgrades
   sudo dpkg-reconfigure -plow unattended-upgrades
   sudo adduser --disabled-password raizes
   ```

2. As the `raizes` user, copy the project and install it:

   ```bash
   sudo -iu raizes
   git clone <your repository address> Raizes && cd Raizes
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

   Bring the family with [Moving to another place](everyday.md#moving-to-another-place),
   or start from scratch with `.venv/bin/python manage.py instalar` (it
   already writes `RAIZES_DATASET=real`). Then add to `.env`:

   ```
   RAIZES_PUBLIC_URL=https://family.yourdomain.com
   RAIZES_PROXY_HEADER=X-Forwarded-For
   ```

3. Caddy receives the visits and passes them to the site. In
   `/etc/caddy/Caddyfile`:

   ```
   family.yourdomain.com {
       reverse_proxy 127.0.0.1:8000
   }
   ```

   Then: `sudo systemctl reload caddy`.

4. The site as a service, which comes back by itself when the server
   restarts. In `/etc/systemd/system/raizes.service`:

   ```ini
   [Unit]
   Description=Raízes
   After=network.target

   [Service]
   User=raizes
   WorkingDirectory=/home/raizes/Raizes
   ExecStart=/home/raizes/Raizes/.venv/bin/python manage.py servir --port 8000
   Restart=always

   [Install]
   WantedBy=multi-user.target
   ```

   Then: `sudo systemctl enable --now raizes`. `servir` listens on
   `127.0.0.1` only: from outside, the only way in is through Caddy.

5. A backup every day at 3 a.m.: run `crontab -e` as `raizes` and add

   ```
   0 3 * * * cd /home/raizes/Raizes && .venv/bin/python manage.py backup --familia real
   ```

   With `--familia real` it stops, instead of saving the invented family, if
   `.env` is wrong. The copies go to `backups/`. One with `incompleta` in its name
   lacks a photo or recording: run the command by hand to see which. Now and
   then, download one to your computer and delete the old ones.

With `RAIZES_PUBLIC_URL=https://...` and `RAIZES_PROXY_HEADER` set (both
options above ask for both), the site turns on HTTPS-only cookies and tells
the browser to always use HTTPS (HSTS). Redirecting `http://` to `https://`
is done by Caddy or Cloudflare, not by Django. On Cloudflare, turn on
**SSL/TLS > Edge Certificates > Always Use HTTPS** for your domain, so nobody
types the password on an `http://` page without a padlock.

## Why not GitHub Pages

On GitHub's free plan, Pages only works with a public repository: the
family's data would be open to anyone. Use one of the options above.
