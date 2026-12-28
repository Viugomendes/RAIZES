[← Manual](README.md)

# How the code is organised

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
| `family/home_hero.py` | The drawn tree at the top of the News |
| `family/tree_layout.py` | The skeleton of the tree: where each person goes |
| `family/tree_skin.py` | The skin of the tree: colours, shapes and lines |
| `family/export.py` | The static export to `dist/` |
| `family/site_data.py` | The data the browser reads (`data/family.js`) |
| `family/images.py` | The clean copies of the photos and recordings |
| `family/recordings/` | Takes the hidden data out of the recordings (one file for each format) |
| `static/js/` | News board, search, maps, tree and the kinship rules in the browser |
| `functions/_middleware.js` | The password on Cloudflare |
| `demo/family.toml` | The invented family |
| `family/demo_art.py` | Draws the portraits and photos of the invented family |
| `locale/` | The interface texts in Portuguese and Spanish |
