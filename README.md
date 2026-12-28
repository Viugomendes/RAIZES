# Raízes

Raízes is a private family-tree website. Each person gets their own page,
and the tree is drawn automatically from the data you enter. It is made for
one family: someone fills in the data on their own computer, and the rest of
the family opens the site with a shared password.

The family sees a news board (birthdays, "on this day", new photos), the
whole tree with a photo in each circle, a map of the family's places, a
search, and a page for each person with their story, photos, recordings and
recipes.

It is built with Django. You can serve it from your own computer, or export
it as a static site (ready-made HTML pages) and publish it on Cloudflare
Pages behind a password. The interface of the site and of the admin panel is
in Portuguese and Spanish; this README is in English.

> **Your data stays private.**
>
> - The real family's data lives only in the `data/` folder, which Git
>   ignores. Never commit it, and never force it into the repository.
> - Everything in this repository uses an invented family, in `demo/`.
>   All its surnames are names of trees; nobody there exists.
> - Original photos and recordings are never published. The family only
>   gets copies, without the data that the file keeps beside the picture or
>   the sound (GPS, phone model; see the limits in
>   [Photos and recordings](#photos-and-recordings)). The originals stay in the data folder of the place where the
>   site runs: your computer or, if you rent one, your server.
> - Passwords are never in the code or in Git. The view password and the
>   panel passwords are stored only as hashes.

## Contents

- [Quick start: try the invented family](#quick-start-try-the-invented-family)
- [Install](#install)
- [Everyday commands](#everyday-commands)
- [What the site has](#what-the-site-has)
- [The panel and its roles](#the-panel-and-its-roles)
- [Photos and recordings](#photos-and-recordings)
- [Where to host it](#where-to-host-it)
- [E-mail with Gmail](#e-mail-with-gmail)
- [Publishing with a password (Cloudflare Pages)](#publishing-with-a-password-cloudflare-pages)
- [Invented family or real family](#invented-family-or-real-family)
- [How to fill in the data](#how-to-fill-in-the-data)
- [How the code is organised](#how-the-code-is-organised)
- [Licence](#licence)

## Quick start: try the invented family

You need Python 3.12 or newer and Git. In a terminal, inside the project
folder:

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py instalar --demo
python manage.py load_demo
python manage.py servir
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py instalar --demo
python manage.py load_demo
python manage.py servir
```

- `instalar --demo` asks a few questions (family name, language, your
  e-mail, a view password) and creates your panel account. Without e-mail
  set up, it shows the panel password once on the screen: write it down.
- `load_demo` fills the database with the invented family and prints the
  password to open it. That password replaces the one you typed in
  `instalar`.
- Then open <http://localhost:8000/> (the site) and
  <http://localhost:8000/painel/> (the panel). Press `Ctrl+C` to stop.

When you are ready for your own family, see
[Invented family or real family](#invented-family-or-real-family).

## Install

You need Python 3.12 or newer and Git. In a terminal, inside the project
folder, create a virtual environment and install the packages:

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell refuses to run `Activate.ps1`, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again.

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Then, in the same terminal:

```
python manage.py instalar
```

It asks for the family name, the language (`pt-br` or `es`), your e-mail and
the **view password** (the one the family types to open the site, at least 8
characters). It creates the database and your panel account, and e-mails you
the **panel password**. Without e-mail set up, it shows the panel password
once on the screen: write it down right away.

`instalar` writes `RAIZES_DATASET=real` and `RAIZES_DEBUG=false` in `.env`.
The real family lives in `data/`, which never goes to Git. To only try the
invented family, use `python manage.py instalar --demo` and then
`python manage.py load_demo` (see the [Quick start](#quick-start-try-the-invented-family)).

To bring a family that already exists on another computer, do not run
`instalar`: see [Moving to another place](#moving-to-another-place).

### Updating an older installation

Before bringing in new code, make a backup (`python manage.py backup`). If
the real family is in `data/`, check that `.env` has `RAIZES_DATASET=real`
(installations from before `instalar` may not have it). Then:

```
git pull
python -m pip install -r requirements.txt
python manage.py migrate
```

If the installation is from before the `instalar` command, also check:

1. In `.env`: `RAIZES_DEBUG=false`.
2. Your panel account needs an e-mail, because you log in to the panel with
   your e-mail. If it has none, create another account with
   `python manage.py createsuperuser` (type the e-mail when it asks).
3. In the panel, under **site settings**, choose the family's view
   password. Without one, the site sends everyone to the panel.

## Everyday commands

Open a terminal in the project folder (in VS Code: Terminal > New Terminal)
and activate the virtual environment. Do this once in every new terminal:

```powershell
.\.venv\Scripts\Activate.ps1      # Windows
```

```bash
source .venv/bin/activate         # macOS / Linux
```

| What for | Command |
|---|---|
| Open the site and the panel | `python manage.py servir` |
| The same, for the devices on your home network (shows the address to open) | `python manage.py servir --rede` |
| Save a copy of everything into `backups/` | `python manage.py backup` |
| Put a copy back (see [Moving to another place](#moving-to-another-place)) | `python manage.py restaurar backups/file.zip` |
| See the photos and recordings that nothing uses any more (`--apagar` erases them) | `python manage.py limpar` |
| Load the invented family (only with `RAIZES_DATASET=demo`) | `python manage.py load_demo` |
| Development server for programmers (reloads when the code changes) | `python manage.py runserver` |
| Run the tests | `python manage.py test` |
| See what a command does and its options | `python manage.py servir --help` |
| Export the site to `dist/` | `python manage.py export_site` |
| After editing a file in `locale/` | `python manage.py compile_translations` |

A few details:

- `servir` needs `RAIZES_DEBUG=false` (which `instalar` writes) and the view
  password turned on. It refuses to start otherwise.
- `backup` can run while somebody uses the panel. It leaves out what is not
  worth keeping: the smaller photo copies (`cache/`, made again when needed)
  and the e-mails written as files (`emails/`). The `.zip` is not encrypted and
  holds the whole family and the passwords of `.env`: keep it private. A file
  ending in `.part` is a backup that was cut off: delete it.
- `restaurar`: the copy wins. Stop `servir` first. The data folder and `.env`
  become exactly the ones of the copy: a photo added after it was made does
  not stay. Whatever was there before is first saved in
  `backups/antes-de-restaurar-....zip` (without `cache/` and `emails/`), even
  if its database is damaged. If something fails, everything goes back to how
  it was.
  - A copy from an older version is brought up to date by itself. One from a
    newer version is refused: update the code first.
  - If the power goes out in the middle, run the same command again: the copy
    is put back whole. When the site is fine, delete any folder left in the
    project whose name starts with `restaurar-`: it holds your family's
    private data.
  - If `media/` was a link to another disk, the restored photos go to a normal
    `media/` folder, and the ones on the other disk are left there untouched.
- `limpar` only lists. With `--apagar` it asks you to type a word and then
  erases the files for good; backups made before still have them.
- `load_demo` erases and recreates the invented family's data. It prints its
  view password: the one in `RAIZES_DEMO_PASSWORD` in `.env`, or a new one
  every time. It refuses to run with the real family.

With `servir` running:

- panel: <http://localhost:8000/painel/> (log in with your e-mail and the
  panel password that `instalar` sent or showed)
- site: <http://localhost:8000/>

Press `Ctrl+C` in the terminal to stop the server.

After `export_site`, double-click `dist/index.html`: the site works straight
from the disk. If some text links to a person who does not exist, the export
stops and lists what needs fixing. The new site is written in a folder beside
`dist/` (`dist.raizes-new/`) and takes its place only when it is complete: if
an export fails, the previous site stays as it was.

Opened from the disk, the map images may not show (OpenStreetMap refuses
requests that do not come from a website address). With `servir` and on a
host they show normally.

E-mail (for the panel password and "forgot my password") is explained in
[E-mail with Gmail](#e-mail-with-gmail). Where to put the site for the family
is in [Where to host it](#where-to-host-it).

## What the site has

| Page | What it does |
|---|---|
| News | An automatic board: birthdays this week, "on this day", "in memory", a memory of the day and what is new on the site. The browser works it out each day, so there is no need to republish. At the top, an endless strip with all the family's photos, in a new random order on every visit. |
| Tree | The whole family, with each person's photo in the circle. On a computer it opens on the whole family; on a phone (upright or on its side), on the central person, with names large enough to read ("Whole family" shows everybody). Zoom with Ctrl + mouse wheel, two fingers or the buttons; "Full screen" gives the tree the whole screen. On a person's page, "See in the tree" opens the tree at that person. |
| Tree > Map | All the family's places, with a filter by generation. Zooms like the tree. Under the map, the same places in a list, with the people of each one (for the keyboard and for screen readers). |
| Search | The magnifier in the header opens a search right there, with names appearing as you type (on phones, a sheet at the top of the screen, above the keyboard). There is also a full search page with filters (on phones, all but the name are folded under "More filters", so the results show right under the name): name, year, place, distance, generation, living or deceased, occupation, tag, and whether the person has photos, an interview or a recipe. The search runs in the browser and needs JavaScript. |
| Person page | Ten sections (basic data, eight story sections, and gallery and places), with photos, recordings, recipes and a personal map. |
| Who is this? | Photos with someone who has not been identified yet. |

The photo strip stops with the pause button beside the title, while the mouse
is over it, while a card has the keyboard focus, or while a finger touches it;
the finger can also slide it to either side. With fewer than 4 photos, or when
the device asks for reduced motion, it stays still and scrolls by hand.

"New on the site" shows people, photos and recipes for 30 days. From when
depends on how the site is published:

- **Served by Django** (`servir`): from the day each one was created. What was
  created on the same day as the oldest of all is the starting point and never
  shows as new.
- **Static export** (`export_site`): from the first export that had it. The
  file `export-history.json` (in `data/` or `demo/`) keeps the publications.
  The first one is the starting point, so nothing shows as new in it. Only an
  export to `dist/` counts as a publication (exporting with `--output` to
  another folder is just a test).

### The header

- **On a computer:** a thin bar at the top, with the family name and the
  icons for News, Tree and Search. It tucks away when the page scrolls down.
- **On a phone:** the same three sit in a bar at the bottom of the screen,
  each icon with its name under it.
- **Language:** a single flag that switches to the other language
  (Portuguese and Spanish). The flag shown is the language in use; clicking
  it takes you to the other one.
- **Theme:** a button cycles through automatic (follows the device), light
  and dark. The choice is shared by the site and the panel and is kept in
  the browser.

## The panel and its roles

The panel (`/painel/`) is where the data is filled in. You log in with your
e-mail and your panel password (not the family's view password). The panel's
texts and help are translated into Portuguese and Spanish too.

There are three roles:

| Role | What it can do |
|---|---|
| Owner (superuser, created by `instalar`) | Everything: data, site settings, accounts and roles |
| Administrators (group `Administradores`) | Edit all the family data and the site settings, but not accounts or roles |
| Reviewers (group `Revisores`) | Only look: see the data, change nothing |

The owner creates accounts and gives roles in the panel, under
**Authentication and Authorization**. The rules are in `access/roles.py`.

Under **site settings** (*configurações do site* / *configuración del
sitio*) you choose the family's view password, and you can also set the
family name and the central person (these win over the values in `.env`).
Under **connected devices** (*Aparelhos conectados* / *Dispositivos
conectados*) you can disconnect a device. That only applies to the site
served by Django; see
[Publishing with a password](#publishing-with-a-password-cloudflare-pages).

Safety, in short:

- `servir` refuses to start with debug mode on or with the view password
  turned off.
- Wrong password attempts are limited.
- Passwords are never in the code or in Git; they are stored as hashes.
- Every page asks search engines not to index anything (`robots.txt` and a
  `noindex` tag).

## Photos and recordings

- The originals are kept whole in `media/`, inside `data/` or `demo/`, in
  the place where the site runs. If that is a rented server, they are there
  too, and `backup` and `restaurar` take them along. They are never
  published: the family only gets copies, kept in `cache/`.
- The copies of a photo are smaller (a thumbnail and a large version) and do
  not have the hidden data of the file, such as GPS.
- Short recordings go up to 25 MB: mp3, m4a, ogg, opus (the voice notes of
  WhatsApp) and wav for sound, mp4 and webm for video. The copy sounds and
  looks the same, without what the file keeps beside the sound and the
  picture: GPS position, phone model, dates, titles and cover pictures.
- The limit: the sound and the picture are copied as they are. What is said
  or seen is still there, and so is anything a camera writes inside the
  picture itself (some action and car cameras do). If you are not sure, pass
  the video through a converter first.
- A recording that cannot be cleaned (damaged, not really what its name says,
  or of an unusual kind) is refused when you upload it: convert it to mp3 or
  mp4. If an older one has this problem, the site does not show it, the list
  of recordings in the panel points it out and the export stops.
- Long interviews go on YouTube as "unlisted", and you paste the link.
- Deleting or replacing a photo or recording takes it off the site, but its
  file stays in `media/` and goes into every backup. `python manage.py limpar`
  lists the files that nothing uses, and
  `python manage.py limpar --apagar` erases them.

## Where to host it

Everything that belongs to the family is in `data/` and `.env`. So you can
start one way and change later (see
[Moving to another place](#moving-to-another-place)).

| Option | Cost | Panel on the web | Notes |
|---|---|---|---|
| Only on my computer | free | yes, at home (same Wi-Fi) | the simplest way to start |
| My computer + Cloudflare Tunnel | free | yes, from anywhere | the computer must stay on |
| Static site on Cloudflare Pages | free | no (edit on the computer, then publish) | see [Publishing with a password](#publishing-with-a-password-cloudflare-pages) |
| Paid server + your own domain | from about US$ 5/month | yes, always on | the most comfortable |

Before any option, install (see [Install](#install)) or bring the family
from another place (see [Moving to another place](#moving-to-another-place)).
`instalar` writes `RAIZES_DATASET=real` and `RAIZES_DEBUG=false` in `.env`.
Debug mode shows pieces of the code when something goes wrong: it is only for
programmers.

`servir` does not start with `RAIZES_DEBUG=true` or `RAIZES_VIEW_GATE=false`:
the family site is never open without the password, and never shows the code.

`servir` runs a single process (wrong password attempts are counted in its
memory). Do not run two `servir` for the same site.

### Only on my computer

```
python manage.py servir
```

Open <http://localhost:8000/> (the site) and <http://localhost:8000/painel/>
(the panel). Only this computer can open them. To stop: `Ctrl+C`.

### On the home network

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

### My computer + Cloudflare Tunnel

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

### Paid server + domain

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

   Bring the family with [Moving to another place](#moving-to-another-place),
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
   0 3 * * * cd /home/raizes/Raizes && .venv/bin/python manage.py backup
   ```

   The copies go to `backups/`. Now and then, download one to your computer
   and delete the old ones.

With `RAIZES_PUBLIC_URL=https://...` and `RAIZES_PROXY_HEADER` set (both
options above ask for both), the site turns on HTTPS-only cookies and tells
the browser to always use HTTPS (HSTS). Redirecting `http://` to `https://`
is done by Caddy or Cloudflare, not by Django. On Cloudflare, turn on
**SSL/TLS > Edge Certificates > Always Use HTTPS** for your domain, so nobody
types the password on an `http://` page without a padlock.

### Why not GitHub Pages

On GitHub's free plan, Pages only works with a public repository: the
family's data would be open to anyone. Use one of the options above.

### Moving to another place

1. In the old place: `python manage.py backup`. It creates a `.zip` in
   `backups/` with the data folder and `.env`.
2. Copy that `.zip` to the other computer or server (USB stick, `scp`...).
   It holds the family's data and secrets: never send it through public
   places.
3. In the new place, get the code and set up Python (the [Install](#install)
   commands up to `pip install`; `instalar` is not needed).
4. Run `python manage.py restaurar path/to/file.zip`. The copy wins: its
   data folder and its `.env` (which family, the secret key, the e-mail)
   take the place of whatever is there. If something was already there (for
   example, an `instalar` run by mistake), it is first saved in
   `backups/antes-de-restaurar-....zip`.
5. Adjust in `.env` what changes with the place (`RAIZES_PUBLIC_URL`,
   `RAIZES_PROXY_HEADER`) and run `servir`.

## E-mail with Gmail

E-mail sends the panel password (in `instalar`) and the "forgot my password"
link. Without e-mail set up nothing leaves the computer: the messages are
written as files in `data/emails/` (or `demo/emails/`), and `instalar` shows
the panel password once on the screen (write it down right away).

Without e-mail, the "forgot my password" link is also written to a file in
`data/emails/`. That folder is never part of a backup. After using the link,
delete the file.

A Gmail account with an "app password" is free and enough for a family:

1. Sign in to the Google account that will send (it can be one created just
   for this).
2. At <https://myaccount.google.com/security>, turn on **2-Step
   Verification**.
3. Open <https://myaccount.google.com/apppasswords>, type the name `Raízes`
   and click **Create**. Sixteen letters appear: that is the app password.
4. Write in `.env` (the app password without the spaces):

   ```
   RAIZES_EMAIL_HOST=smtp.gmail.com
   RAIZES_EMAIL_PORT=587
   RAIZES_EMAIL_USER=yourfamily@gmail.com
   RAIZES_EMAIL_PASSWORD=abcdefghijklmnop
   RAIZES_EMAIL_FROM=yourfamily@gmail.com
   ```

5. Restart `servir`.

Any other e-mail service works the same way, with its own details. The
connection is always encrypted: port 465 uses TLS from the start; the others
(such as 587) use STARTTLS.

## Publishing with a password (Cloudflare Pages)

The free option without a server: the exported site (ready-made pages) lives
on Cloudflare, and the panel stays on your computer only.

The function [functions/_middleware.js](functions/_middleware.js) asks for
the family password on the server, before handing out any page, photo or
data file. Whoever gets it right stays logged in for a year on that device.
After 10 wrong passwords, that connection waits 15 minutes (see
[what the limit guarantees](#what-the-limit-of-wrong-passwords-guarantees)).

**Important:** the site on Cloudflare Pages has its own password, the
`SITE_PASSWORD` secret. Changing the family password in the panel, or
disconnecting a device under "connected devices", only applies to the site
served by Django (`servir`). To change the one of the published site, see
[Changing the password of the published site](#changing-the-password-of-the-published-site).
The panel's device list does not show who came in through Cloudflare.

You need Node.js installed. Once:

```
npx wrangler login
npx wrangler pages project create raizes
npx wrangler pages secret put SITE_PASSWORD
```

The last command asks for the password; it is kept only on Cloudflare, never
in the code. Choose a long one: four or more random words, not a name, a date
or a saying of the family.

**Then, before publishing the real family, close the site for when the free
quota runs out.** The free plan runs the password function 100,000 times a
day. After that, in "Fail open", Cloudflare hands out the pages **without
asking for the password**. In the
[Cloudflare dashboard](https://dash.cloudflare.com/):

1. Open **Workers & Pages** and choose the project (`raizes`).
2. Go to **Settings > Runtime > Fail open / closed**.
3. Choose **Fail closed**. When the quota runs out, visitors see an error page
   until midnight UTC, and never the family.

([Cloudflare's explanation](https://developers.cloudflare.com/pages/functions/routing/#fail-open--closed).)

Optional but recommended: create the attempt counter with
`npx wrangler kv namespace create RAIZES_KV` and copy the `id` into
[wrangler.toml](wrangler.toml), as its comments explain.

The password page speaks Portuguese or Spanish, like the browser. For
browsers in any other language it uses `SITE_LANGUAGE` (`pt-br` or `es`), an
optional line in [wrangler.toml](wrangler.toml), next to `SITE_TITLE` (the
name shown on that page). Without it, those browsers get Portuguese.

Every time you publish:

```
python manage.py export_site
npx wrangler pages deploy
```

To test the password on your computer before publishing:

```
npx wrangler pages dev dist --binding SITE_PASSWORD=a-test-password
```

and open <http://127.0.0.1:8788/>.

**Do not publish the real family before checking that the password works and
that the project is in "Fail closed".**

### Changing the password of the published site

A new password only works after publishing again: each publication
("deployment") keeps the secret it was published with.

```
npx wrangler pages secret put SITE_PASSWORD
python manage.py export_site
npx wrangler pages deploy
```

Everyone has to log in again. But every older deployment is still online at an
address of its own (`https://<letters-and-numbers>.raizes.pages.dev`), with the
**old password** and the old pages. Cloudflare keeps the 100 most recent ones,
however old. So, if the old password got out, delete them:

```
npx wrangler pages deployment list --project-name raizes
npx wrangler pages deployment delete <DEPLOYMENT_ID> --project-name raizes
```

The first command shows the ID of each one. Repeat the second for every
deployment except the newest, which is the site itself. The list may show only
some of them: list and delete again until only the newest is left. If it
refuses because the deployment has an alias, add `--force`. It cannot be
undone, but nothing is lost: the site can always be exported again. Do not use
"Rollback to this deployment" in the dashboard for a deployment from before the
change: the old password would come back with it.

Cloudflare's pages:
[secrets](https://developers.cloudflare.com/pages/functions/bindings/#secrets),
[deployments and how to delete them](https://developers.cloudflare.com/pages/configuration/preview-deployments/).

### What the limit of wrong passwords guarantees

It slows guessing down a lot, but it is not an exact limit:

- Cloudflare runs many copies of the function. Each one lets a connection try
  10 times every 15 minutes, even when the attempts arrive all at once.
- With `RAIZES_KV` the copies share the count, but they can take a minute or
  more to see it. Somebody whose attempts reach many copies at the same time
  gets more than 10. Without it, each copy counts alone and forgets when it
  stops.
- If `RAIZES_KV` fails or its free daily quota runs out, each copy goes on
  counting alone and the right password still works.
- Somebody with many addresses gets 10 attempts with each one. An IPv6
  connection counts by its /64, but one person may have many /64s.

That is why the password must be long: with four random words from a list of
several thousand, even all the 100,000 requests of every day would need
millions of years.

If the site has your own domain and the domain is managed by Cloudflare, its
free plan has one rate limiting rule that also stops bursts before they reach
the function. It does not cover the `pages.dev` addresses, so first
[redirect them to your domain](https://developers.cloudflare.com/pages/how-to/redirect-to-custom-domain/)
(with "Include subdomains" on). Then, in the dashboard, inside the domain:

1. Open **Security rules** and choose **Create rule > Rate limiting rules**.
2. Give it a name. Field **URI Path**, operator **equals**, value `/__login`.
3. **When rate exceeds**: 5 requests in 10 seconds, the same **IP**.
4. **Then take action**: **Block**, for 10 seconds. Choose **Deploy**.

The free plan only offers those 10 seconds, and each Cloudflare data centre
counts separately
([details](https://developers.cloudflare.com/waf/rate-limiting-rules/)): it
helps, but it does not replace a long password.

## Invented family or real family

The `.env` file (created by itself on the first run, and ignored by Git)
says which family is loaded. See the template in [.env.example](.env.example),
where every variable has a one-line comment.

| `RAIZES_DATASET` | Database | Photos |
|---|---|---|
| `demo` (until something is installed; `instalar --demo`) | `demo/demo.sqlite3` | `demo/media/` |
| `real` (written by `instalar`) | `data/raizes.sqlite3` | `data/media/` |

Other choices for each family, also in `.env`:

| Variable | What for |
|---|---|
| `RAIZES_FAMILY_NAME` | Name at the top of every page |
| `RAIZES_CENTRAL_PERSON` | The person the tree is organised around |
| `RAIZES_LANGUAGE` | The language the site opens in: `pt-br` or `es` |
| `RAIZES_HIDDEN_SECTIONS` | Sections of the person page to hide, for example `origins, legacy` |

The family name and the central person can also be set in the panel, under
**site settings**; the panel's value wins.

The panel header always shows which family is open. `load_demo` refuses to
run with `RAIZES_DATASET=real`, so it can never erase the real family.

To start the real family after trying the invented one:

1. Run `python manage.py instalar` (without `--demo`). It writes
   `RAIZES_DATASET=real` and creates an empty database in `data/`, with your
   account.
2. When your own person exists, choose it as the central person in **site
   settings**, or write its identifier in `RAIZES_CENTRAL_PERSON` in `.env`.
3. Check with `git status` that nothing from `data/` shows up.
4. Make backups (`python manage.py backup`) and keep the `backups/` folder on
   another disk.

## How to fill in the data

- **Person:** only the name is required. The identifier
  (`name-surname-year`, for example `lia-carvalho-1996`) is created by itself
  and never changes. Dates take `14/03/1962` or just `1962`. A birth or
  death in the future is refused; an unlikely date (a father younger than his
  child, say) is saved, with a warning. If you tick "show only the
  year of birth", visitors do not see the day, the month or the birth place of
  that person, who also leaves the birthdays of the news board (texts and
  captions are not changed). Publish the site again for it to take effect;
  [the older deployments](#changing-the-password-of-the-published-site) still
  have the date.
- **Union:** choose the two people (or just one, when the other parent is
  unknown) and, in the table below, the children and the kind of bond
  (biological, adoptive or foster). Parents, siblings and grandchildren are
  never typed in: the site works them out from the unions.
- **Texts:** written in Markdown, with a few extra links:
  - `[[dalva-oliveira-1944]]` links to a person, showing their full name;
  - `[[dalva-oliveira-1944|grandma Dalva]]` links with the text you choose;
  - `[[lugar:recife]]` shows the name of a place, and
    `[[receita:bolo-de-fuba-da-dalva]]` the title of a recipe (`place:`,
    `recipe:` and `receta:` work too);
  - `[04:12]` links to that minute of the interview.

  Before deleting a person, the panel lists the texts that mention them, with
  a link to correct each one: the export stops while a link points nowhere.
- **Interview:** paste the normal YouTube link (`youtube.com/watch?v=...`
  or `youtu.be/...`).

## How the code is organised

| File | What it does |
|---|---|
| `config/settings.py` | The settings, read from `.env` |
| `access/` | Passwords, login, roles, the panel's look and the commands `instalar`, `servir`, `backup`, `restaurar` and `limpar` |
| `access/roles.py` | The panel roles and what each one can do |
| `family/models.py` | The data: Person, Union, Child link, Place, Photo, Recipe |
| `family/admin.py` | The admin panel |
| `family/kinship.py` | The kinship rules: parents, siblings, grandchildren, generation, side, distance |
| `family/markup.py` | Turns the texts into HTML (Markdown, links, minutes) |
| `family/person_page.py` | Gathers what a person's page shows |
| `family/tree_layout.py` | The skeleton of the tree: where each person goes |
| `family/tree_skin.py` | The skin of the tree: colours, shapes and lines |
| `family/export.py` | The static export to `dist/` |
| `family/site_data.py` | The data the browser reads (`data/family.js`) |
| `family/images.py` | The clean copies of the photos and recordings |
| `family/recordings/` | Takes the hidden data out of the recordings (one file for each format) |
| `static/js/` | News board, search, maps, tree and the kinship rules in the browser |
| `functions/_middleware.js` | The password on Cloudflare |
| `demo/family.toml` | The invented family |
| `locale/` | The interface texts in Portuguese and Spanish |

## Licence

Raízes is free software, licensed under the
[GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0).
Copyright (C) 2026 Viugomendes.

In plain words: you can use it for your own family, change it and share it.
If you change the code and let other people use your changed version over
the internet (your relatives included), you must offer them its source code
under the same licence; a link to your copy of the repository is enough.
Using it without changing the code asks nothing of you.
