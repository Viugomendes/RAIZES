// Captura las pantallas reales de Raízes con la familia inventada.
// Necesita dos servidores de la demo: 8123 (sin contraseña) y 8124 (con contraseña).
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const A = path.join(__dirname, "..", "assets") + path.sep;
const SITIO = "http://localhost:8123", PUERTA = "http://localhost:8124";

(async () => {
  const b = await chromium.launch();
  const pagina = async (width, height, deviceScaleFactor, url) => {
    const c = await b.newContext({ viewport: { width, height }, deviceScaleFactor, locale: "es-ES", colorScheme: "light" });
    const p = await c.newPage();
    await p.clock.setFixedTime(new Date("2027-03-02T10:00:00")); // cumpleaños de Dalva
    await p.goto(url);
    // Georgia no existe en Linux: Gelasio tiene las mismas medidas.
    await p.addStyleTag({ content: ":root{--font-serif:Gelasio,serif !important}" });
    await p.waitForTimeout(1200);
    return p;
  };
  let p = await pagina(760, 1000, 2, SITIO + "/es/people/dalva-oliveira-1944/");
  await p.evaluate(async () => { const a = document.querySelector("audio"); a.preload = "auto"; a.load(); await new Promise((r) => { a.oncanplaythrough = r; setTimeout(r, 3000); }); a.currentTime = 1.1; });
  await p.waitForTimeout(500);
  await p.screenshot({ path: A + "dalva.png", fullPage: true });
  console.log("dalva", await p.evaluate(() => [...document.querySelectorAll(".page-section, .avatar, audio")].map((e) => { const r = e.getBoundingClientRect(); return [e.tagName, r.x, r.y, r.width, r.height].join(" "); })));

  p = await pagina(390, 860, 3, SITIO + "/es/");
  const barra = await p.evaluate(() => { const e = [...document.querySelectorAll("nav,header,div")].filter((x) => getComputedStyle(x).position === "fixed" && x.getBoundingClientRect().top > 700)[0]; if (!e) return null; const r = e.getBoundingClientRect(); e.dataset.barra = 1; return [e.className, r.y, r.height]; });
  console.log("barra", barra);
  if (barra) {
    await p.screenshot({ path: A + "barra.png", clip: { x: 0, y: barra[1], width: 390, height: barra[2] } });
    await p.addStyleTag({ content: "[data-barra]{visibility:hidden!important}" });
  }
  await p.screenshot({ path: A + "inicio.png", fullPage: true });
  console.log("quien", await p.locator('a[href*="photos/who"]').first().boundingBox());

  p = await pagina(390, 860, 3, PUERTA + "/entrar/?lang=es");
  await p.fill("#enter-name", "Bento");
  await p.evaluate(() => document.activeElement.blur());
  await p.screenshot({ path: A + "clave.png" });
  await p.fill("#enter-password", "aaaaaaaa");
  await p.evaluate(() => document.activeElement.blur());
  await p.screenshot({ path: A + "clave-escrita.png" });
  console.log("clave", await p.locator("#enter-password").boundingBox(), await p.locator("button[type=submit]").boundingBox());

  p = await pagina(1440, 900, 1, SITIO + "/es/tree/");
  fs.writeFileSync(path.join(__dirname, "arbol-original.svg"), await p.evaluate(() => document.querySelector("#family-tree").outerHTML));
  await b.close();
})();
