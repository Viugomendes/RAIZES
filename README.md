<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="manual/images/banner-dark.webp">
    <img src="manual/images/banner-light.webp" alt="Raízes: a drawn family tree with portraits in its branches" width="100%">
  </picture>
</p>

<p align="center"><strong>Your family tree, on your own private website.</strong><br>Everybody has a page with their story, photos and recipes. Free, and yours.</p>

<p align="center"><b>English</b> · <a href="README.es.md">Español</a> · <a href="README.pt-BR.md">Português</a></p>

<p align="center">
  <a href="#try-it-in-five-minutes">Try it</a> ·
  <a href="#make-your-own-family-tree">Make your own</a> ·
  <a href="#share-it-with-the-family">Share it</a> ·
  <a href="manual/README.md">Manual</a>
</p>

![The News page, with the name of the family beside a tree of portraits](manual/images/pt-br-home.webp)

## What it is

You fill in who is who. Raízes draws the tree and gives each person a page.
Your family opens it on their phone or computer with a shared password.

| | |
|---|---|
| 🌳 **The tree draws itself** | You only say who the parents and partners are. Remarriages, adoptions and stepfamilies fit too. |
| 📖 **A page for each person** | Their story, photos, voice recordings, recipes and the places of their life. |
| 📰 **News every day** | Birthdays, "on this day", and a memory when nothing else happens. |
| 🗺️ **A map** | Where the family was born, lived and lives. |
| 🔍 **Who is this?** | A page for the old photos with somebody nobody recognises. |
| 🔒 **Private** | It is yours, it asks for a password, and it is hidden from search engines. |

The site and its panel are in **Portuguese and Spanish**. Everyone picks their
language with the flag at the top.

<table>
  <tr>
    <td width="50%"><img src="manual/images/pt-br-tree.webp" alt="The whole family tree, with a portrait in each circle"></td>
    <td width="50%"><img src="manual/images/pt-br-person.webp" alt="The page of a person, with their details and relatives"></td>
  </tr>
  <tr>
    <td align="center"><b>The tree</b></td>
    <td align="center"><b>The page of a person</b></td>
  </tr>
</table>

![News, the tree and the page of a person on a phone](manual/images/pt-br-phones.webp)

> Everybody in these pictures is invented, and so are the drawings.

## Try it in five minutes

You will see the site with an invented family. You do not need to know how to
program: you copy each grey box, paste it and press Enter.

