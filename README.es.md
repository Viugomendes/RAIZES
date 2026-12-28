<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="manual/images/banner-dark.webp">
    <img src="manual/images/banner-light.webp" alt="Raízes: un árbol genealógico dibujado, con retratos en las ramas" width="100%">
  </picture>
</p>

<p align="center"><strong>El árbol genealógico de tu familia, en vuestra propia web privada.</strong><br>Cada persona tiene su página con su historia, sus fotos y sus recetas. Gratis y vuestro.</p>

<p align="center"><a href="README.md">English</a> · <b>Español</b> · <a href="README.pt-BR.md">Português</a></p>

<p align="center">
  <a href="#pruébalo-en-cinco-minutos">Pruébalo</a> ·
  <a href="#haz-el-árbol-de-tu-familia">Haz el tuyo</a> ·
  <a href="#compártelo-con-la-familia">Compártelo</a> ·
  <a href="manual/README.md">Manual (en inglés)</a>
</p>

![La portada, con el nombre de la familia junto a un árbol de retratos](manual/images/es-home.webp)

## Qué es

Tú apuntas quién es quién. Raízes dibuja el árbol y le hace una página a cada persona.
Tu familia lo abre en el móvil o en el ordenador con una contraseña compartida.

| | |
|---|---|
| 🌳 **El árbol se dibuja solo** | Solo dices quiénes son los padres y las parejas. También caben segundas parejas, adopciones y padrastros. |
| 📖 **Una página por persona** | Su historia, sus fotos, grabaciones de voz, recetas y los lugares de su vida. |
| 📰 **Novedades cada día** | Cumpleaños, «un día como hoy» y un recuerdo cuando no toca nada más. |
| 🗺️ **Un mapa** | Dónde nació, vivió y vive la familia. |
| 🔍 **¿Quién es?** | Una página para las fotos antiguas con alguien a quien nadie reconoce. |
| 🔒 **Privado** | Es vuestro, pide contraseña y no aparece en los buscadores. |

El sitio y su panel están en **español y portugués**. Cada uno elige su idioma con la
bandera de arriba.

<table>
  <tr>
    <td width="50%"><img src="manual/images/es-tree.webp" alt="El árbol de toda la familia, con un retrato en cada círculo"></td>
    <td width="50%"><img src="manual/images/es-person.webp" alt="La página de una persona, con sus datos y sus familiares"></td>
  </tr>
  <tr>
    <td align="center"><b>El árbol</b></td>
    <td align="center"><b>La página de una persona</b></td>
  </tr>
</table>

![Las novedades, el árbol y la página de una persona en el móvil](manual/images/es-phones.webp)

> Todas las personas de estas imágenes son inventadas, y las fotos son dibujos.

## Pruébalo en cinco minutos

Vas a ver el sitio con una familia inventada. No hace falta saber programar: copias
cada recuadro gris, lo pegas y pulsas Intro.

