import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { signieren } from "../src/signatur.js";

const ENV = { FREIGABE_SECRET: "geheim", GITHUB_TOKEN: "tok", REPO: "gunnarmech/streamer-clips" };
const ZUSTAND_URL = "https://raw.githubusercontent.com/gunnarmech/streamer-clips/zustand/clips.json";

function stubFetch(zustand) {
  const aufrufe = [];
  globalThis.fetch = async (url, opts = {}) => {
    aufrufe.push({ url: String(url), opts });
    if (String(url) === ZUSTAND_URL) {
      return new Response(JSON.stringify(zustand ?? { clips: {} }), { status: 200 });
    }
    return new Response(null, { status: 204 });
  };
  return aufrufe;
}

const anfrage = (pfad, methode = "GET") => new Request("https://w.example" + pfad, { method: methode });

test("signatur-vektoren", async () => {
  assert.equal(await signieren("freigabe", "AwkwardHelplessSalamanderSwiftRage", "geheim"), "8ba0e98d770ca14436ffdaa5a1321077");
  assert.equal(await signieren("heute", "2026-11-30", "geheim"), "f10f12f1aae27fed6ed9bf97f850b935");
});

test("falsche-signatur-403", async () => {
  const aufrufe = stubFetch();
  const antwort = await worker.fetch(anfrage("/freigabe?clip=abc&sig=00000000000000000000000000000000", "POST"), ENV);
  assert.equal(antwort.status, 403);
  assert.equal(aufrufe.length, 0);
  const ohne = await worker.fetch(anfrage("/freigabe?clip=abc", "POST"), ENV);
  assert.equal(ohne.status, 403);
  assert.equal(aufrufe.length, 0);
});

const MARKER_URL = "https://api.github.com/repos/gunnarmech/streamer-clips/contents/freigaben/abc_1-X";
const DISPATCH_URL = "https://api.github.com/repos/gunnarmech/streamer-clips/actions/workflows/upload.yml/dispatches";

test("freigabe-marker-dann-dispatch", async () => {
  const aufrufe = stubFetch();
  const sig = await signieren("freigabe", "abc_1-X", "geheim");
  const antwort = await worker.fetch(anfrage(`/freigabe?clip=abc_1-X&sig=${sig}`, "POST"), ENV);
  assert.equal(antwort.status, 200);
  assert.match(await antwort.text(), /Freigegeben, kommt in 2 bis 3 Minuten ins Postfach/);
  assert.equal(aufrufe.length, 2);
  // Reihenfolge: erst Marker, dann Dispatch
  assert.equal(aufrufe[0].url, MARKER_URL);
  assert.equal(aufrufe[0].opts.method, "PUT");
  const marker = JSON.parse(aufrufe[0].opts.body);
  assert.equal(marker.branch, "zustand");
  assert.equal(marker.message, "Freigabe abc_1-X");
  assert.ok(!Number.isNaN(Date.parse(atob(marker.content))));
  assert.equal(aufrufe[0].opts.headers.Authorization, "Bearer tok");
  assert.equal(aufrufe[1].url, DISPATCH_URL);
  assert.equal(aufrufe[1].opts.method, "POST");
  assert.deepEqual(JSON.parse(aufrufe[1].opts.body), { ref: "main", inputs: { clip_id: "abc_1-X" } });
  assert.equal(aufrufe[1].opts.headers.Authorization, "Bearer tok");
  assert.equal(aufrufe[1].opts.headers.Accept, "application/vnd.github+json");
  assert.equal(aufrufe[1].opts.headers["User-Agent"], "streamer-clips");
});

test("freigabe-marker-existiert-schon-ist-kein-fehler", async () => {
  for (const status of [422, 409]) {
    const aufrufe = [];
    globalThis.fetch = async (url, opts = {}) => {
      aufrufe.push(String(url));
      return String(url) === MARKER_URL ? new Response("{}", { status }) : new Response(null, { status: 204 });
    };
    const sig = await signieren("freigabe", "abc_1-X", "geheim");
    const antwort = await worker.fetch(anfrage(`/freigabe?clip=abc_1-X&sig=${sig}`, "POST"), ENV);
    assert.equal(antwort.status, 200);
    assert.ok(aufrufe.includes(DISPATCH_URL));
  }
});

test("freigabe-409-wird-einmal-wiederholt", async () => {
  const markerStatus = [409, 201];
  const aufrufe = [];
  globalThis.fetch = async (url) => {
    aufrufe.push(String(url));
    return String(url) === MARKER_URL ? new Response("{}", { status: markerStatus.shift() }) : new Response(null, { status: 204 });
  };
  const sig = await signieren("freigabe", "abc_1-X", "geheim");
  const antwort = await worker.fetch(anfrage(`/freigabe?clip=abc_1-X&sig=${sig}`, "POST"), ENV);
  assert.equal(antwort.status, 200);
  assert.equal(aufrufe.filter((u) => u === MARKER_URL).length, 2);
});

