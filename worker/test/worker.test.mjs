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

test("heute-liste: verworfener Clip bekommt keinen Freigabe-Knopf", async () => {
  stubFetch({
    clips: {
      v: { status: "verworfen", titel: "Verworfen", views: 5, heiss: false, gemeldet_am: "2026-11-30T10:00:00+01:00", login: "x" },
    },
  });
  const sig = await signieren("heute", "2026-11-30", "geheim");
  const html = await (await worker.fetch(anfrage(`/heute?d=2026-11-30&sig=${sig}`), ENV)).text();
  assert.equal((html.match(/<article/g) || []).length, 1);
  assert.equal((html.match(/<form/g) || []).length, 0);
  assert.match(html, /<p>verworfen<\/p>/);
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

// ---- Ranking-Seiten (Task 8) ----

const RANKINGS_URL = "https://raw.githubusercontent.com/gunnarmech/streamer-clips/zustand/rankings.json";
const RANKING_DISPATCH_URL = "https://api.github.com/repos/gunnarmech/streamer-clips/actions/workflows/ranking.yml/dispatches";

function clipEintrag(id, views, kurz) {
  return { id, titel: `Titel ${id}`, views, thumbnail_url: `https://t.example/${id}.jpg`, dauer: 30, kurztitel: kurz };
}

function rankingEintrag(extra = {}) {
  return {
    login: "x", format: "rage", titel: "Top 5 X Rage Momente", teil: 1, jahr: null, status: "vorgeschlagen",
    erstellt: "2026-12-09T10:00:00+01:00",
    plaetze: ["c1", "c2", "c3", "c4", "c5"].map((id, i) => clipEintrag(id, 100 * (i + 1), `Kurz ${id}`)),
    ersatz: [clipEintrag("e1", 50, "Ersatz eins"), clipEintrag("e2", 40, "Ersatz zwei")],
    ...extra,
  };
}

function stubRankings(rankings) {
  const aufrufe = [];
  globalThis.fetch = async (url, opts = {}) => {
    aufrufe.push({ url: String(url), opts });
    if (String(url) === RANKINGS_URL) return new Response(JSON.stringify(rankings), { status: 200 });
    return new Response(null, { status: 204 });
  };
  return aufrufe;
}

function formular(felder) {
  const kopf = { "Content-Type": "application/x-www-form-urlencoded" };
  return { method: "POST", headers: kopf, body: new URLSearchParams(felder).toString() };
}

// Gueltiges Formular: Zeile i zeigt Platz 5-i, Clip c(i+1).
function gueltigeFelder(extra = {}) {
  const f = {};
  for (let i = 0; i < 5; i++) {
    f[`clip_${i}`] = `c${i + 1}`;
    f[`platz_${i}`] = String(5 - i);
    f[`kurz_${i}`] = `Kurz c${i + 1}`;
  }
  return { ...f, ...extra };
}

async function rendernAnfrage(id, felder, geheimnis = "geheim") {
  const sig = await signieren("ranking", id, geheimnis);
  return new Request(`https://w.example/rendern?id=${id}&sig=${sig}`, formular(felder));
}

test("ranking-signatur-vektor", async () => {
  assert.equal(await signieren("ranking", "r1", "geheim"), "5b3891cf2da9780725c34e46f42bcfa9");
});

test("ranking-falsche-signatur-403", async () => {
  const aufrufe = stubRankings({ r1: rankingEintrag() });
  const a = await worker.fetch(anfrage("/ranking?id=r1&sig=00000000000000000000000000000000"), ENV);
  assert.equal(a.status, 403);
  const b = await worker.fetch(new Request("https://w.example/rendern?id=r1&sig=deadbeef", formular(gueltigeFelder())), ENV);
  assert.equal(b.status, 403);
  assert.equal(aufrufe.length, 0);
});

test("ranking-ungueltige-id-400-und-fehlendes-ranking-404", async () => {
  const aufrufe = stubRankings({});
  const sigSchlecht = await signieren("ranking", "a/b", "geheim");
  const schlecht = await worker.fetch(anfrage(`/ranking?id=a%2Fb&sig=${sigSchlecht}`), ENV);
  assert.equal(schlecht.status, 400);
  assert.equal(aufrufe.length, 0);
  const sig = await signieren("ranking", "fehlt-1", "geheim");
  const fehlt = await worker.fetch(anfrage(`/ranking?id=fehlt-1&sig=${sig}`), ENV);
  assert.equal(fehlt.status, 404);
});

test("ranking-seite", async () => {
  stubRankings({ r1: rankingEintrag({ titel: "Top <script>alert(1)</script> Momente" }) });
  const sig = await signieren("ranking", "r1", "geheim");
  const antwort = await worker.fetch(anfrage(`/ranking?id=r1&sig=${sig}`), ENV);
  assert.equal(antwort.status, 200);
  const html = await antwort.text();
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>/);
  assert.equal((html.match(/type="text"[^>]*name="kurz_\d"/g) || []).length, 5);
  assert.equal((html.match(/maxlength="32"/g) || []).length, 5);
  for (const id of ["c1", "c2", "c3", "c4", "c5"]) assert.ok(html.includes(`value="Kurz ${id}"`));
  assert.ok(html.includes("https://t.example/c1.jpg"));
  assert.match(html, /Ersatz eins/);
  const sigRendern = await signieren("ranking", "r1", "geheim");
  assert.ok(html.includes(`/rendern?id=r1&amp;sig=${sigRendern}`));
  assert.match(html, /Rendern/);
  // Reihenfolge Platz 5 zuerst: schwaechster Clip (c1) steht vor dem staerksten (c5).
  assert.ok(html.indexOf("Titel c1") < html.indexOf("Titel c5"));
});

test("ranking-seite-escaped-clip-texte", async () => {
  const r = rankingEintrag();
  r.plaetze[0].titel = '"><img src=x onerror=alert(1)>';
  r.plaetze[0].kurztitel = '"><b>';
  r.plaetze[0].thumbnail_url = "javascript:alert(1)";
  stubRankings({ r1: r });
  const sig = await signieren("ranking", "r1", "geheim");
  const html = await (await worker.fetch(anfrage(`/ranking?id=r1&sig=${sig}`), ENV)).text();
  assert.doesNotMatch(html, /<img src=x/);
  assert.doesNotMatch(html, /<b>/);
  assert.doesNotMatch(html, /javascript:/);
});

test("ranking-seite-status-rendern-und-fertig", async () => {
  stubRankings({ r1: rankingEintrag({ status: "rendern" }), r2: rankingEintrag({ status: "fertig" }) });
  const s1 = await signieren("ranking", "r1", "geheim");
  const h1 = await (await worker.fetch(anfrage(`/ranking?id=r1&sig=${s1}`), ENV)).text();
  assert.match(h1, /Wird gerendert, Meldung kommt per ntfy/);
  assert.doesNotMatch(h1, /<form/);
  const s2 = await signieren("ranking", "r2", "geheim");
  const h2 = await (await worker.fetch(anfrage(`/ranking?id=r2&sig=${s2}`), ENV)).text();
  assert.match(h2, /Fertig, Freigabe über die Meldung/);
  // Nur der Knopf zum erneuten Senden, kein Bearbeitungsformular
  assert.equal((h2.match(/<form/g) || []).length, 1);
  assert.ok(h2.includes(`/melden?id=r2&amp;sig=${s2}`));
  assert.match(h2, /Meldung erneut senden/);
});

test("rendern-dispatch", async () => {
  const aufrufe = stubRankings({ r1: rankingEintrag() });
  // Zeile 0 bleibt Platz 5; Zeile 4 bekommt Ersatz e1 statt c5; Kurztitel geaendert.
  const felder = gueltigeFelder({ clip_4: "e1", kurz_4: "Neu hier", kurz_0: "  Erster  " });
  const antwort = await worker.fetch(await rendernAnfrage("r1", felder), ENV);
  assert.equal(antwort.status, 200);
  assert.match(await antwort.text(), /Rendern gestartet, Meldung kommt in etwa 10 Minuten/);
  const dispatches = aufrufe.filter((a) => a.url === RANKING_DISPATCH_URL);
  assert.equal(dispatches.length, 1);
  const d = dispatches[0];
  assert.equal(d.opts.method, "POST");
  assert.equal(d.opts.headers.Authorization, "Bearer tok");
  const body = JSON.parse(d.opts.body);
  assert.equal(body.ref, "main");
  assert.equal(body.inputs.ranking_id, "r1");
  assert.deepEqual(JSON.parse(body.inputs.auswahl), [
    { clip: "c1", kurztitel: "Erster" },
    { clip: "c2", kurztitel: "Kurz c2" },
    { clip: "c3", kurztitel: "Kurz c3" },
    { clip: "c4", kurztitel: "Kurz c4" },
    { clip: "e1", kurztitel: "Neu hier" },
  ]);
});

test("rendern-ordnet-nach-platz-5-bis-1", async () => {
  const aufrufe = stubRankings({ r1: rankingEintrag() });
  // Plaetze vertauscht: Zeile 0 wird Platz 1, Zeile 4 wird Platz 5.
  const felder = gueltigeFelder();
  for (let i = 0; i < 5; i++) felder[`platz_${i}`] = String(i + 1);
  const antwort = await worker.fetch(await rendernAnfrage("r1", felder), ENV);
  assert.equal(antwort.status, 200);
  const body = JSON.parse(aufrufe.find((a) => a.url === RANKING_DISPATCH_URL).opts.body);
  assert.deepEqual(JSON.parse(body.inputs.auswahl).map((e) => e.clip), ["c5", "c4", "c3", "c2", "c1"]);
});

test("ungueltiger-kurztitel-400", async () => {
  const aufrufe = stubRankings({ r1: rankingEintrag() });
  for (const kurz of ["x".repeat(40), "", "   ", "a\u0007b", "a\nb"]) {
    const antwort = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder({ kurz_2: kurz })), ENV);
    assert.equal(antwort.status, 400, JSON.stringify(kurz));
    assert.match(await antwort.text(), /Eingabe ungültig/);
  }
  assert.equal(aufrufe.filter((a) => a.url === RANKING_DISPATCH_URL).length, 0);
});

