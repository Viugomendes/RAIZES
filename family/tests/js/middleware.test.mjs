// Tests of the password function (functions/_middleware.js). Run with:
//   node --test family/tests/js/
// The Python tests run them too.
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

import { makeSession, onRequest, resetMemory } from "../../../functions/_middleware.js";

const PASSWORD = "bolo-de-fuba";
const SECRET_PAGE = "<h1>Árvore</h1> página secreta";

function call(path, { method = "GET", cookie = "", body = null, ip = "1.2.3.4", lang = "pt-BR", env = {} } = {}) {
  const headers = new Headers({ "Accept-Language": lang });
  if (ip !== null) {
    headers.set("CF-Connecting-IP", ip);
  }
  if (cookie) {
    headers.set("Cookie", cookie);
  }
  let requestBody;
  if (body) {
    requestBody = new URLSearchParams(body).toString();
    headers.set("Content-Type", "application/x-www-form-urlencoded");
  }
  const request = new Request("https://familia.example" + path, { method, headers, body: requestBody });
  let reached = false;
  const next = async () => {
    reached = true;
    return new Response(SECRET_PAGE, { headers: { "Content-Type": "text/html" } });
  };
  return onRequest({ request, env: { SITE_PASSWORD: PASSWORD, ...env }, next }).then((response) => ({ response, reached: () => reached }));
}

function sessionFrom(response) {
  const header = response.headers.get("Set-Cookie") || "";
  return header.split(";")[0];
}

async function login(password, extra = {}) {
  return call("/__login", { method: "POST", body: { password, next: "/pt-br/tree/" }, ...extra });
}

beforeEach(() => resetMemory());

test("without the cookie the visitor sees only the password page", async () => {
  const { response, reached } = await call("/pt-br/");
  const html = await response.text();

  assert.equal(response.status, 401);
  assert.equal(reached(), false);
  assert.ok(!html.includes("página secreta"));
  assert.ok(html.includes('type="password"'));
  assert.equal(response.headers.get("X-Robots-Tag"), "noindex, nofollow");
});

test("photos and the data file are protected too", async () => {
  for (const path of ["/media/v/480/photos/a.png.jpg", "/data/family.js", "/static/js/tree.js"]) {
    const { response, reached } = await call(path);
    assert.equal(response.status, 401, path);
    assert.equal(reached(), false, path);
  }
});

test("the right password gives a cookie for one year and goes back to the page", async () => {
  const { response } = await login(PASSWORD);
  const cookie = response.headers.get("Set-Cookie");

  assert.equal(response.status, 303);
  assert.equal(response.headers.get("Location"), "/pt-br/tree/");
  assert.match(cookie, /^raizes_session=\d+\.[\w-]+;/);
  assert.match(cookie, /Max-Age=31536000/);
  assert.match(cookie, /HttpOnly/);
  assert.match(cookie, /Secure/);
  assert.match(cookie, /SameSite=Lax/);
  assert.ok(!cookie.includes(PASSWORD));
});

test("with the cookie the pages are delivered", async () => {
  const session = sessionFrom((await login(PASSWORD)).response);
  const { response, reached } = await call("/pt-br/", { cookie: "other=1; " + session });

  assert.equal(response.status, 200);
  assert.equal(reached(), true);
  assert.equal(await response.text(), SECRET_PAGE);
  assert.equal(response.headers.get("X-Robots-Tag"), "noindex, nofollow");
  assert.equal(response.headers.get("Cache-Control"), "private, no-store");
});

test("a wrong password shows an error and gives no cookie", async () => {
  const { response } = await login("errada");

  assert.equal(response.status, 401);
  assert.equal(response.headers.get("Set-Cookie"), null);
  assert.ok((await response.text()).includes("Senha errada"));
});

test("a forged or changed cookie is refused", async () => {
  const session = sessionFrom((await login(PASSWORD)).response);
  const [name, value] = session.split("=");
  const [issued, signature] = value.split(".");
  const changed = (signature[0] === "x" ? "y" : "x") + signature.slice(1); // never the real one
  for (const forged of [`${name}=${Number(issued) + 1}.${signature}`, `${name}=${issued}.${changed}`, `${name}=abc`, `${name}=`]) {
    const { reached } = await call("/pt-br/", { cookie: forged });
    assert.equal(reached(), false, forged);
  }
});

test("changing the password logs everybody out", async () => {
  const session = sessionFrom((await login(PASSWORD)).response);
  const { reached } = await call("/pt-br/", { cookie: session, env: { SITE_PASSWORD: "nova-senha" } });

  assert.equal(reached(), false);
});

