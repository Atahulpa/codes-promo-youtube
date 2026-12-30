// node --test serveur/worker.test.mjs   (aucune installation : la base D1 est imitée avec le SQLite de Node)
import assert from "node:assert/strict";
import test from "node:test";
import { baseLocale } from "./d1-local.mjs";
import worker, { nettoyer } from "./worker.js";

// Run with: node --test serveur/worker.test.mjs (nothing to install: the D1 database is imitated with
// Node's SQLite).
const SITE = "https://atahulpa.github.io";
// Blank server for each test. noter: send something. lire: read the totals.
const env = (extra = {}) => ({ DB: baseLocale(), CLE: "cle-de-test", SITES: SITE, ...extra });
const noter = (e, corps, origin = SITE) => worker.fetch(new Request("https://x/noter", { method: "POST", headers: { origin }, body: typeof corps === "string" ? corps : JSON.stringify(corps) }), e);
const lire = async (e, cle = "cle-de-test") => worker.fetch(new Request("https://x/resume", { headers: { authorization: `Bearer ${cle}` } }), e);

test("nettoie les recherches et refuse les données personnelles", () => {
  assert.equal(nettoyer("  Code promo NIKE ! "), "nike");
  assert.equal(nettoyer("McFly et Carlito"), "mcfly et carlito");
  assert.equal(nettoyer("Réduction chez L'Oréal"), "l'oréal");
  for (const non of ["a", "", null, 12, "moi@mail.com", "06 12 34 56 78", "https://x.fr", "code promo", "je cherche un truc pour ma grande soeur malade", "x".repeat(61), "<script>"])
    assert.equal(nettoyer(non), "", String(non));
});

test("compte par mot, pays et résultat", async () => {
  const e = env();
  for (const c of [{ q: "Nike", pays: "FR", trouves: 3 }, { q: "code promo nike", pays: "FR", trouves: 0 }, { q: "nike", pays: "DE", trouves: 1 }, { q: "squeezie", pays: "xx" }])
    assert.equal((await noter(e, c)).status, 204);
  const { recherches } = await (await lire(e)).json();
  assert.deepEqual(recherches.map((r) => [r.terme, r.pays, r.fois, r.sans_resultat]), [["nike", "FR", 2, 1], ["nike", "DE", 1, 0], ["squeezie", "FR", 1, 0]]);
});

test("compte les copies de codes", async () => {
  const e = env();
  await noter(e, { copie: "0123456789" }); await noter(e, { copie: "0123456789" });
  assert.equal((await noter(e, { copie: "'; DROP TABLE" })).status, 400);
  assert.deepEqual((await (await lire(e)).json()).copies, { "0123456789": 2 });
});

test("compte les votes « ce code marche ? »", async () => {
  const e = env();
  for (const marche of [true, true, false]) assert.equal((await noter(e, { vote: "0123456789", marche })).status, 204);
  await noter(e, { vote: "abcdef0123", marche: false });
  for (const non of [{ vote: "0123456789" }, { vote: "0123456789", marche: 50 }, { vote: "x", marche: true }]) assert.equal((await noter(e, non)).status, 400);
  assert.deepEqual((await (await lire(e)).json()).votes, { "0123456789": [2, 1], "abcdef0123": [0, 1] });
});

test("ferme la porte aux autres", async () => {
  const e = env();
  assert.equal((await noter(e, { q: "nike" }, "https://autre.site")).status, 403);
  assert.equal((await lire(e, "faux")).status, 401);
  assert.equal((await lire(env({ CLE: "" }), "")).status, 401);
  assert.equal((await noter(e, "pas du json")).status, 400);
  assert.equal((await noter(e, "x".repeat(500))).status, 413);
  assert.equal((await noter(env({ LIMITE: { limit: async () => ({ success: false }) } }), { q: "nike" })).status, 429);
});