test("fremde-clip-id-400", async () => {
  const aufrufe = stubRankings({ r1: rankingEintrag() });
  const antwort = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder({ clip_1: "fremd" })), ENV);
  assert.equal(antwort.status, 400);
  assert.equal(aufrufe.filter((a) => a.url === RANKING_DISPATCH_URL).length, 0);
});

test("rendern-doppelte-clips-oder-plaetze-400", async () => {
  const aufrufe = stubRankings({ r1: rankingEintrag() });
  const doppelterClip = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder({ clip_1: "c1" })), ENV);
  assert.equal(doppelterClip.status, 400);
  const doppelterPlatz = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder({ platz_1: "5" })), ENV);
  assert.equal(doppelterPlatz.status, 400);
  const platzSechs = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder({ platz_0: "6" })), ENV);
  assert.equal(platzSechs.status, 400);
  const zuWenig = gueltigeFelder();
  delete zuWenig.clip_4;
  const fehlt = await worker.fetch(await rendernAnfrage("r1", zuWenig), ENV);
  assert.equal(fehlt.status, 400);
  assert.equal(aufrufe.filter((a) => a.url === RANKING_DISPATCH_URL).length, 0);
});

test("rendern-zweimal", async () => {
  const aufrufe = stubRankings({ r1: rankingEintrag({ status: "rendern" }), r2: rankingEintrag({ status: "fertig" }) });
  const a = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder()), ENV);
  assert.match(await a.text(), /läuft schon/);
  const b = await worker.fetch(await rendernAnfrage("r2", gueltigeFelder()), ENV);
  assert.match(await b.text(), /schon fertig/);
  assert.equal(aufrufe.filter((x) => x.url === RANKING_DISPATCH_URL).length, 0);
});