test("a cookie older than one year is refused", async () => {
  const old = Math.floor(Date.now() / 1000) - 366 * 24 * 60 * 60;
  const { reached } = await call("/pt-br/", { cookie: `raizes_session=${await makeSession(PASSWORD, old)}` });

  assert.equal(reached(), false);
});

test("after the password the visitor never leaves the site", async () => {
  for (const next of [
    "//evil.example/",
    "https://evil.example/",
    "/\\evil.example",
    "javascript:alert(1)",
    "/\t/evil.example/x",
    "/\n/evil.example/x",
    "/ /evil.example",
    "/\\/evil.example",
  ]) {
    const { response } = await call("/__login", { method: "POST", body: { password: PASSWORD, next } });
    assert.equal(response.headers.get("Location"), "/", next);
  }
});

test("a wrong password does not keep a dangerous return address", async () => {
  const { response } = await call("/__login", { method: "POST", body: { password: "errada", next: "/\t/evil.example/x" } });

  assert.ok((await response.text()).includes('name="next" value="/"'));
});

test("a login that is not a form gets a clean answer", async () => {
  const request = new Request("https://familia.example/__login", { method: "POST", body: "{}", headers: { "Content-Type": "application/json" } });
  const response = await onRequest({ request, env: { SITE_PASSWORD: PASSWORD }, next: async () => new Response("x") });

  assert.equal(response.status, 400);
});

test("non-ASCII return addresses fall back to the start page", async () => {
  const { response } = await call("/__login", { method: "POST", body: { password: PASSWORD, next: "/．/x" } });

  assert.equal(response.status, 303);
  assert.equal(response.headers.get("Location"), "/");
});

test("pages only run the site's own scripts and cannot be framed", async () => {
  const session = sessionFrom((await login(PASSWORD)).response);
  for (const { response } of [await call("/pt-br/"), await call("/pt-br/", { cookie: session })]) {
    const policy = response.headers.get("Content-Security-Policy");
    assert.match(policy, /script-src 'self'/);
    assert.match(policy, /frame-ancestors 'none'/);
    assert.match(policy, /frame-src https:\/\/www\.youtube-nocookie\.com/);
    assert.ok(!policy.includes("unsafe-eval"));
    assert.equal(response.headers.get("X-Frame-Options"), "DENY");
  }
});

