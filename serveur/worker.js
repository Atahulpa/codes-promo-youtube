// Petit serveur gratuit (Cloudflare Workers + D1) : compte les recherches, les copies de codes et les votes « ce code marche ? ».
// Aucune donnée personnelle : pas d'adresse IP, pas de cookie, pas d'identifiant. Seulement mot + pays + jour + nombre.

// Small free server (Cloudflare Workers + D1): counts searches, copies of codes and "does this code work?"
// votes.
// No personal data: no IP address, no cookie, no id. Only word + country + day + number.
//
// VIDES: words that say nothing ("code", "promo"...). GARDER_JOURS: days after which everything is deleted.
const VIDES = new Set("code codes promo promos reduction réduction reductions réductions reduc réduc remise coupon bon plan pour de du des un une le la les chez sur avec je veux cherche acheter discount voucher rabattcode gutschein descuento codigo código cupon cupón cupom sconto codice kortingscode kod rabatowy".split(" "));
const GARDER_JOURS = 120;

/** « Code promo  NIKE ! » -> « nike ». Renvoie "" si ce n'est pas un mot à garder (e-mail, téléphone, phrase...). */
// "Code promo  NIKE ! " -> "nike". Returns "" when the word must not be kept (email, phone number,
// sentence...).
export function nettoyer(texte) {
  if (typeof texte !== "string" || texte.length > 60 || /[@\/\\<>{}]|www\.|https?:/i.test(texte)) return "";
  const mots = texte.toLowerCase().normalize("NFC").replace(/[^\p{L}\p{N}&'’.+ -]/gu, " ").split(/\s+/).filter((m) => m && !VIDES.has(m));
  const terme = mots.join(" ").replace(/^[-'’.&+ ]+|[-'’.&+ ]+$/g, "");
  if (terme.length < 2 || terme.length > 40 || mots.length > 4) return "";
  if (!/\p{L}{2}/u.test(terme) || (terme.match(/\d/g) || []).length > 4) return "";
  return terme;
}

// Date d days ago, e.g. "2026-12-30".
const jour = (d = 0) => new Date(Date.now() - d * 864e5).toISOString().slice(0, 10);

// Compare two keys in constant time: the duration of the answer gives no clue about the key.
async function memeCle(a, b) {
  const h = (s) => crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  const [x, y] = (await Promise.all([h(a), h(b)])).map((b) => new Uint8Array(b));
  return x.reduce((d, v, i) => d | (v ^ y[i]), 0) === 0;
}

// POST /noter: a search, a copy or a vote. Returns the HTTP code: 204 noted, 400 unreadable, 413 too long,
// 429 too many.
async function noter(req, env) {
  if (env.LIMITE) {
    const { success } = await env.LIMITE.limit({ key: req.headers.get("cf-connecting-ip") || "?" });
    if (!success) return 429;
  }
  const brut = await req.text();
  if (brut.length > 400) return 413;
  let d;
  try { d = JSON.parse(brut); } catch { return 400; }
  if (!d || typeof d !== "object") return 400;

  // Copy: one line per code and per day, +1 each time.
  if (d.copie !== undefined) {
    if (!/^[0-9a-f]{10}$/.test(d.copie)) return 400;
    await env.DB.prepare("INSERT INTO copies (code, jour, fois) VALUES (?1, ?2, 1) ON CONFLICT (code, jour) DO UPDATE SET fois = fois + 1")
      .bind(d.copie, jour()).run();
    return 204;
  }
  if (d.vote !== undefined) {
    if (!/^[0-9a-f]{10}$/.test(d.vote) || typeof d.marche !== "boolean") return 400;
    await env.DB.prepare(`INSERT INTO votes (code, jour, oui, non) VALUES (?1, ?2, ?3, ?4)
      ON CONFLICT (code, jour) DO UPDATE SET oui = oui + ?3, non = non + ?4`).bind(d.vote, jour(), d.marche ? 1 : 0, d.marche ? 0 : 1).run();
    return 204;
  }
  const terme = nettoyer(d.q);
  if (!terme) return 204; // rien à garder, et rien à dire au visiteur
  const pays = /^[A-Z]{2}$/.test(d.pays) ? d.pays : "FR";
  const vide = d.trouves === 0 ? 1 : 0;
  await env.DB.prepare(`INSERT INTO recherches (terme, pays, jour, fois, sans_resultat) VALUES (?1, ?2, ?3, 1, ?4)
    ON CONFLICT (terme, pays, jour) DO UPDATE SET fois = fois + 1, sans_resultat = sans_resultat + ?4`)
    .bind(terme, pays, jour(), vide).run();
  return 204;
}

// GET /resume: totals read each morning by collector/demand.py, protected by the CLE secret. Also deletes
// what is too old.
async function resume(req, env) {
  const cle = (req.headers.get("authorization") || "").replace(/^Bearer /, "");
  if (!env.CLE || !(await memeCle(cle, env.CLE))) return new Response("Accès refusé", { status: 401 });
  await env.DB.batch([
    env.DB.prepare("DELETE FROM recherches WHERE jour < ?1").bind(jour(GARDER_JOURS)),
    env.DB.prepare("DELETE FROM copies WHERE jour < ?1").bind(jour(GARDER_JOURS)),
    env.DB.prepare("DELETE FROM votes WHERE jour < ?1").bind(jour(GARDER_JOURS)),
  ]);
  const r = await env.DB.prepare(`SELECT terme, pays, SUM(fois) AS fois, SUM(sans_resultat) AS sans_resultat FROM recherches
    WHERE jour >= ?1 GROUP BY terme, pays ORDER BY fois DESC, terme LIMIT 300`).bind(jour(30)).all();
  const c = await env.DB.prepare("SELECT code, SUM(fois) AS fois FROM copies WHERE jour >= ?1 GROUP BY code ORDER BY fois DESC LIMIT 500").bind(jour(7)).all();
  const v = await env.DB.prepare("SELECT code, SUM(oui) AS oui, SUM(non) AS non FROM votes WHERE jour >= ?1 GROUP BY code ORDER BY oui + non DESC LIMIT 5000").bind(jour(30)).all();
  return Response.json({
    recherches: r.results,
    copies: Object.fromEntries(c.results.map((x) => [x.code, x.fois])),
    votes: Object.fromEntries(v.results.map((x) => [x.code, [x.oui, x.non]])),
  });
}

// Entry point. Only the sites listed in SITES (wrangler.toml) may write.
export default {
  async fetch(req, env) {
    const { pathname } = new URL(req.url);
    const origine = req.headers.get("origin") || "";
    const permis = (env.SITES || "").split(",").map((s) => s.trim()).includes(origine);
    const cors = permis ? { "access-control-allow-origin": origine, vary: "origin" } : {};
    try {
      if (req.method === "POST" && pathname === "/noter") return new Response(null, { status: permis ? await noter(req, env) : 403, headers: cors });
      if (req.method === "GET" && pathname === "/resume") return await resume(req, env);
      return new Response("Introuvable", { status: 404 });
    } catch (e) {
      console.error(e);
      return new Response("Erreur", { status: 500, headers: cors });
    }
  },
};