1. **Install Python** 3.12 or newer from
   [python.org](https://www.python.org/downloads/). If the installer shows
   **Add python.exe to PATH**, tick it.

2. **Download Raízes:** on [its GitHub page](https://github.com/Viugomendes/RAIZES),
   press the green **Code** button, then **Download ZIP**. Unzip it.

3. **Open a terminal in the unzipped folder,** the one with the file `manage.py`.
   On Windows, right-click an empty part of the folder and choose **Open in
   Terminal**. On a Mac, right-click the folder and choose **New Terminal at
   Folder** (in *Services*).

4. **Prepare it.** Only the first time; it takes a minute or two.

   Windows:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

   macOS or Linux:

   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

5. **Answer a few questions.** They come in Portuguese:
   [what each one asks](#the-questions-of-the-installer). At the end it shows the
   **password of the panel**: write it down, it is shown only once.

   Windows:

   ```powershell
   .venv\Scripts\python manage.py instalar --demo
   ```

   macOS or Linux:

   ```bash
   .venv/bin/python manage.py instalar --demo
   ```

6. **Bring in the invented family.** It shows the **password to open the site**.
   This one replaces the family password you chose in step 5.

   Windows:

   ```powershell
   .venv\Scripts\python manage.py load_demo
   ```

   macOS or Linux:

   ```bash
   .venv/bin/python manage.py load_demo
   ```

7. **Start it:**

   Windows:

   ```powershell
   .venv\Scripts\python manage.py servir
   ```

   macOS or Linux:

   ```bash
   .venv/bin/python manage.py servir
   ```

Now open <http://localhost:8000/> in your browser. 🎉

To stop it, press `Ctrl+C` in the terminal. To start it again another day, open the
terminal in the same folder and repeat only step 7.

### The questions of the installer

| It asks | You type |
|---|---|
| *Nome da família* | The name at the top of the site, for example `Família Souza` |
| *Idioma (pt-br ou es)* | `pt-br` for Portuguese or `es` for Spanish |
| *Seu e-mail* | Your e-mail: you will use it to log in to the panel |
| *Senha de visualização* | The password your family will type, 8 characters or more. **You do not see it while you type.** Then once more |

## Make your own family tree

1. **Install it for real.** If `servir` is running, stop it first with `Ctrl+C`. This
   asks the same questions, now in the language you chose, and starts with an empty tree.
   The invented family stays apart.

   Windows:

   ```powershell
   .venv\Scripts\python manage.py instalar
   ```

   macOS or Linux:

   ```bash
   .venv/bin/python manage.py instalar
   ```

2. **Start it:**

   Windows:

   ```powershell
   .venv\Scripts\python manage.py servir
   ```

   macOS or Linux:

   ```bash
   .venv/bin/python manage.py servir
   ```

3. **Open the panel** at <http://localhost:8000/painel/> with your e-mail and the
   password of the panel.

4. **Add yourself, your parents and your grandparents** under *Pessoas* / *Personas*.
   Only the name is required: the rest can wait.

5. **Say who belongs with whom** under *Uniões* / *Uniones*: choose a couple and their
   children. The site works out siblings, grandchildren and cousins.

6. **Choose who is at the centre** of the tree, in the site settings (*configurações
   do site* / *configuración del sitio*).

Then add photos, stories and recipes little by little. The manual explains
[how to fill in the data](manual/the-panel.md#filling-in-the-data) and
[which photos and recordings work](manual/photos-and-recordings.md).

### Keep a copy

This saves the whole family in one file, inside the `backups` folder. Keep it on
another disk: whoever has that file can read everything.

Windows:

```powershell
.venv\Scripts\python manage.py backup
```

macOS or Linux:

```bash
.venv/bin/python manage.py backup
```

## Share it with the family

Start with the first option. You can change later without losing anything.

| Where it lives | Cost | Good for | |
|---|---|---|---|
| **Only your computer** | Free | Filling in the tree calmly | What you already have |
| **Your home Wi-Fi** | Free | Showing it on the phones at home | [How](manual/hosting.md#on-the-home-network) |
| **Your computer, from anywhere** | Free, or a domain (about US$ 10 a year) | Relatives far away, with your computer on | [How](manual/hosting.md#my-computer--cloudflare-tunnel) |
| **Cloudflare Pages** | Free | Relatives far away, with your computer off | [How](manual/cloudflare-pages.md) |
| **A rented server** | From about US$ 5 a month | Always on, and editing from anywhere | [How](manual/hosting.md#paid-server--domain) |

The last three have more steps: ask whoever is handy with computers in your family. On
Cloudflare Pages the family only looks: you edit on your computer and publish again. With
the other two you can also [invite each relative](manual/the-panel.md#inviting-a-relative)
with a QR code or a WhatsApp message, and the site tells them what each person is to them.

## Your data is yours

- Your family lives in the `data` folder, in the place where you run Raízes. Nobody else
  receives it, unless you choose Cloudflare Pages or a rented server: then that company
  keeps the site for you.
- Photos and recordings are shown without their hidden data, such as the place where
  they were taken. The originals are never published.
- Never upload the `data` or `backups` folders, or the `.env` file, to GitHub or
  anywhere public. Git already ignores them.

## If something goes wrong

| What happens | What to do |
|---|---|
| "python" is not recognised | Install Python again, tick **Add python.exe to PATH** if it appears, and open a new terminal |
| "can't open file manage.py" | The terminal is in another folder: go back to step 3 |
| I lost the password of the family | Choose another in the panel, in the site settings |
| I forgot the password of the panel | Use the link on the panel's login page. Without e-mail set up, [the message is saved as a file](manual/email.md) |
| The page does not open | Look at the terminal: `servir` must be running |

Something else? [Open an issue](https://github.com/Viugomendes/RAIZES/issues), without
names, photos or passwords of your family: anybody can read it.

## For those who want more

Raízes is made with Django and SQLite, without a build step. The
**[manual](manual/README.md)** has the servers, the settings, the backups and
[how the code is organised](manual/code.md).

## Licence

Free software, under the [AGPL-3.0](LICENSE). Copyright (C) 2026 Viugomendes.

Use it for your family, change it and share it. If you change the code and let others
use your version over the internet, relatives included, offer them your code under the
same licence: a link to your copy of the repository is enough. Using it unchanged asks
nothing of you.

The font of the titles is [Fraunces](https://github.com/undercasetype/Fraunces), under
the [SIL Open Font License](static/vendor/fraunces/LICENSE.txt).
