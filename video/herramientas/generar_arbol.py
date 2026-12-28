"""Convierte el árbol real (arbol-original.svg) en la escena 2 del vídeo.

    python herramientas/generar_arbol.py
"""
import re
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
svg = (RAIZ / "herramientas/arbol-original.svg").read_text(encoding="utf-8")

def generacion(y):
    for indice, tope in enumerate((170, 446, 622, 898, 1074)):
        if y < tope:
            return indice
    return 5

svg = re.sub(r"<title>.*?</title>", "", svg, flags=re.S)
svg = re.sub(r"/media/v/128/people/([\w-]+\.png)\.jpg", r"assets/caras/\1", svg)
svg = svg.replace("url(#round)", "url(#redondo)").replace('id="round"', 'id="redondo"')
svg = re.sub(r"<svg[^>]*>", '<svg id="arbol" viewBox="-1236 -40 1973 1374" width="1973" height="1374" xmlns="http://www.w3.org/2000/svg">', svg, count=1)
# Las bandas de las generaciones llegan hasta los bordes de la pantalla.
svg = re.sub(r'<rect x="-1236" (y="[^"]+") width="1973"', r'<rect x="-3236" \1 width="5973"', svg)

personas = Counter()
def persona(m):
    clase, ident, cuerpo = m.group(1), m.group(2), m.group(3)
    cx, cy = re.search(r'class="dot" cx="([^"]+)" cy="([^"]+)"', cuerpo).groups()
    g = generacion(float(cy)); personas[g] += 1
    return f'<g class="{clase} g{g}" id="p-{ident}" data-svg-origin="{cx} {cy}">{cuerpo}</g>'
svg = re.sub(r'<a class="([^"]+)"[^>]*data-id="([^"]+)">(.*?)</a>', persona, svg, flags=re.S)

def linea(m):
    tipo, d = m.groups()
    y = float(re.findall(r"[-\d.]+", d)[-1])
    largo = ' pathLength="100"' if tipo == "biological" else ""
    return f'<path class="child-line {tipo} g{generacion(y)}"{largo} d="{d}"'
svg = re.sub(r'<path class="child-line (\w+)" d="([^"]+)"', linea, svg)

def union(m):
    y = float(re.findall(r"-?[\d.]+", re.search(r'(?: d| points)="([^"]+)"| y1="([^"]+)"', m.group(0)).group(0))[1])
    return m.group(0).replace('class="union-line', f'class="union-line g{generacion(y)}', 1)
svg = re.sub(r'<(?:path|polyline|line)[^>]*class="union-line[^>]*>', union, svg)
svg = re.sub(r'<(\w+) class="union-node"([^>]*)>', lambda m: f'<{m.group(1)} class="union-node g{generacion(float(re.findall(r"-?[0-9.]+", m.group(2))[1]))}"{m.group(2)}>', svg)

print("personas por generación:", sorted(personas.items()), sum(personas.values()))
plantilla = (RAIZ / "herramientas/2-arbol.plantilla.html").read_text(encoding="utf-8")
(RAIZ / "compositions/2-arbol.html").write_text(plantilla.replace("<!-- ARBOL -->", re.sub(r"\n\s*\n+", "\n", svg)), encoding="utf-8")