test("rendern-dispatch-fehler-502-ohne-details", async () => {
  globalThis.fetch = async (url) =>
    String(url) === RANKINGS_URL
      ? new Response(JSON.stringify({ r1: rankingEintrag() }), { status: 200 })
      : new Response("secret detail", { status: 401 });
  const antwort = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder()), ENV);
  assert.equal(antwort.status, 502);
  assert.doesNotMatch(await antwort.text(), /secret|tok/);
});

test("rendern-ranking-fehlt-404", async () => {
  const aufrufe = stubRankings({});
  const antwort = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder()), ENV);
  assert.equal(antwort.status, 404);
  assert.equal(aufrufe.filter((a) => a.url === RANKING_DISPATCH_URL).length, 0);
});

// ---- Schluss-Review F3: Clip nur in einem gerenderten Ranking ----

test("ranking-seite-markiert-clips-aus-anderem-ranking", async () => {
  const andere = rankingEintrag({ status: "fertig", plaetze: [clipEintrag("c2", 200, "x")], ersatz: [clipEintrag("e1", 50, "y")] });
  stubRankings({ r1: rankingEintrag(), r0: andere, r9: rankingEintrag({ status: "vorgeschlagen", plaetze: [clipEintrag("c4", 1, "z")] }) });
  const sig = await signieren("ranking", "r1", "geheim");
  const html = await (await worker.fetch(anfrage(`/ranking?id=r1&sig=${sig}`), ENV)).text();
  assert.equal((html.match(/Clip schon verwendet \(anderes Ranking\)/g) || []).length, 1);
  assert.ok(html.indexOf("Platz 4: Titel c2") < html.indexOf("Clip schon verwendet"));
  assert.match(html, /Ersatz: Ersatz eins \(50 Views\) \[schon verwendet\]/);
  assert.doesNotMatch(html, /Ersatz zwei[^<]*\[schon verwendet\]/);
});

