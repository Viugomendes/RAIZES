[← Manual](README.md)

# Installing and updating

If you already did the [Quick start](../README.md#try-it-in-five-minutes), go
straight to `instalar` below. Otherwise, get the project folder as explained
there. In a terminal inside it, create a virtual environment and install the
packages:

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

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
`python manage.py load_demo` (see the [Quick start](../README.md#try-it-in-five-minutes)).

To bring a family that already exists on another computer, do not run
`instalar`: see [Moving to another place](everyday.md#moving-to-another-place).

## Updating an older installation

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
