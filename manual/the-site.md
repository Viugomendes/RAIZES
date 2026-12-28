[← Manual](README.md)

# What the site has

| Page | What it does |
|---|---|
| News | An automatic board: birthdays this week, "on this day", "in memory", a memory of the day and what is new on the site. The browser works it out each day, so there is no need to republish. At the top, the name of the family beside a tree drawn with some of its portraits (the central person in the middle). Below, an endless strip with all the family's photos, in a new random order on every visit. |
| Tree | The whole family, with each person's photo in the circle. On a computer it opens on the whole family; on a phone (upright or on its side), on the central person, with names large enough to read ("Whole family" shows everybody). Zoom with Ctrl + mouse wheel, two fingers or the buttons; "Full screen" gives the tree the whole screen. On a person's page, "See in the tree" opens the tree at that person. |
| Tree > Map | All the family's places, with a filter by generation. Zooms like the tree. Under the map, a list of the same places with the people of each one. |
| Search | The magnifier in the header opens a search right there, with names appearing as you type. There is also a full search page with filters: name, year, place, distance, generation, living or deceased, occupation, tag, and whether the person has photos, an interview or a recipe. On a phone, touch "More filters" to see them. The search runs in the browser and needs JavaScript. |
| Person page | Ten sections (basic data, eight story sections, and gallery and places), with photos, recordings, recipes and a personal map. |
| Who is this? | Photos with someone who has not been identified yet. |

The button beside the title stops the strip of photos. It also stops while the
mouse or a finger is on it, or while the keyboard is on one of its photos, and
a finger can slide it to either side. With fewer than 4 photos, or when the
device asks for reduced motion, it stays still and scrolls by hand.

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

## The header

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