test("rendern-clip-in-anderem-ranking-400", async () => {
  for (const status of ["fertig", "rendern"]) {
    const aufrufe = stubRankings({ r1: rankingEintrag(), r0: rankingEintrag({ status, plaetze: [clipEintrag("c3", 1, "x")], ersatz: [] }) });
    const antwort = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder()), ENV);
    assert.equal(antwort.status, 400);
    assert.match(await antwort.text(), /Clip schon verwendet/);
    assert.equal(aufrufe.filter((a) => a.url === RANKING_DISPATCH_URL).length, 0);
  }
});

test("rendern-ohne-ueberschneidung-trotz-anderer-rankings", async () => {
  const aufrufe = stubRankings({
    r1: rankingEintrag(),
    r0: rankingEintrag({ status: "fertig", plaetze: [clipEintrag("z9", 1, "x")], ersatz: [] }),
    r8: rankingEintrag({ status: "fehler", plaetze: [clipEintrag("c3", 1, "x")], ersatz: [] }),
  });
  const antwort = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder()), ENV);
  assert.equal(antwort.status, 200);
  assert.equal(aufrufe.filter((a) => a.url === RANKING_DISPATCH_URL).length, 1);
});

// ---- Schluss-Review F5: Kurztitel beim Clip-Tausch ----

async function auswahlVon(felder, rankings = { r1: rankingEintrag() }) {
  const aufrufe = stubRankings(rankings);
  const antwort = await worker.fetch(await rendernAnfrage("r1", felder), ENV);
  assert.equal(antwort.status, 200);
  const body = JSON.parse(aufrufe.find((a) => a.url === RANKING_DISPATCH_URL).opts.body);
  return JSON.parse(body.inputs.auswahl);
}

