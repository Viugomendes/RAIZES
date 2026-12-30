[← Manual](README.md)

# Everyday commands and backups

Open a terminal in the project folder (in VS Code: Terminal > New Terminal)
and activate the virtual environment. Do this once in every new terminal:

```powershell
.\.venv\Scripts\Activate.ps1      # Windows
```

```bash
source .venv/bin/activate         # macOS / Linux
```

If PowerShell refuses to run `Activate.ps1`, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and start again from
that line. Or do not activate anything and write `.venv\Scripts\python` instead of
`python` in every command.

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
- `backup` makes one `.zip` with the whole family and the passwords of `.env`,
  and shows where it is. Anyone who has the file can read it: keep it in a
  private place, on another disk if you can. The site may stay open meanwhile.
  It first says which family it saves, the real or the invented one, and the
  name of the file says it too (`raizes-real-...`). For a task that runs alone, add
  `--familia real`: it stops if the invented one is loaded.
- If a photo or recording of the family is not in the `media/` folder, `backup`
  ends with an error and lists what is missing. The rest is saved in a file with
  `incompleta` in its name. Keep the older backups until you find what is missing.
- `restaurar` puts a copy back. Stop `servir` first (`Ctrl+C`). Everything
  becomes as it was in the copy, so a photo added later is no longer there. What
  you had before is saved first, in `backups/antes-de-restaurar-....zip`. If
  something fails, everything goes back to how it was. A copy that lacks a photo
  or recording is refused; to restore it without them, add `--aceitar-incompleta`.
- After `restaurar`, invitations that were not used yet no longer work: invite
  again. The accounts, the devices and the family password are the ones of the
  copy: an account you suspended or a phone you disconnected after it is active
  again, and an old password works again. Check them in the panel. To
  disconnect every phone and computer, add `--desconectar` at the end of the
  command.
- `limpar` only shows a list. `python manage.py limpar --apagar` asks you to
  type a word and then erases those files for good, with their smaller copies in
  `cache/`. The backups you already made, and the sites you already exported or
  published, still have them.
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
stops and lists what needs fixing. If an export fails, the previous site stays
in `dist/`: do not publish it by mistake.

Opened from the disk, the map images may not show (OpenStreetMap refuses
requests that do not come from a website address). With `servir` and on a
host they show normally.

E-mail (for the panel password and "forgot my password") is explained in
[E-mail with Gmail](email.md). Where to put the site for the family
is in [Where to host it](hosting.md).

## Backups in unusual cases

You only need this if something here happens to you:

- **The power went out during `restaurar`:** run the same command again. When
  the site is fine, delete any folder of the project whose name starts with
  `restaurar-`: it holds your family's private data.
- **A file in `backups/` ends in `.part`:** that backup was cut off. Delete it.
- **The copy is from another version of Raízes:** an older one is brought up to
  date by itself. A newer one is refused: update the code first.
- **`media/` was a link to another disk:** the restored photos go to a normal
  `media/` folder. The ones on the other disk are not touched.
- **Something seems to be missing in the copy:** `cache/` (the smaller photos,
  made again when needed) and `emails/` (e-mails written as files) are left out
  on purpose.

## Moving to another place

1. In the old place: `python manage.py backup`. It creates a `.zip` in
   `backups/` with the data folder and `.env`.
2. Copy that `.zip` to the other computer or server (USB stick, `scp`...).
   It holds the family's data and secrets: never send it through public
   places.
3. In the new place, get the code and set up Python (the [Install](installing.md)
   commands up to `pip install`; `instalar` is not needed).
4. Run `python manage.py restaurar path/to/file.zip`. The copy wins: its
   data folder and its `.env` (which family, the secret key, the e-mail)
   take the place of whatever is there. If something was already there (for
   example, an `instalar` run by mistake), it is first saved in
   `backups/antes-de-restaurar-....zip`. Unused invitations are
   cancelled. Add `--desconectar` to also disconnect every device, and check the
   accounts in the panel: somebody suspended after the copy was made is active
   again.
5. Adjust in `.env` what changes with the place (`RAIZES_PUBLIC_URL`,
   `RAIZES_PROXY_HEADER`) and run `servir`.
