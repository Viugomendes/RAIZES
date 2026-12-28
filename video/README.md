# Vídeo de presentación de Raízes

Vídeo de 50 segundos (1920×1080, español) hecho con
[HyperFrames](https://github.com/heygen-com/hyperframes). Solo aparece la
familia inventada de `demo/`.

| Escena | Archivo |
|---|---|
| 1. La foto sin nombres | `compositions/1-foto.html` |
| 2. Crece el árbol | `herramientas/2-arbol.plantilla.html` (genera `compositions/2-arbol.html`) |
| 3. La página de una persona | `compositions/3-persona.html` |
| 4. El teléfono | `compositions/4-movil.html` |
| 5. Vuelve la foto | `compositions/5-pregunta.html` |
| 6. Cierre | `compositions/6-cierre.html` |

Para cambiar un texto, edítalo en el archivo de su escena. Después, en esta
carpeta (hacen falta Node.js y FFmpeg):

```
npm run dev       # verlo en el navegador
npm run render    # generar el MP4
```

- Las pantallas son capturas reales (`herramientas/capturar.cjs`). Para el
  vídeo se tradujeron al español algunos textos de la familia inventada, y el
  fondo del mapa, que salió sin imágenes, se aclaró a mano en `dalva.png`.
- La música es una pieza original (`herramientas/musica.py`), con los
  instrumentos de FluidR3 GM (licencia MIT).
- Tipografías: Gelasio e Inter (licencia SIL OFL).

El vídeo vertical para móvil, con voz y subtítulos, está en [`vertical/`](vertical/).
