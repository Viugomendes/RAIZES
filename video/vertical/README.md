# Vídeo vertical de Raízes (TikTok, Reels, Shorts)

37 segundos, 1080×1920, en español, con voz, subtítulos, música y efectos.
Solo aparece la familia inventada de `demo/`.

| Qué | Dónde |
|---|---|
| Animación y diseño | `herramientas/plantilla.html` |
| Subtítulos y árbol | `herramientas/generar.py` (escribe `index.html`) |
| Guion y voz | `herramientas/voz.py` (Edge TTS, `es-ES-AlvaroNeural`) |
| Música original | `herramientas/musica.py SALIDA.wav` (FluidR3 GM, licencia MIT) |
| Momento de cada efecto | `sonido/eventos.json` |
| Mezcla final | `herramientas/mezclar.sh` (FFmpeg y Real SFX) |
| Capturas del sitio | `herramientas/capturar.cjs` |

Pasos: voz, `generar.py`, `npm run render` (sale sin sonido) y `mezclar.sh`.
En el guion, «GitHub» se escribe «Guit Jab» para que la voz lo pronuncie bien.

Los efectos de `sonido/efectos/` son CC0, encontrados con Openverse; autores y
enlaces en `sonido/creditos-freesound.json`. Los demás vienen de las bibliotecas
de Real SFX. Tipografías: Fraunces e Inter (licencia SIL OFL).