test("map images may learn the site address but never the page", async () => {
  const { response } = await call("/pt-br/");

  assert.equal(response.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin");
});

test("ten wrong attempts block even the right password for a while", async () => {
  for (let i = 0; i < 10; i++) {
    assert.equal((await login("errada")).response.status, 401);
  }
  const { response } = await login(PASSWORD);

  assert.equal(response.status, 429);
  assert.equal(response.headers.get("Set-Cookie"), null);
  assert.ok((await response.text()).includes("Muitas tentativas"));
});

test("the limit counts each connection separately", async () => {
  for (let i = 0; i < 10; i++) {
    await login("errada", { ip: "9.9.9.9" });
  }

  assert.equal((await login(PASSWORD, { ip: "5.5.5.5" })).response.status, 303);
});

test("an IPv6 connection is counted by its /64, however it is written", async () => {
  const same = ["2001:db8:0:7::1", "2001:0DB8:0000:0007:ffff:1:2:3", "2001:db8:0:7:0:0:0:9", "2001:db8::7:a:b:c:d"];
  for (let i = 0; i < 10; i++) {
    await login("errada", { ip: same[i % same.length] });
  }

  assert.equal((await login(PASSWORD, { ip: "2001:db8:0:7:abcd::" })).response.status, 429);
  assert.equal((await login(PASSWORD, { ip: "2001:db8:0:8::1" })).response.status, 303);
});

test("an IPv4 address written as IPv6 is the same connection", async () => {
  for (let i = 0; i < 10; i++) {
    await login("errada", { ip: i % 2 ? "::ffff:9.9.9.9" : "::ffff:909:909" });
  }

  assert.equal((await login(PASSWORD, { ip: "9.9.9.9" })).response.status, 429);
  assert.equal((await login(PASSWORD, { ip: "::ffff:9.9.9.8" })).response.status, 303);
});

test("a missing or strange address is limited too", async () => {
  for (const ip of [null, "not:an:address"]) {
    for (let i = 0; i < 10; i++) {
      assert.equal((await login("errada", { ip })).response.status, 401);
    }
    assert.equal((await login(PASSWORD, { ip })).response.status, 429);
  }
});

test("a correct password clears the wrong attempts", async () => {
  for (let i = 0; i < 9; i++) {
    await login("errada");
  }
  await login(PASSWORD);
  for (let i = 0; i < 9; i++) {
    await login("errada");
  }

  assert.equal((await login(PASSWORD)).response.status, 303);
});

// A KV store kept in memory, that takes a moment to answer like the real one.
function fakeKV() {
  const store = new Map();
  const ttl = new Map();
  const wait = () => new Promise((resolve) => setTimeout(resolve, 5));
  return {
    store,
    ttl,
    get: async (key) => {
      await wait();
      return store.has(key) ? JSON.parse(store.get(key)) : null;
    },
    put: async (key, value, options) => {
      await wait();
      store.set(key, value);
      ttl.set(key, options?.expirationTtl);
    },
    delete: async (key) => store.delete(key),
  };
}

test("the counter uses the KV store when there is one", async () => {
  const kv = fakeKV();
  await login("errada", { env: { RAIZES_KV: kv } });

  assert.equal(JSON.parse(kv.store.get("failures:1.2.3.4")).count, 1);
});

test("attempts sent all at once are limited too", async () => {
  for (const env of [{}, { RAIZES_KV: fakeKV() }]) {
    resetMemory();
    const answers = await Promise.all(Array.from({ length: 200 }, () => login("errada", { env })));
    const checked = answers.filter(({ response }) => response.status === 401);
    const refused = answers.filter(({ response }) => response.status === 429);

    assert.equal(checked.length, 10);
    assert.equal(refused.length, 190);
    assert.equal((await login(PASSWORD, { env })).response.status, 429);
  }
});

test("a new instance reads from KV that the connection is blocked", async () => {
  const env = { RAIZES_KV: fakeKV() };
  for (let i = 0; i < 10; i++) {
    await login("errada", { env });
  }
  resetMemory(); // another instance: it remembers nothing

  assert.equal((await login(PASSWORD, { env })).response.status, 429);
});

test("an instance blocks by itself while KV still answers with an old count", async () => {
  const kv = fakeKV();
  kv.get = async () => null; // KV can take a minute to show a change
  for (let i = 0; i < 10; i++) {
    await login("errada", { env: { RAIZES_KV: kv } });
  }

  assert.equal(JSON.parse(kv.store.get("failures:1.2.3.4")).count, 10);
  assert.equal((await login(PASSWORD, { env: { RAIZES_KV: kv } })).response.status, 429);
});

test("when KV fails the password still works and wrong ones are still limited", async () => {
  const fail = async () => {
    throw new Error("KV daily quota exceeded");
  };
  const allFails = { get: fail, put: fail, delete: fail };
  const onlyReads = { ...fakeKV(), put: fail, delete: fail }; // each quota runs out on its own
  for (const kv of [allFails, onlyReads]) {
    resetMemory();
    const env = { RAIZES_KV: kv };
    assert.equal((await login(PASSWORD, { env })).response.status, 303);
    for (let i = 0; i < 10; i++) {
      assert.equal((await login("errada", { env })).response.status, 401);
    }
    assert.equal((await login(PASSWORD, { env })).response.status, 429);
  }
});

test("a KV that never answers does not hold the login", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const never = () => new Promise(() => {});
  const working = { get: async () => null, put: async () => {}, delete: async () => {} };
  for (const broken of ["get", "put", "delete"]) {
    resetMemory();
    const env = { RAIZES_KV: { ...working, [broken]: never } };
    for (const [password, status] of [["errada", 401], [PASSWORD, 303]]) {
      let answer = null;
      login(password, { env }).then(({ response }) => (answer = response.status));
      for (let i = 0; i < 100 && answer === null; i++) {
        await new Promise((resolve) => setImmediate(resolve));
        t.mock.timers.tick(100);
      }
      assert.equal(answer, status, `${broken} / ${password}`);
    }
  }
});

test("no timer is left behind when KV answers", async (t) => {
  const started = t.mock.method(globalThis, "setTimeout");
  const cleared = t.mock.method(globalThis, "clearTimeout");
  await login("errada", { env: { RAIZES_KV: { get: async () => null, put: async () => {} } } });

  const timers = started.mock.calls.map((call) => call.result);
  assert.equal(timers.length, 2);
  assert.deepEqual(cleared.mock.calls.map((call) => call.arguments[0]), timers);
});

