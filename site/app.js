// Recherche floue maison (aucune librairie) : tolère fautes de frappe et accents.
(() => {
  const PAGE = 30;
  const $ = (s) => document.querySelector(s);
  const q = $("#q"), results = $("#results"), status = $("#status"),
        sortSel = $("#sort"), catsBox = $("#cats"), moreBtn = $("#more"), tpl = $("#card");

  let all = [], view = [], shown = 0, activeCat = null;

  const norm = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, " ").trim();

  const bigrams = (s) => {
    const out = new Set();
    const t = ` ${s} `;
    for (let i = 0; i < t.length - 1; i++) out.add(t.slice(i, i + 2));
    return out;
  };
  const dice = (a, b) => {
    if (!a.size || !b.size) return 0;
    let inter = 0;
    for (const x of a) if (b.has(x)) inter++;
    return (2 * inter) / (a.size + b.size);
  };

  // Champs cherchés, avec un poids : la marque compte plus que le titre de la vidéo.
  function index(c) {
    const fields = [
      [c.brand, 3], [c.brand_domain, 2.5], [c.code, 2], [c.category, 1.5],
      [c.sources.map((s) => s.channel).join(" "), 2],
      [c.sources.map((s) => s.title).join(" "), 0.8],
    ];
    c._fields = fields.map(([text, w]) => {
      const n = norm(text);
      const words = n.split(" ").filter(Boolean);
      return { n, words, grams: words.map(bigrams), w };
    });
    c._pct = parseInt((c.discount || "").replace(/[^\d]/g, ""), 10) || 0;
    c._age = Date.now() - new Date(c.last_seen).getTime();
  }

  function score(c, terms) {
    let total = 0;
    for (const t of terms) {
      const tg = bigrams(t);
      let best = 0;
      for (const f of c._fields) {
        let s = 0;
        if (f.n === t) s = 1.6;
        else if (f.words.some((w) => w === t)) s = 1.3;
        else if (f.words.some((w) => w.startsWith(t))) s = 1.1;
        else if (t.length >= 3 && f.n.includes(t)) s = 0.9;
        else if (t.length >= 3) {
          // faute de frappe : "nordpvn" ~ "nordvpn"
          for (const g of f.grams) s = Math.max(s, dice(tg, g));
          s = s >= 0.55 ? s * 0.8 : 0;
        }
        best = Math.max(best, s * f.w);
      }
      if (best === 0) return 0; // chaque mot doit trouver quelque chose
      total += best;
    }
    return total;
  }

  const ago = (iso) => {
    const d = Math.round((Date.now() - new Date(iso).getTime()) / 86400000);
    if (d <= 0) return "aujourd'hui";
    if (d === 1) return "hier";
    if (d < 30) return `il y a ${d} jours`;
    if (d < 60) return "il y a 1 mois";
    return `il y a ${Math.round(d / 30)} mois`;
  };

  function card(c) {
    const el = tpl.content.firstElementChild.cloneNode(true);
    const brand = c.brand || "Marque inconnue";
    el.querySelector(".brand").textContent = brand;
    el.querySelector(".cat").textContent = c.category || "";
    el.querySelector(".discount").textContent = c.discount || "";
    el.querySelector(".codetxt").textContent = c.code;
    const logo = el.querySelector(".logo");
    logo.textContent = (c.brand || "?").trim()[0].toUpperCase();
    logo.style.setProperty("--h", [...(c.brand || "?")].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) % 360, 7));

    const src = c.sources[0];
    const meta = el.querySelector(".meta");
    const who = document.createElement("b");
    who.textContent = src.channel || "YouTube";
    meta.append("Donné par ", who, ` · vidéo ${ago(src.published)}`);
    if (c.sources.length > 1) meta.append(` · vu dans ${c.sources.length} vidéos`);

    const site = el.querySelector(".site");
    const href = c.link || (c.brand_domain ? `https://${c.brand_domain}` : "");
    if (href && /^https?:\/\//i.test(href)) site.href = href; else site.hidden = true;
    el.querySelector(".video").href = `https://www.youtube.com/watch?v=${encodeURIComponent(src.video_id)}`;
    el.querySelector(".video").title = src.title;

    const btn = el.querySelector(".code");
    btn.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(c.code); }
      catch {
        const ta = Object.assign(document.createElement("textarea"), { value: c.code });
        document.body.append(ta); ta.select(); document.execCommand("copy"); ta.remove();
      }
      btn.classList.add("copied");
      btn.querySelector(".copy").textContent = "Copié ✓";
      setTimeout(() => { btn.classList.remove("copied"); btn.querySelector(".copy").textContent = "Copier"; }, 1600);
    });
    return el;
  }

  function render(reset = true) {
    if (reset) { results.textContent = ""; shown = 0; }
    const slice = view.slice(shown, shown + PAGE);
    slice.forEach((c) => results.append(card(c)));
    shown += slice.length;
    moreBtn.hidden = shown >= view.length;
    if (!view.length) {
      const e = document.createElement("div");
      e.className = "empty";
      const s = document.createElement("strong");
      s.textContent = q.value.trim() ? `Pas encore de code pour « ${q.value.trim()} »` : "Aucun code dans cette catégorie";
      e.append(s, "La base est mise à jour chaque jour, repasse bientôt.");
      results.append(e);
    }
  }

  function update() {
    const terms = norm(q.value).split(" ").filter(Boolean);
    let list = activeCat ? all.filter((c) => c.category === activeCat) : all.slice();
    if (terms.length) {
      list = list.map((c) => [c, score(c, terms)]).filter(([, s]) => s > 0);
      list.forEach(([c, s]) => (c._s = s));
      list = list.map(([c]) => c);
    } else list.forEach((c) => (c._s = 0));

    const mode = sortSel.value;
    const byRecent = (a, b) => a._age - b._age || b.score - a.score;
    list.sort(
      mode === "recent" ? byRecent
      : mode === "discount" ? (a, b) => b._pct - a._pct || byRecent(a, b)
      : (a, b) => b._s - a._s || b.score - a.score || byRecent(a, b)
    );
    view = list;
    const n = view.length;
    status.textContent = terms.length
      ? `${n} code${n > 1 ? "s" : ""} pour « ${q.value.trim()} »`
      : `${n} code${n > 1 ? "s" : ""} promo${activeCat ? ` en ${activeCat}` : ""}`;
    render();
    const url = new URL(location);
    q.value.trim() ? url.searchParams.set("q", q.value.trim()) : url.searchParams.delete("q");
    history.replaceState(null, "", url);
  }

  function buildCats() {
    const counts = {};
    all.forEach((c) => (counts[c.category] = (counts[c.category] || 0) + 1));
    const cats = Object.entries(counts).sort((a, b) => b[1] - a[1]);
    const mk = (label, value, n) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "chip";
      b.setAttribute("aria-pressed", String(activeCat === value));
      b.textContent = label;
      if (n != null) { const s = document.createElement("span"); s.className = "n"; s.textContent = n; b.append(s); }
      b.onclick = () => { activeCat = value; buildCats(); update(); };
      return b;
    };
    catsBox.textContent = "";
    catsBox.append(mk("Tout", null, all.length));
    cats.forEach(([cat, n]) => catsBox.append(mk(cat, cat, n)));
  }

  let timer;
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(update, 80); });
  sortSel.addEventListener("change", update);
  moreBtn.addEventListener("click", () => render(false));

  fetch("data/codes.json", { cache: "no-cache" })
    .then((r) => r.json())
    .then((data) => {
      all = data.codes || [];
      all.forEach(index);
      const u = new Date(data.updated_at);
      if (!isNaN(u)) $("#updated").textContent = `Dernière mise à jour : ${u.toLocaleString("fr-FR")}.`;
      q.value = new URLSearchParams(location.search).get("q") || "";
      buildCats();
      update();
    })
    .catch(() => { status.textContent = "Impossible de charger les codes."; });
})();
