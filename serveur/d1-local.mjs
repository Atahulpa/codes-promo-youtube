// Imite la base D1 de Cloudflare avec le SQLite de Node : pour les tests et l'essai sur son ordinateur.
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

// Imitates Cloudflare's D1 database with Node's SQLite: for the tests and for trying things on your own
// computer. Without a file name, everything stays in memory.
export function baseLocale(fichier = ":memory:") {
  const db = new DatabaseSync(fichier);
  db.exec(readFileSync(new URL("./schema.sql", import.meta.url), "utf8"));
  const prepare = (sql) => {
    let args = [];
    const st = {
      bind: (...a) => { args = a; return st; },
      run: async () => db.prepare(sql).run(...args),
      all: async () => ({ results: db.prepare(sql).all(...args) }),
    };
    return st;
  };
  return { prepare, batch: (liste) => Promise.all(liste.map((s) => s.run())) };
}
