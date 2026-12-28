"""Monta index.html: mete el árbol real, el dibujo de la portada y los subtítulos en plantilla.html.

    python herramientas/generar.py
"""
import re
from pathlib import Path
R = Path(__file__).resolve().parent
svg = (R / "arbol-original.svg").read_text(encoding="utf-8")
svg = re.sub(r"<title>.*?</title>", "", svg, flags=re.S)
svg = re.sub(r"/media/v/128/people/([\w-]+\.png)\.jpg", r"assets/caras/\1", svg)
svg = svg.replace("url(#round)", "url(#redondo)").replace('id="round"', 'id="redondo"')
svg = re.sub(r"<svg[^>]*>", '<svg id="arbol" viewBox="-1236 -40 1973 1374" width="1973" height="1374" xmlns="http://www.w3.org/2000/svg">', svg, count=1)
svg = re.sub(r'<rect x="-1236" (y="[^"]+") width="1973"', r'<rect x="-3236" \1 width="5973"', svg)
def persona(m):
    clase, ident, cuerpo = m.groups()
    cx, cy, r = re.search(r'class="dot" cx="([^"]+)" cy="([^"]+)" r="([^"]+)"', cuerpo).groups()
    return (f'<g class="{clase} persona-v" id="p-{ident}" data-cx="{cx}" data-cy="{cy}" data-svg-origin="{cx} {cy}">'
            f'<circle class="hueco" cx="{cx}" cy="{cy}" r="{r}"></circle><g class="cuerpo" data-svg-origin="{cx} {cy}">{cuerpo}</g></g>')
svg, n = re.subn(r'<a class="([^"]+)"[^>]*data-id="([^"]+)">(.*?)</a>', persona, svg, flags=re.S)
print("personas:", n, "| grupos:", re.findall(r'<g class="([\w -]+)">', svg)[:8])

hero = (R / "portada-original.svg").read_text(encoding="utf-8")
hero = re.sub(r"/media/v/320/people/([\w-]+\.png)\.jpg", r"assets/caras/\1", hero)
def hoja(m):
    cx, cy = re.search(r'cx="([^"]+)" cy="([^"]+)"', m.group(1)).groups()
    quien = ' id="hoja-dalva"' if "dalva" in m.group(2) else ""
    return f'<g class="hoja"{quien} data-svg-origin="{cx} {cy}">{m.group(1)}{m.group(2)}</g>'
hero, h = re.subn(r'(<circle class="hero-leaf"[^>]*></circle>)\s*(<image[^>]*></image>)', hoja, hero)
print("caras en la portada:", h)

# Tiempos de Whisper; nombres corregidos a mano (Raízes, GitHub, 1961).
SUBS = [(0, 1.0, "Esta foto está"), (1.0, 2.0, "perdiendo los *nombres*"),
        (2.4, 4.1, "En *1961*,"), (4.15, 5.55, "todos sabían *quiénes eran*"), (5.75, 7.25, "Hoy, *casi nadie*"),
        (7.7, 8.65, "*Raízes* guarda"), (8.65, 9.85, "a tu familia en un *árbol*"),
        (10.0, 10.68, "*Abuelos*"), (10.7, 11.28, "*hijos*"), (11.3, 11.92, "*nietos*"), (11.95, 13.3, "cada uno *en su sitio*"),
        (13.68, 15.4, "Cada persona tiene *su página*"), (16.2, 17.05, "Sus *fotos*"), (17.1, 17.92, "su *historia*"),
        (17.95, 19.45, "hasta lo que *siempre repite*"), (19.8, 20.72, "Y es *privado*"), (20.75, 22.1, "solo entra *tu familia*"),
        (22.45, 23.6, "¿Y ella?"), (23.88, 25.3, "*¿Quién* es?"), (25.95, 27.05, "Es *Dalva*"), (27.15, 28.4, "La *abuela*"),
        (28.6, 30.25, "Que no se pierda *ningún nombre*"), (30.42, 32.2, "Raízes es *gratis*"), (32.58, 33.9, "Búscalo en *GitHub*")]
subs = "\n  ".join(f'<div class="sub"{' style="opacity:1"' if not a else ''} data-de="{a}" data-a="{b}"><span>{re.sub(r"[*](.+?)[*]", r"<b>\1</b>", t)}</span></div>' for a, b, t in SUBS)
t = (R / "plantilla.html").read_text(encoding="utf-8")
t = t.replace("<!-- ARBOL -->", re.sub(r"\n\s*\n+", "\n", svg)).replace("<!-- PORTADA -->", hero).replace("<!-- SUBS -->", subs)
(R.parent / "index.html").write_text(t, encoding="utf-8")