test("a failed KV read never lowers the count the instances share", async () => {
  const kv = fakeKV();
  const env = { RAIZES_KV: kv };
  for (let i = 0; i < 10; i++) {
    await login("errada", { env });
  }
  resetMemory();
  const failedRead = async () => {
    throw new Error("KV is down");
  };
  await login("errada", { env: { RAIZES_KV: { ...kv, get: failedRead } } });
  resetMemory();

  assert.equal((await login(PASSWORD, { env })).response.status, 429);
});

test("the block ends after 15 minutes, in memory and in KV", async (t) => {
  const start = 1_800_000_000_000;
  t.mock.timers.enable({ apis: ["Date"], now: start });
  const env = { RAIZES_KV: fakeKV() };
  const inMemory = () => login(PASSWORD);
  const inKV = () => {
    resetMemory();
    return login(PASSWORD, { env });
  };
  for (const [tryAgain, extra] of [[inMemory, {}], [inKV, { env }]]) {
    resetMemory();
    t.mock.timers.setTime(start);
    for (let i = 0; i < 10; i++) {
      await login("errada", extra);
    }
    t.mock.timers.setTime(start + 899_000);
    assert.equal((await tryAgain()).response.status, 429);
    t.mock.timers.setTime(start + 900_000);
    assert.equal((await tryAgain()).response.status, 303);
  }
});

test("KV erases the count by itself, after the block ends", async () => {
  const kv = fakeKV();
  await login("errada", { env: { RAIZES_KV: kv } });

  assert.ok(kv.ttl.get("failures:1.2.3.4") >= 15 * 60);
});

test("a correct password clears the count in KV", async () => {
  const kv = fakeKV();
  await login("errada", { env: { RAIZES_KV: kv } });
  await login(PASSWORD, { env: { RAIZES_KV: kv } });

  assert.equal(kv.store.size, 0);
});

test("an instance that already blocks a connection leaves KV alone", async () => {
  for (let i = 0; i < 10; i++) {
    await login("errada");
  }
  const used = [];
  const note = (name) => async () => {
    used.push(name);
    return null;
  };
  await login("errada", { env: { RAIZES_KV: { get: note("get"), put: note("put"), delete: note("delete") } } });

  assert.deepEqual(used, []);
});

test("the memory keeps 10,000 connections and forgets only the oldest", async () => {
  for (const ip of ["7.7.7.7", "8.8.8.8"]) {
    for (let i = 0; i < 10; i++) {
      await login("errada", { ip });
    }
  }
  const others = Array.from({ length: 9999 }, (_, i) => `10.0.${i >> 8}.${i & 255}`);
  await Promise.all(others.map((ip) => login("errada", { ip })));

  assert.equal((await login(PASSWORD, { ip: "8.8.8.8" })).response.status, 429);
  assert.equal((await login(PASSWORD, { ip: "7.7.7.7" })).response.status, 303);
});

test("without SITE_PASSWORD nothing is shown", async () => {
  const request = new Request("https://familia.example/pt-br/");
  let reached = false;
  const response = await onRequest({ request, env: {}, next: async () => { reached = true; return new Response("x"); } });

  assert.equal(response.status, 503);
  assert.equal(reached, false);
});

test("robots.txt is public and says no", async () => {
  const { response, reached } = await call("/robots.txt");

  assert.equal(reached(), true);
  assert.equal(response.headers.get("X-Robots-Tag"), "noindex, nofollow");
});

test("the password page speaks Spanish to Spanish browsers", async () => {
  const { response } = await call("/es/", { lang: "es-ES,es;q=0.9" });

  assert.ok((await response.text()).includes("Contraseña"));
});

test("other browsers get the language of the site", async () => {
  const cases = [
    ["de-DE,de;q=0.9", "es", "Contraseña"],
    ["", "ES", "Contraseña"],
    ["pt-BR", "es", "Senha"],
    ["es-MX", "pt-br", "Contraseña"],
    ["de-DE", "pt-br", "Senha"],
    ["de-DE", undefined, "Senha"],
  ];
  for (const [lang, SITE_LANGUAGE, expected] of cases) {
    const { response } = await call("/", { lang, env: { SITE_LANGUAGE } });
    assert.ok((await response.text()).includes(`>${expected}</label>`), `${lang} / ${SITE_LANGUAGE}`);
  }
});

test("logging out removes the cookie", async () => {
  const { response } = await call("/__logout");

  assert.equal(response.status, 303);
  assert.match(response.headers.get("Set-Cookie"), /raizes_session=; Max-Age=0/);
});

test("the address asked for is kept through the password page", async () => {
  const { response } = await call("/es/people/lia-carvalho-1996/?x=1");

  assert.ok((await response.text()).includes('name="next" value="/es/people/lia-carvalho-1996/?x=1"'));
});