test("tausch-mit-unveraendertem-kurztitel-nimmt-kurztitel-des-ersatzclips", async () => {
  const a = await auswahlVon(gueltigeFelder({ clip_4: "e1" }));
  assert.deepEqual(a[4], { clip: "e1", kurztitel: "Ersatz eins" });
  assert.deepEqual(a[3], { clip: "c4", kurztitel: "Kurz c4" });
});

test("tausch-mit-eigenem-kurztitel-behaelt-eingabe", async () => {
  const a = await auswahlVon(gueltigeFelder({ clip_4: "e1", kurz_4: "Mein Titel" }));
  assert.deepEqual(a[4], { clip: "e1", kurztitel: "Mein Titel" });
});

test("tausch-zwischen-zeilen-nimmt-kurztitel-des-gewaehlten-clips", async () => {
  // Zeile 0 zeigt jetzt c2, Zeile 1 zeigt c1; beide Kurztitel unveraendert aus der Zeile.
  const a = await auswahlVon(gueltigeFelder({ clip_0: "c2", clip_1: "c1" }));
  assert.deepEqual(a[0], { clip: "c2", kurztitel: "Kurz c2" });
  assert.deepEqual(a[1], { clip: "c1", kurztitel: "Kurz c1" });
});

test("ersatzclip-ohne-kurztitel-behaelt-zeilentitel", async () => {
  const r = rankingEintrag();
  r.ersatz[0].kurztitel = null;
  const a = await auswahlVon(gueltigeFelder({ clip_4: "e1" }), { r1: r });
  assert.deepEqual(a[4], { clip: "e1", kurztitel: "Kurz c5" });
});

// ---- Schluss-Review F6: Meldung erneut senden ----

async function meldenAnfrage(id, geheimnis = "geheim") {
  const sig = await signieren("ranking", id, geheimnis);
  return new Request(`https://w.example/melden?id=${id}&sig=${sig}`, { method: "POST" });
}

test("melden-dispatch-mit-leerer-auswahl", async () => {
  const aufrufe = stubRankings({ r2: rankingEintrag({ status: "fertig" }) });
  const antwort = await worker.fetch(await meldenAnfrage("r2"), ENV);
  assert.equal(antwort.status, 200);
  assert.match(await antwort.text(), /Meldung wird erneut gesendet/);
  const d = aufrufe.filter((a) => a.url === RANKING_DISPATCH_URL);
  assert.equal(d.length, 1);
  assert.equal(d[0].opts.headers.Authorization, "Bearer tok");
  const body = JSON.parse(d[0].opts.body);
  assert.equal(body.ref, "main");
  assert.equal(body.inputs.ranking_id, "r2");
  assert.equal(body.inputs.auswahl, "[]");
});

test("melden-falsche-signatur-403-und-nur-bei-fertig", async () => {
  const aufrufe = stubRankings({ r1: rankingEintrag(), r3: rankingEintrag({ status: "rendern" }) });
  const schlecht = await worker.fetch(new Request("https://w.example/melden?id=r1&sig=deadbeef", { method: "POST" }), ENV);
  assert.equal(schlecht.status, 403);
  assert.equal((await worker.fetch(await meldenAnfrage("r1"), ENV)).status, 400);
  assert.equal((await worker.fetch(await meldenAnfrage("r3"), ENV)).status, 400);
  assert.equal((await worker.fetch(anfrage("/melden?id=r1&sig=x"), ENV)).status, 404);
  assert.equal(aufrufe.filter((a) => a.url === RANKING_DISPATCH_URL).length, 0);
});

test("melden-dispatch-fehler-502-ohne-details", async () => {
  globalThis.fetch = async (url) =>
    String(url) === RANKINGS_URL
      ? new Response(JSON.stringify({ r2: rankingEintrag({ status: "fertig" }) }), { status: 200 })
      : new Response("secret detail", { status: 401 });
  const antwort = await worker.fetch(await meldenAnfrage("r2"), ENV);
  assert.equal(antwort.status, 502);
  assert.doesNotMatch(await antwort.text(), /secret|tok/);
});

