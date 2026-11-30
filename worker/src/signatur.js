const kodierer = new TextEncoder();

export async function signieren(zweck, wert, geheimnis) {
  const schluessel = await crypto.subtle.importKey(
    "raw", kodierer.encode(geheimnis), { name: "HMAC", hash: "SHA-256" }, false, ["sign"],
  );
  const roh = await crypto.subtle.sign("HMAC", schluessel, kodierer.encode(`${zweck}:${wert}`));
  const hex = [...new Uint8Array(roh)].map((b) => b.toString(16).padStart(2, "0")).join("");
  return hex.slice(0, 32);
}

// Zeitkonstanter Vergleich: kein frueher Abbruch beim ersten Unterschied.
export function gleich(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export async function pruefen(zweck, wert, sig, geheimnis) {
  if (!wert || !sig || !geheimnis) return false;
  return gleich(await signieren(zweck, wert, geheimnis), sig);
}
