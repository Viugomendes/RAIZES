[← Manual](README.md)

# Settings, and invented or real family

The `.env` file (created by itself on the first run, and ignored by Git)
says which family is loaded. See the template in [.env.example](../.env.example),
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
