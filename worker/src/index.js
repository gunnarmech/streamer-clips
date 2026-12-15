import { pruefen, signieren } from "./signatur.js";

const CLIP_ID = /^[A-Za-z0-9_-]+$/;
const DATUM = /^\d{4}-\d{2}-\d{2}$/;
const RANKINGS_URL = "https://raw.githubusercontent.com/gunnarmech/streamer-clips/zustand/rankings.json";
const STEUERZEICHEN = /[\u0000-\u001f\u007f-\u009f]/;
const KURZTITEL_MAX = 32;
const PLAETZE = 5;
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
img.vorschau{width:100%;max-width:20rem;border-radius:6px;display:block}
label{display:block;margin-top:.5rem;font-size:.9rem;color:#555}
input[type=text],select{width:100%;box-sizing:border-box;font-size:1.05rem;padding:.5rem}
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
  } else if (e.status === "verworfen") {
    aktion = "<p>verworfen</p>";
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

async function rankingLaden() {
  const antwort = await fetch(RANKINGS_URL, { headers: { "User-Agent": "streamer-clips" } });
  if (!antwort.ok) throw new Error("rankings");
  return antwort.json();
}

// Gemeinsame Pruefung fuer /ranking und /rendern: Signatur (403), ID (400), Ranking (404, 502).
async function rankingZugriff(url, env) {
  const id = url.searchParams.get("id") || "";
  const sig = url.searchParams.get("sig") || "";
  if (!(await pruefen("ranking", id, sig, env.FREIGABE_SECRET))) return { antwort: nackt(403) };
  if (!CLIP_ID.test(id)) return { antwort: nackt(400) };
  let rankings;
  try {
    rankings = await rankingLaden();
  } catch {
    return { antwort: seite("Fehler", "<p>Zustand konnte nicht geladen werden.</p>", 502) };
  }
  const ranking = Object.hasOwn(rankings || {}, id) ? rankings[id] : null;
  if (!ranking) return { antwort: seite("Nicht gefunden", "<p>Ranking nicht gefunden.</p>", 404) };
  return { id, sig, ranking, rankings };
}

// Clip-ID -> ID des anderen Rankings, in dem der Clip schon gerendert wird oder gerendert ist.
function belegteClips(rankings, eigeneId) {
  const belegt = new Map();
  for (const [andereId, r] of Object.entries(rankings || {})) {
    if (andereId === eigeneId || !r || (r.status !== "rendern" && r.status !== "fertig")) continue;
    for (const k of [...(r.plaetze || []), ...(r.ersatz || [])]) {
      if (!belegt.has(k.id)) belegt.set(k.id, andereId);
    }
  }
  return belegt;
}

function statusSeite(ranking, id, sig, origin) {
  if (ranking.status === "rendern") {
    return seite("Rendern", "<h1>Wird gerendert, Meldung kommt per ntfy</h1>");
  }
  if (ranking.status === "fertig") {
    const ziel = `${origin}/melden?id=${encodeURIComponent(id)}&sig=${encodeURIComponent(sig)}`;
    return seite("Fertig", `<h1>Fertig, Freigabe über die Meldung</h1>
<form method="post" action="${esc(ziel)}"><button type="submit">Meldung erneut senden</button></form>`);
  }
  if (ranking.status === "verworfen") {
    return seite("Verworfen", "<p>Dieses Ranking wurde verworfen.</p>");
  }
  return seite("Ranking", "<p>Dieses Ranking ist nicht mehr bearbeitbar.</p>");
}

function bildTag(urlText) {
  return /^https:\/\//.test(String(urlText || ""))
    ? `<img class="vorschau" src="${esc(urlText)}" alt="">`
    : "";
}

// Best-of-Kandidaten (ID yt-...) tragen den Heatmap-Wert als views: "Wiederholungen" statt "Views".
function viewsText(k) {
  const einheit = String(k.id || "").startsWith("yt-") ? "Wiederholungen" : "Views";
  return `${Number(k.views) || 0} ${einheit}`;
}

// "8/10" nur bei einer Zahl; alte Eintraege ohne Punkte zeigen nichts.
function punkteText(k) {
  return Number.isFinite(k.punkte) ? `${k.punkte}/10` : "";
}

function zeile(i, platz, clip, ersatz, belegt) {
  const optionen = [clip, ...ersatz].map((k, n) => {
    const basis = n === 0 ? `Aktuell: ${k.titel}` : `Ersatz: ${k.kurztitel || k.titel} (${[punkteText(k), `${viewsText(k)}`].filter(Boolean).join(", ")})`;
    const beschriftung = belegt.has(k.id) ? `${basis} [schon verwendet]` : basis;
    return `<option value="${esc(k.id)}"${n === 0 ? " selected" : ""}>${esc(beschriftung)}</option>`;
  });
  const plaetze = Array.from({ length: PLAETZE }, (_, n) => n + 1).map(
    (p) => `<option value="${p}"${p === platz ? " selected" : ""}>${p}</option>`,
  );
  return `<article>
<h2>Platz ${platz}: ${esc(clip.titel)}</h2>
${bildTag(clip.thumbnail_url)}
${clip.worum ? `<p>${esc(clip.worum)}</p>` : ""}
<p class="meta">${[punkteText(clip), `${viewsText(clip)}`].filter(Boolean).join(", ")}</p>
${belegt.has(clip.id) ? '<p class="heiss">Clip schon verwendet (anderes Ranking), bitte tauschen</p>' : ""}
<label>Kurztitel
<input type="text" name="kurz_${i}" value="${esc(clip.kurztitel || "")}" maxlength="${KURZTITEL_MAX}" required></label>
<label>Platz
<select name="platz_${i}">${plaetze.join("")}</select></label>
<label>Clip
<select name="clip_${i}">${optionen.join("")}</select></label>
</article>`;
}

async function rankingSeite(url, env) {
  const z = await rankingZugriff(url, env);
  if (z.antwort) return z.antwort;
  const { id, sig, ranking, rankings } = z;
  if (ranking.status !== "vorgeschlagen") return statusSeite(ranking, id, sig, url.origin);
  const belegt = belegteClips(rankings, id);
  const plaetze = ranking.plaetze || [];
  const ersatz = ranking.ersatz || [];
  // plaetze ist nach Views aufsteigend gespeichert: Index 0 ist Platz 5.
  const zeilen = plaetze.map((clip, i) => zeile(i, plaetze.length - i, clip, ersatz, belegt));
  const ziel = `${url.origin}/rendern?id=${encodeURIComponent(id)}&sig=${encodeURIComponent(sig)}`;
  const inhalt = `<h1>${esc(ranking.titel)}</h1>
<form method="post" action="${esc(ziel)}">
${zeilen.join("\n")}
<button type="submit">Rendern</button>
</form>`;
  return seite(ranking.titel || "Ranking", inhalt);
}

function eingabeUngueltig() {
  return seite("Eingabe ungültig", "<p>Eingabe ungültig. Bitte zurück und prüfen.</p>", 400);
}

// Liest die Formularzeilen und liefert [{clip, kurztitel}] in Reihenfolge Platz 5..1, oder null.
function auswahlPruefen(form, ranking) {
  const nachId = new Map([...(ranking.plaetze || []), ...(ranking.ersatz || [])].map((k) => [k.id, k]));
  const erlaubt = new Set(nachId.keys());
  const nachPlatz = new Map();
  const clips = new Set();
  for (let i = 0; i < PLAETZE; i++) {
    const clip = form.get(`clip_${i}`);
    const platzText = form.get(`platz_${i}`);
    let kurz = (form.get(`kurz_${i}`) ?? "").trim();
    // Zeile i zeigt urspruenglich plaetze[i]. Bei einem Tausch und unveraendertem Kurztitel der
    // Zeile gilt der Kurztitel des gewaehlten Clips, nicht der des alten.
    const urspruenglich = (ranking.plaetze || [])[i];
    const gewaehlt = typeof clip === "string" ? nachId.get(clip) : undefined;
    if (urspruenglich && gewaehlt && gewaehlt.id !== urspruenglich.id
        && kurz === String(urspruenglich.kurztitel ?? "").trim() && gewaehlt.kurztitel) {
      kurz = String(gewaehlt.kurztitel).trim();
    }
    if (typeof clip !== "string" || !erlaubt.has(clip) || clips.has(clip)) return null;
    if (!/^[1-5]$/.test(platzText ?? "") || nachPlatz.has(Number(platzText))) return null;
    const laenge = [...kurz].length;
    if (laenge < 1 || laenge > KURZTITEL_MAX || STEUERZEICHEN.test(kurz)) return null;
    clips.add(clip);
    nachPlatz.set(Number(platzText), { clip, kurztitel: kurz });
  }
  return [5, 4, 3, 2, 1].map((p) => nachPlatz.get(p));
}

async function rendern(url, request, env) {
  const z = await rankingZugriff(url, env);
  if (z.antwort) return z.antwort;
  const { id, sig, ranking, rankings } = z;
  if (ranking.status === "rendern") return seite("Rendern", "<h1>Rendern läuft schon</h1>");
  if (ranking.status === "fertig") return seite("Fertig", "<h1>Ranking ist schon fertig</h1>");
  if (ranking.status !== "vorgeschlagen") return statusSeite(ranking, id, sig, url.origin);
  let form;
  try {
    form = await request.formData();
  } catch {
    return eingabeUngueltig();
  }
  const auswahl = auswahlPruefen(form, ranking);
  if (!auswahl) return eingabeUngueltig();
  const belegt = belegteClips(rankings, id);
  if (auswahl.some((a) => belegt.has(a.clip))) {
    return seite("Clip schon verwendet", "<p>Clip schon verwendet. Bitte zurück und tauschen.</p>", 400);
  }
  return rankingDispatch(env, id, auswahl, "Rendern gestartet, Meldung kommt in etwa 10 Minuten");
}

// Startet ranking.yml; Antworttexte ohne Details aus GitHub.
async function rankingDispatch(env, id, auswahl, erfolg) {
  const fehler = () =>
    seite("Fehler", "<p>Rendern fehlgeschlagen. Bitte später erneut versuchen.</p>", 502);
  let antwort;
  try {
    antwort = await fetch(
      `https://api.github.com/repos/${env.REPO}/actions/workflows/ranking.yml/dispatches`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          Accept: "application/vnd.github+json",
          "User-Agent": "streamer-clips",
        },
        body: JSON.stringify({ ref: "main", inputs: { ranking_id: id, auswahl: JSON.stringify(auswahl) } }),
      },
    );
  } catch {
    return fehler();
  }
  if (!antwort.ok) return fehler();
  return seite("Rendern", `<h1>${erfolg}</h1>`);
}

// Fertiges Ranking: Meldung erneut senden (Python sendet nur, wenn die erste scheiterte).
async function melden(url, env) {
  const z = await rankingZugriff(url, env);
  if (z.antwort) return z.antwort;
  const { id, ranking } = z;
  if (ranking.status !== "fertig") {
    return seite("Nicht möglich", "<p>Meldung nur für fertige Rankings möglich.</p>", 400);
  }
  return rankingDispatch(env, id, [], "Meldung wird erneut gesendet, kommt in etwa 2 Minuten");
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const methode = request.method;
    if (url.pathname === "/freigabe" && (methode === "POST" || methode === "GET")) return freigabe(url, env);
    if (url.pathname === "/heute" && methode === "GET") return heute(url, env);
    if (url.pathname === "/ranking" && methode === "GET") return rankingSeite(url, env);
    if (url.pathname === "/rendern" && methode === "POST") return rendern(url, request, env);
    if (url.pathname === "/melden" && methode === "POST") return melden(url, env);
    return nackt(404);
  },
};