test("vorschlagsseite-zeigt-worum-und-punkte-je-platz-und-ersatz", async () => {
  const r = rankingEintrag();
  r.plaetze[0].worum = "Max stürzt vom Roller";
  r.plaetze[0].punkte = 8;
  r.ersatz[0].punkte = 7;
  r.ersatz[0].views = 1234;
  stubRankings({ r1: r });
  const sig = await signieren("ranking", "r1", "geheim");
  const html = await (await worker.fetch(anfrage(`/ranking?id=r1&sig=${sig}`), ENV)).text();
  assert.match(html, /Max stürzt vom Roller/);
  assert.match(html, /8\/10/);
  assert.match(html, /Ersatz: Ersatz eins \(7\/10, 1234 Views\)/);
});

test("alter-eintrag-ohne-worum-und-punkte-rendert-ohne-undefined", async () => {
  stubRankings({ r1: rankingEintrag() });
  const sig = await signieren("ranking", "r1", "geheim");
  const html = await (await worker.fetch(anfrage(`/ranking?id=r1&sig=${sig}`), ENV)).text();
  assert.doesNotMatch(html, /undefined|NaN|\/10/);
  assert.match(html, /Ersatz: Ersatz eins \(50 Views\)/);
});

test("verworfenes-ranking-zeigt-hinweis-statt-formular", async () => {
  stubRankings({ r1: rankingEintrag({ status: "verworfen" }) });
  const sig = await signieren("ranking", "r1", "geheim");
  const html = await (await worker.fetch(anfrage(`/ranking?id=r1&sig=${sig}`), ENV)).text();
  assert.match(html, /Dieses Ranking wurde verworfen\./);
  assert.doesNotMatch(html, /<form/);
});

// ---- Best-of: Heatmap-Wert heisst Wiederholungen ----

test("ranking-seite-yt-kandidat-zeigt-wiederholungen", async () => {
  const yt = (id, views, kurz) => ({ ...clipEintrag(id, views, kurz), id });
  stubRankings({
    r1: rankingEintrag({
      plaetze: [yt("yt-VID-10000", 900, "Eins"), clipEintrag("c2", 200, "Zwei")],
      ersatz: [yt("yt-VID-50000", 700, "Ersatz yt"), clipEintrag("e1", 50, "Ersatz tw")],
    }),
  });
  const sig = await signieren("ranking", "r1", "geheim");
  const html = await (await worker.fetch(anfrage(`/ranking?id=r1&sig=${sig}`), ENV)).text();
  assert.match(html, /900 Wiederholungen/);
  assert.match(html, /Ersatz: Ersatz yt \(700 Wiederholungen\)/);
  assert.match(html, /200 Views/);
  assert.match(html, /Ersatz: Ersatz tw \(50 Views\)/);
  assert.doesNotMatch(html, /900 Views/);
});

// ---- Fixwelle F4: unbewertete Best-of-Plaetze haben einen leeren Kurztitel ----

test("leerer-kurztitel-zeigt-leeres-pflichtfeld-und-gunnar-setzt-ihn", async () => {
  const r = rankingEintrag();
  r.plaetze[2].kurztitel = "";
  r.ersatz[0].kurztitel = "";
  stubRankings({ r1: r });
  const sig = await signieren("ranking", "r1", "geheim");
  const html = await (await worker.fetch(anfrage(`/ranking?id=r1&sig=${sig}`), ENV)).text();
  assert.match(html, /name="kurz_2" value="" maxlength="32" required/);
  assert.match(html, /Ersatz: Titel e1/);
  // Ohne Eingabe wird nicht gerendert, mit Eingabe schon.
  const leer = await worker.fetch(await rendernAnfrage("r1", gueltigeFelder({ kurz_2: "" })), ENV);
  assert.equal(leer.status, 400);
  const a = await auswahlVon(gueltigeFelder({ kurz_2: "Selbst gesetzt" }), { r1: r });
  assert.deepEqual(a[2], { clip: "c3", kurztitel: "Selbst gesetzt" });
});