1. **Instala Python** 3.12 o más nuevo desde
   [python.org](https://www.python.org/downloads/). Si el instalador muestra la casilla
   **Add python.exe to PATH**, márcala.

2. **Descarga Raízes:** en [su página de GitHub](https://github.com/Viugomendes/RAIZES),
   pulsa el botón verde **Code** y después **Download ZIP**. Descomprime el archivo.

3. **Abre una terminal en la carpeta descomprimida,** la que tiene el archivo
   `manage.py`. En Windows, haz clic derecho en un hueco vacío de la carpeta y elige
   **Abrir en Terminal**. En un Mac, haz clic derecho en la carpeta y elige **Nuevo
   terminal en la carpeta** (dentro de *Servicios*).

4. **Prepáralo.** Solo la primera vez; tarda uno o dos minutos.

   Windows:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

   macOS o Linux:

   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

5. **Contesta unas preguntas.** Salen en portugués:
   [aquí tienes qué pide cada una](#las-preguntas-del-instalador). Al final enseña la
   **contraseña del panel**: apúntala, solo se muestra una vez.

   Windows:

   ```powershell
   .venv\Scripts\python manage.py instalar --demo
   ```

   macOS o Linux:

   ```bash
   .venv/bin/python manage.py instalar --demo
   ```

6. **Carga la familia inventada.** Enseña la **contraseña para abrir el sitio**, que
   sustituye a la que elegiste para la familia en el paso 5.

   Windows:

   ```powershell
   .venv\Scripts\python manage.py load_demo
   ```

   macOS o Linux:

   ```bash
   .venv/bin/python manage.py load_demo
   ```

7. **Ponlo en marcha:**

   Windows:

   ```powershell
   .venv\Scripts\python manage.py servir
   ```

   macOS o Linux:

   ```bash
   .venv/bin/python manage.py servir
   ```

Ahora abre <http://localhost:8000/> en tu navegador. 🎉

Para pararlo, pulsa `Ctrl+C` en la terminal. Para volver a abrirlo otro día, abre la
terminal en la misma carpeta y repite solo el paso 7.

### Las preguntas del instalador

| Pregunta | Qué escribes |
|---|---|
| *Nome da família* | El nombre que sale arriba del sitio, por ejemplo `Familia García` |
| *Idioma (pt-br ou es)* | `es` para español o `pt-br` para portugués |
| *Seu e-mail* | Tu correo: con él entrarás en el panel |
| *Senha de visualização* | La contraseña que escribirá tu familia, de 8 caracteres o más. **No se ve mientras la escribes.** Luego, otra vez |

## Haz el árbol de tu familia

1. **Instálalo de verdad.** Si `servir` está en marcha, páralo antes con `Ctrl+C`. Hace
   las mismas preguntas, ya en el idioma que elegiste, y empieza con el árbol vacío. La
   familia inventada queda aparte.

   Windows:

   ```powershell
   .venv\Scripts\python manage.py instalar
   ```

   macOS o Linux:

   ```bash
   .venv/bin/python manage.py instalar
   ```

2. **Ponlo en marcha:**

   Windows:

   ```powershell
   .venv\Scripts\python manage.py servir
   ```

   macOS o Linux:

   ```bash
   .venv/bin/python manage.py servir
   ```

3. **Abre el panel** en <http://localhost:8000/painel/> con tu correo y la contraseña
   del panel.

4. **Añádete a ti, a tus padres y a tus abuelos** en *Personas*. Solo el nombre es
   obligatorio: lo demás puede esperar.

5. **Di quién va con quién** en *Uniones*: elige una pareja y sus hijos. El sitio deduce
   los hermanos, los nietos y los primos.

6. **Elige quién está en el centro** del árbol, en *configuración del sitio*.

Después añade fotos, historias y recetas poco a poco. El manual, en inglés, explica
[cómo rellenar los datos](manual/the-panel.md#filling-in-the-data) y
[qué fotos y grabaciones valen](manual/photos-and-recordings.md).

### Guarda una copia

Esto guarda toda la familia en un archivo, dentro de la carpeta `backups`. Llévalo a otro
disco: quien tenga ese archivo puede leerlo todo.

Windows:

```powershell
.venv\Scripts\python manage.py backup
```

macOS o Linux:

```bash
.venv/bin/python manage.py backup
```

## Compártelo con la familia

Empieza por la primera opción. Puedes cambiar más adelante sin perder nada.

| Dónde vive | Precio | Sirve para | |
|---|---|---|---|
| **Solo en tu ordenador** | Gratis | Rellenar el árbol con calma | Es lo que ya tienes |
| **En el wifi de casa** | Gratis | Enseñarlo en los móviles de casa | [Cómo](manual/hosting.md#on-the-home-network) |
| **En tu ordenador, desde cualquier lugar** | Gratis, o un dominio (unos 10 USD al año) | Familiares lejos, con tu ordenador encendido | [Cómo](manual/hosting.md#my-computer--cloudflare-tunnel) |
| **Cloudflare Pages** | Gratis | Familiares lejos, con tu ordenador apagado | [Cómo](manual/cloudflare-pages.md) |
| **Un servidor alquilado** | Desde unos 5 USD al mes | Siempre encendido, y editar desde cualquier lugar | [Cómo](manual/hosting.md#paid-server--domain) |

Las tres últimas tienen más pasos y sus guías están en inglés: pide ayuda a quien se
maneje mejor con los ordenadores en tu familia. En Cloudflare Pages la familia solo mira:
tú editas en tu ordenador y vuelves a publicar. Con las otras dos también puedes
[invitar a cada familiar](manual/the-panel.md#inviting-a-relative) con un código QR o un
mensaje de WhatsApp, y el sitio le dice qué es cada persona para él o ella.

## Tus datos son tuyos

- Tu familia vive en la carpeta `data`, en el lugar donde pongas Raízes en marcha. Nadie
  más la recibe, salvo que elijas Cloudflare Pages o un servidor alquilado: entonces esa
  empresa guarda el sitio por ti.
- Las fotos y grabaciones se enseñan sin sus datos ocultos, como el lugar donde se
  hicieron. Los originales nunca se publican.
- No subas nunca las carpetas `data` o `backups`, ni el archivo `.env`, a GitHub ni a
  ningún sitio público. Git ya los ignora.

## Si algo falla

| Qué pasa | Qué hacer |
|---|---|
| No reconoce «python» | Instala Python otra vez, marca **Add python.exe to PATH** si aparece y abre una terminal nueva |
| «can't open file manage.py» | La terminal está en otra carpeta: vuelve al paso 3 |
| Perdí la contraseña de la familia | Elige otra en el panel, en *configuración del sitio* |
| Olvidé la contraseña del panel | Usa el enlace de la página de entrada del panel. Sin correo configurado, [el mensaje se guarda en un archivo](manual/email.md) |
| La página no abre | Mira la terminal: `servir` tiene que estar en marcha |

¿Otra cosa? [Abre un aviso](https://github.com/Viugomendes/RAIZES/issues), sin nombres,
fotos ni contraseñas de tu familia: lo puede leer cualquiera.

## Para quien quiera más

Raízes está hecho con Django y SQLite, sin nada que compilar. El
**[manual](manual/README.md)**, en inglés, explica los servidores, los ajustes, las copias
y [cómo está organizado el código](manual/code.md).

## Licencia

Software libre, con licencia [AGPL-3.0](LICENSE). Copyright (C) 2026 Viugomendes.

Úsalo para tu familia, cámbialo y compártelo. Si cambias el código y dejas que otros usen
tu versión por internet, familiares incluidos, ofréceles tu código con la misma licencia:
basta un enlace a tu copia del repositorio. Usarlo sin cambios no te obliga a nada.

La letra de los títulos es [Fraunces](https://github.com/undercasetype/Fraunces), con
licencia [SIL Open Font License](static/vendor/fraunces/LICENSE.txt).
