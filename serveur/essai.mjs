// node serveur/essai.mjs : le site et le serveur des recherches sur son ordinateur, sans compte Cloudflare.
// Site : http://localhost:8791   Serveur : http://localhost:8792   (la base est dans serveur/.wrangler/essai.sqlite)
import { mkdirSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { baseLocale } from "./d1-local.mjs";
import worker from "./worker.js";

// node serveur/essai.mjs: the site and the search server on your own computer, without a Cloudflare
// account.
// Site: http://localhost:8791   Server: http://localhost:8792   (the database is in
// serveur/.wrangler/essai.sqlite)
const ici = fileURLToPath(new URL(".", import.meta.url)), site = join(ici, "../site");
mkdirSync(join(ici, ".wrangler"), { recursive: true });
const env = { DB: baseLocale(join(ici, ".wrangler/essai.sqlite")), CLE: "essai", SITES: "http://localhost:8791" };

// Server: passes each request to worker.js.
createServer(async (req, res) => {
  const morceaux = [];
  for await (const m of req) morceaux.push(m);
  const corps = req.method === "POST" ? Buffer.concat(morceaux) : undefined;
  const r = await worker.fetch(new Request(`http://localhost:8792${req.url}`, { method: req.method, headers: req.headers, body: corps }), env);
  res.writeHead(r.status, Object.fromEntries(r.headers)).end(Buffer.from(await r.arrayBuffer()));
}).listen(8792, "localhost");

// Site: sends the files of site/, giving the page the address of the local server.
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".xml": "application/xml" };
createServer(async (req, res) => {
  let chemin = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname));
  if (chemin.endsWith("/")) chemin += "index.html";
  try {
    let corps = await readFile(join(site, chemin));
    if (chemin.endsWith(".html")) corps = String(corps).replace('name="serveur" content=""', 'name="serveur" content="http://localhost:8792"');
    res.writeHead(200, { "content-type": TYPES[extname(chemin)] || "application/octet-stream", "cache-control": "no-store" }).end(corps);
  } catch { res.writeHead(404, { "content-type": "text/plain; charset=utf-8" }).end("Page introuvable"); }
}).listen(8791, "localhost", () => console.log("Site : http://localhost:8791"));