test("freigabe-marker-fehler-502-ohne-dispatch", async () => {
  const aufrufe = [];
  globalThis.fetch = async (url) => {
    aufrufe.push(String(url));
    return new Response("secret detail", { status: 401 });
  };
  const sig = await signieren("freigabe", "abc_1-X", "geheim");
  const antwort = await worker.fetch(anfrage(`/freigabe?clip=abc_1-X&sig=${sig}`, "POST"), ENV);
  assert.equal(antwort.status, 502);
  assert.doesNotMatch(await antwort.text(), /secret|tok/);
  assert.deepEqual(aufrufe, [MARKER_URL]);
});

test("freigabe-marker-netzfehler-502", async () => {
  globalThis.fetch = async () => {
    throw new Error("netz secret");
  };
  const sig = await signieren("freigabe", "abc", "geheim");
  const antwort = await worker.fetch(anfrage(`/freigabe?clip=abc&sig=${sig}`, "POST"), ENV);
  assert.equal(antwort.status, 502);
  assert.doesNotMatch(await antwort.text(), /secret/);
});

test("freigabe-dispatch-fehler-502-ohne-details", async () => {
  globalThis.fetch = async (url) =>
    String(url).includes("/contents/")
      ? new Response("{}", { status: 201 })
      : new Response("secret detail", { status: 401 });
  const sig = await signieren("freigabe", "abc", "geheim");
  const antwort = await worker.fetch(anfrage(`/freigabe?clip=abc&sig=${sig}`, "GET"), ENV);
  assert.equal(antwort.status, 502);
  assert.doesNotMatch(await antwort.text(), /secret|tok/);
});

test("ungueltige-clip-id", async () => {
  const aufrufe = stubFetch();
  const sig = await signieren("freigabe", "a/b", "geheim");
  const antwort = await worker.fetch(anfrage(`/freigabe?clip=a%2Fb&sig=${sig}`, "POST"), ENV);
  assert.equal(antwort.status, 400);
  assert.equal(aufrufe.length, 0);
});

test("heute-liste", async () => {
  const zustand = {
    clips: {
      a: { status: "gemeldet", titel: "Erster <b>Clip</b>", views: 10, heiss: false, asset_url: "https://v/a.mp4", gemeldet_am: "2026-11-30T10:00:00+01:00", login: "x" },
      b: { status: "gemeldet", titel: "Zweiter", views: 99, heiss: true, asset_url: "https://v/b.mp4", gemeldet_am: "2026-11-30T09:00:00+01:00", login: "x" },
      c: { status: "hochgeladen", titel: "Dritter", views: 50, heiss: false, asset_url: "https://v/c.mp4", gemeldet_am: "2026-11-30T08:00:00+01:00", login: "x" },
      e: { status: "verarbeitung", titel: "Fuenfter", views: 40, heiss: false, asset_url: "https://v/e.mp4", gemeldet_am: "2026-11-30T07:00:00+01:00", login: "x" },
      f: { status: "fehler", titel: "Sechster", views: 30, heiss: false, asset_url: "https://v/f.mp4", gemeldet_am: "2026-11-30T06:00:00+01:00", login: "x" },
      d: { status: "gemeldet", titel: "Anderer Tag", views: 500, heiss: false, asset_url: "https://v/d.mp4", gemeldet_am: "2026-11-29T23:30:00+01:00", login: "x" },
    },
  };
  stubFetch(zustand);
  const sig = await signieren("heute", "2026-11-30", "geheim");
  const antwort = await worker.fetch(anfrage(`/heute?d=2026-11-30&sig=${sig}`), ENV);
  assert.equal(antwort.status, 200);
  const html = await antwort.text();
  assert.equal((html.match(/<article/g) || []).length, 5);
  assert.equal((html.match(/<form/g) || []).length, 2);
  assert.equal((html.match(/im Postfach/g) || []).length, 2);
  assert.equal((html.match(/fehlgeschlagen/g) || []).length, 1);
  assert.doesNotMatch(html, /Anderer Tag/);
  assert.match(html, /im Postfach/);
  assert.match(html, /HEISS/);
  assert.match(html, /Erster &lt;b&gt;Clip&lt;\/b&gt;/);
  assert.ok(html.indexOf("Zweiter") < html.indexOf("Dritter") && html.indexOf("Dritter") < html.indexOf("Erster"));
  const sigB = await signieren("freigabe", "b", "geheim");
  assert.ok(html.includes(`/freigabe?clip=b&amp;sig=${sigB}`));
});

test("heute-falsche-signatur-403", async () => {
  const aufrufe = stubFetch();
  const antwort = await worker.fetch(anfrage("/heute?d=2026-11-30&sig=deadbeef"), ENV);
  assert.equal(antwort.status, 403);
  assert.equal(aufrufe.length, 0);
});

test("unbekannter-pfad-404", async () => {
  const antwort = await worker.fetch(anfrage("/nix"), ENV);
  assert.equal(antwort.status, 404);
});
