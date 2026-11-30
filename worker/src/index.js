import { pruefen, signieren } from "./signatur.js";

const CLIP_ID = /^[A-Za-z0-9_-]+$/;
const DATUM = /^\d{4}-\d{2}-\d{2}$/;
const ZUSTAND_URL = "https://raw.githubusercontent.com/gunnarmech/streamer-clips/zustand/clips.json";
const BERLIN_TAG = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Europe/Berlin", year: "numeric", month: "2-digit", day: "2-digit",
});

function esc(text) {
  return String(text ?? "").replace(/[&<>"']/g, (z) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[z]
  ));
}

function seite(titel, inhalt, status = 200) {
  const html = `<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(titel)}</title>
<style>
body{font-family:system-ui,sans-serif;max-width:40rem;margin:0 auto;padding:1rem;line-height:1.4}
article{border:1px solid #ccc;border-radius:8px;padding:.75rem;margin:.75rem 0}
h2{font-size:1.05rem;margin:0 0 .25rem}
.heiss{color:#b00020;font-weight:bold}
.meta{color:#555;font-size:.9rem}
button{font-size:1.1rem;padding:.6rem 1.2rem;margin-top:.5rem}
</style></head><body>
${inhalt}
</body></html>`;
  return new Response(html, {
    status,
    headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
  });
}

function nackt(status) {
  return new Response(null, { status });
}

async function freigabe(url, env) {
  const clip = url.searchParams.get("clip") || "";
  const sig = url.searchParams.get("sig") || "";
  if (!(await pruefen("freigabe", clip, sig, env.FREIGABE_SECRET))) return nackt(403);
  if (!CLIP_ID.test(clip)) return nackt(400);
  const fehler = () =>
    seite("Fehler", "<p>Freigabe fehlgeschlagen. Bitte später erneut versuchen.</p>", 502);
  const kopf = {
    Authorization: `Bearer ${env.GITHUB_TOKEN}`,
    Accept: "application/vnd.github+json",
    "User-Agent": "streamer-clips",
  };
  // Erst der Marker im Zustandszweig: GitHub haelt je Concurrency-Gruppe nur einen wartenden
  // Lauf, der Upload-Lauf arbeitet deshalb alle Marker ab und nicht nur seine eigene Clip-ID.
  const markerSenden = () =>
    fetch(`https://api.github.com/repos/${env.REPO}/contents/freigaben/${clip}`, {
      method: "PUT",
      headers: kopf,
      body: JSON.stringify({
        message: `Freigabe ${clip}`,
        content: btoa(new Date().toISOString()),
        branch: "zustand",
      }),
    });
  try {
    let marker = await markerSenden();
    // 409 kann eine gleichzeitige Aenderung am Zweig sein: einmal wiederholen.
    if (marker.status === 409) marker = await markerSenden();
    // 422 (Datei existiert, sha fehlt) und 409 (Marker liegt schon): kein Fehler.
    if (!marker.ok && marker.status !== 422 && marker.status !== 409) return fehler();
  } catch {
    return fehler();
  }
  let antwort;
  try {
    antwort = await fetch(
      `https://api.github.com/repos/${env.REPO}/actions/workflows/upload.yml/dispatches`,
      {
        method: "POST",
        headers: kopf,
        body: JSON.stringify({ ref: "main", inputs: { clip_id: clip } }),
      },
    );
  } catch {
    return fehler();
  }
  if (!antwort.ok) return fehler();
  return seite("Freigegeben", "<h1>Freigegeben, kommt in 2 bis 3 Minuten ins Postfach</h1>");
}

function alter(eintrag, jetzt) {
  const start = Date.parse(eintrag.gemeldet_am || eintrag.erstellt || "");
  if (Number.isNaN(start)) return "unbekannt";
  const min = Math.max(0, Math.floor((jetzt - start) / 60000));
  if (min < 60) return `${min} Min.`;
  const std = Math.floor(min / 60);
  if (std < 48) return `${std} Std.`;
  return `${Math.floor(std / 24)} Tage`;
}

async function karte(id, e, basis, geheimnis, jetzt) {
  const meta = [`${Number(e.views) || 0} Views`, `Alter ${alter(e, jetzt)}`];
  if (e.login) meta.unshift(esc(e.login));
  const heiss = e.heiss ? ' <span class="heiss">HEISS</span>' : "";
  const video = e.asset_url ? `<p><a href="${esc(e.asset_url)}">Video ansehen</a></p>` : "";
  let aktion;
  if (e.status === "hochgeladen" || e.status === "verarbeitung") {
    aktion = "<p>im Postfach</p>";
  } else if (e.status === "fehler") {
    aktion = "<p>fehlgeschlagen</p>";
  } else {
    const sig = await signieren("freigabe", id, geheimnis);
    const ziel = `${basis}/freigabe?clip=${encodeURIComponent(id)}&sig=${sig}`;
    aktion = `<form method="post" action="${esc(ziel)}"><button type="submit">Freigeben</button></form>`;
  }
  return `<article><h2>${esc(e.titel)}${heiss}</h2><p class="meta">${meta.join(", ")}</p>${video}${aktion}</article>`;
}

async function heute(url, env) {
  const datum = url.searchParams.get("d") || "";
  const sig = url.searchParams.get("sig") || "";
  if (!DATUM.test(datum) || !(await pruefen("heute", datum, sig, env.FREIGABE_SECRET))) return nackt(403);
  let zustand;
  try {
    const antwort = await fetch(ZUSTAND_URL, { headers: { "User-Agent": "streamer-clips" } });
    if (!antwort.ok) throw new Error("zustand");
    zustand = await antwort.json();
  } catch {
    return seite("Fehler", "<p>Zustand konnte nicht geladen werden.</p>", 502);
  }
  const jetzt = Date.now();
  const liste = Object.entries(zustand.clips || {})
    .filter(([, e]) => {
      const t = Date.parse(e.gemeldet_am || "");
      return !Number.isNaN(t) && BERLIN_TAG.format(t) === datum;
    })
    .sort(([, a], [, b]) => (Number(b.views) || 0) - (Number(a.views) || 0));
  const basis = url.origin;
  const karten = await Promise.all(liste.map(([id, e]) => karte(id, e, basis, env.FREIGABE_SECRET, jetzt)));
  const inhalt = `<h1>Clips vom ${esc(datum)}</h1>` +
    (karten.length ? karten.join("\n") : "<p>Keine Clips an diesem Tag.</p>");
  return seite(`Clips vom ${datum}`, inhalt);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const methode = request.method;
    if (url.pathname === "/freigabe" && (methode === "POST" || methode === "GET")) return freigabe(url, env);
    if (url.pathname === "/heute" && methode === "GET") return heute(url, env);
    return nackt(404);
  },
};
