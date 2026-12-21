// Codes promo des youtubeurs : recherche, filtres et tickets. Aucune librairie.
(() => {
  "use strict";
  const PAGE = 24, DAY = 864e5;
  const $ = (id) => document.getElementById(id);
  const HUES = {
    "Alimentation & boissons": 95, "Auto & mobilité": 200, "Banque & finance": 160, "Beauté & soin": 335,
    "Généraliste": 28, "Jeux vidéo": 265, "Livres & loisirs": 12, "Logiciels & services": 225, "Maison": 45,
    "Mode & vêtements": 300, "Sport & nutrition": 75, "Tech & gaming": 250, "Télécom": 185, "VPN & sécurité": 212, "Voyage": 178,
  };
  // Ce que les gens tapent -> la catégorie où chercher.
  const SYNONYMS = {
    "Alimentation & boissons": "manger nourriture bouffe boisson boire energy cafe the repas livraison restaurant courses epicerie gourde snack",
    "Auto & mobilité": "voiture auto moto velo trottinette tesla recharge pneu essence scooter",
    "Banque & finance": "banque argent compte bourse investir carte",
    "Beauté & soin": "beaute maquillage makeup parfum creme soin cheveux peau shampoing skincare rasoir serum",
    "Jeux vidéo": "jeu jeux steam playstation xbox nintendo",
    "Livres & loisirs": "livre bd manga lego figurine pokemon loisir puzzle",
    "Logiciels & services": "logiciel site hebergement hebergeur application ia formation montage web",
    "Maison": "maison matelas lit meuble deco cuisine aspirateur jardin bricolage",
    "Mode & vêtements": "vetement vetements habit habits fringue chaussure chaussures basket baskets sneakers sac bijou bijoux montre robe pantalon tshirt pull mode lunettes",
    "Sport & nutrition": "sport proteine proteines whey creatine musculation muscu running course fitness complement",
    "Tech & gaming": "tech telephone smartphone ordinateur ordi pc ecran casque clavier souris manette gaming chaise batterie camera ecouteurs console",
    "VPN & sécurité": "vpn antivirus securite mot passe",
    "Voyage": "voyage vacances avion hotel esim sim forfait internet etranger train",
  };
  // Mots vides : « code promo nike » doit chercher « nike ».
  const EMPTY = new Set("code codes promo promos reduction reductions reduc remise coupon bon plan pour de du des un une le la les l d chez sur avec je veux cherche acheter en et a".split(" "));

  const store = {
    get: () => { try { return new Set(JSON.parse(localStorage.getItem("gardes") || "[]")); } catch { return new Set(); } },
    set: (s) => { try { localStorage.setItem("gardes", JSON.stringify([...s])); } catch { /* navigation privée */ } },
  };
  const favs = store.get();
  const state = { q: "", cat: "", brand: "", channel: "", sort: "best", favs: false, english: false };
  let all = [], groups = [], shown = 0;

  // ------------------------------------------------ outils
  const norm = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
  const plural = (n, one, many = one + "s") => `${n.toLocaleString("fr-FR")} ${n > 1 ? many : one}`;
  const el = (tag, props = {}, ...kids) => {
    const { data, aria, ...rest } = props;
    const n = Object.assign(document.createElement(tag), rest);
    for (const k in aria) n.setAttribute(k, aria[k]);
    n.append(...kids.filter((k) => k != null && k !== false));
    return n;
  };
  const ago = (iso) => {
    const d = Math.max(0, Math.floor((Date.now() - new Date(iso + "T00:00:00")) / DAY));
    if (d === 0) return "aujourd'hui";
    if (d === 1) return "hier";
    if (d < 31) return `il y a ${d} jours`;
    return `il y a ${Math.round(d / 30.4)} mois`;
  };
  // Distance d'édition avec inversion de lettres (« nordpvn » / « nordvpn » = 1).
  const distance = (a, b, max) => {
    if (Math.abs(a.length - b.length) > max) return max + 1;
    let p2 = [], p1 = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i++) {
      const cur = [i];
      for (let j = 1; j <= b.length; j++) {
        cur[j] = Math.min(p1[j] + 1, cur[j - 1] + 1, p1[j - 1] + (a[i - 1] !== b[j - 1]));
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) cur[j] = Math.min(cur[j], p2[j - 2] + 1);
      }
      [p2, p1] = [p1, cur];
    }
    return p1[b.length];
  };

  // ------------------------------------------------ données
  function prepare(c) {
    c.brand ||= "Marque inconnue";
    c.sources ||= [];
    c.fields = [[c.brand, 4, 1], [c.brand_domain, 2.5, 0], [c.code, 2, 0], [c.category, 1.5, 1]]
      .concat(c.sources.map((s) => [s.channel, 3, 1]), c.sources.map((s) => [s.title, .6, 0]))
      .map(([t, w, fuzzy]) => { const n = norm(t); return { n, tight: n.replace(/ /g, ""), words: n.split(" "), w, fuzzy }; });
    c.age = (Date.now() - new Date(c.last_seen)) / DAY;
    const m = /(\d+)\s*(%|€|\$|£)?/.exec(c.discount || "");
    const n = m ? +m[1] : 0, upto = /^jusqu/i.test(c.discount || "") ? .4 : 1;
    // Pour comparer : 10 € valent à peu près 10 %, plafonné.
    c.value = n * upto * (!m || m[2] === "%" ? 1 : m[2] ? Math.min(1, 40 / n) : 3);
    // Les codes Amazon, Temu... ne valent souvent que pour un seul produit : ils passent après.
    c.rank = Math.exp(-c.age / 30) * 3 - (c.category === "Généraliste" ? 3 : 0) + Math.min(c.value, 40) / 20 + (c.link ? .5 : 0) + c.score / 20;
    return c;
  }

  function match(c, term) {
    let best = 0;
    const max = term.length >= 8 ? 2 : term.length >= 4 ? 1 : 0;
    for (const f of c.fields) {
      let s = 0;
      if (!f.n) continue;
      if (f.n === term || f.tight === term) s = 1.6;
      else if (f.words.includes(term)) s = 1.3;
      else if (term.length >= 2 && (f.words.some((w) => w.startsWith(term)) || f.tight.startsWith(term))) s = 1.1;
      else if (term.length >= 4 && f.tight.includes(term)) s = .8;
      else if (f.fuzzy && max && [...f.words, f.tight].some((w) => w.length >= 4 && w[0] === term[0] && distance(term, w, max) <= max)) s = .7;
      best = Math.max(best, s * f.w);
    }
    if (best < 1 && (SYN[c.category] || []).some((w) => w === term || (term.length >= 4 && w.startsWith(term)))) best = 1;
    return best;
  }
  const SYN = Object.fromEntries(Object.entries(SYNONYMS).map(([k, v]) => [k, v.split(" ")]));

  function search(list, q) {
    const words = norm(q).split(" ").filter(Boolean);
    const terms = words.filter((w) => !EMPTY.has(w));
    if (!terms.length) return list.map((c) => [c, 0]);
    const whole = terms.join("");
    return list.map((c) => {
      let total = 0;
      for (const t of terms) {
        const s = match(c, t);
        if (!s) { total = 0; break; }
        total += s;
      }
      // « back market » écrit en un ou deux mots
      if (terms.length > 1) total = Math.max(total, c.fields.some((f) => f.tight === whole) ? 8 : 0);
      return [c, total];
    }).filter(([, s]) => s > 0);
  }

  function compute() {
    let list = all.filter((c) =>
      (state.english || c.lang !== "en" || (state.favs && favs.has(c.id))) &&
      (!state.cat || c.category === state.cat) && (!state.brand || c.brand === state.brand) &&
      (!state.channel || c.sources.some((s) => s.channel === state.channel)) && (!state.favs || favs.has(c.id)));
    const scored = search(list, state.q);
    const flat = state.brand || state.channel || state.favs; // liste détaillée : un ticket par code
    const map = new Map();
    for (const [c, s] of scored) {
      const k = flat ? c.id : c.brand;
      const g = map.get(k) || map.set(k, { codes: [], s: 0 }).get(k);
      g.codes.push(c); g.s = Math.max(g.s, s);
    }
    const order = {
      best: (a, b) => b.rank - a.rank, recent: (a, b) => a.age - b.age || b.rank - a.rank,
      discount: (a, b) => b.value - a.value || b.rank - a.rank, az: (a, b) => b.rank - a.rank,
    }[state.sort];
    groups = [...map.values()];
    for (const g of groups) {
      g.codes.sort(order); g.top = g.codes[0];
      g.rank = g.top.rank + Math.log2(1 + g.codes.length);
    }
    groups.sort((a, b) =>
      state.sort === "az" ? a.top.brand.localeCompare(b.top.brand, "fr") || b.top.rank - a.top.rank
      : state.sort === "best" ? b.s - a.s || b.rank - a.rank
      : order(a.top, b.top));
    return { count: scored.length, flat };
  }

  // ------------------------------------------------ ticket
  function deal(c) {
    const box = el("div", { className: "deal" });
    const m = /^(jusqu'à )?(-?\d+\s?[%€$£])\s*(.*)$/i.exec(c.discount || "");
    if (m) box.append(...[m[1] && el("span", {}, m[1].trim()), el("b", {}, m[2].replace("-", "−").replace("%", " %").replace("€", " €")), m[3] && el("span", {}, m[3])].filter(Boolean));
    else { box.classList.add("words"); box.append(el("b", {}, c.discount || "Avantage à découvrir")); }
    return box;
  }

  async function copy(c, btn) {
    let ok = true;
    try { await navigator.clipboard.writeText(c.code); }
    catch {
      const t = el("textarea", { value: c.code });
      document.body.append(t); t.select(); ok = document.execCommand("copy"); t.remove();
    }
    if (!ok) return toast(`Copie impossible ici. Le code est ${c.code}`);
    const label = btn.querySelector("span");
    btn.classList.add("done"); label.textContent = "Copié";
    toast(`${c.code} copié. Colle-le dans ton panier ${c.brand}.`);
    setTimeout(() => { btn.classList.remove("done"); label.textContent = "Copier"; }, 1800);
  }

  let toastTimer;
  function toast(text) {
    $("toast").textContent = text; $("toast").classList.add("on");
    clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("on"), 2600);
  }

  function ticket(c, extra = 0) {
    const src = c.sources[0] || {};
    const heart = el("button", { type: "button", className: "heart", aria: { "aria-pressed": favs.has(c.id), "aria-label": `Garder le code ${c.code}` } });
    heart.onclick = () => {
      favs.has(c.id) ? favs.delete(c.id) : favs.add(c.id);
      store.set(favs); heart.setAttribute("aria-pressed", favs.has(c.id)); favLabel();
      if (state.favs) update();
    };
    const btn = el("button", { type: "button", className: "copy", aria: { "aria-label": `Copier le code ${c.code}` } }, el("code", {}, c.code), el("span", {}, "Copier"));
    btn.onclick = () => copy(c, btn);
    const href = /^https?:\/\//i.test(c.link || "") ? c.link : c.brand_domain ? `https://${c.brand_domain}` : "";
    const old = c.age > 90 ? ", peut-être expiré" : "";
    const video = /^[\w-]{11}$/.test(src.video_id || "") && el("a",
      { className: "foot-row", href: `https://www.youtube.com/watch?v=${src.video_id}`, target: "_blank", rel: "noopener", title: src.title },
      el("img", { src: `https://i.ytimg.com/vi/${src.video_id}/mqdefault.jpg`, alt: "", loading: "lazy", referrerPolicy: "no-referrer", width: 92, height: 52 }),
      el("div", {}, el("strong", {}, src.channel || "YouTube"), el("span", {}, `Vidéo ${ago(src.published)}${old}`)));
    const card = el("article", { className: "ticket" },
      el("div", { className: "head" },
        el("div", { className: "who" }, el("h3", {}, el("button", { type: "button", onclick: () => go({ brand: c.brand }) }, c.brand)), heart),
        deal(c)),
      el("div", { className: "tail" }, btn, video,
        el("div", { className: "others" },
          extra > 0 ? el("button", { type: "button", onclick: () => go({ brand: c.brand }) }, `${plural(extra, "autre code", "autres codes")}`) : el("span", { hidden: true }),
          href && el("a", { href, target: "_blank", rel: "noopener nofollow sponsored" }, "Aller sur le site"))));
    card.style.setProperty("--h", HUES[c.category] ?? 50);
    return card;
  }

  // ------------------------------------------------ affichage
  function draw(reset) {
    const box = $("results");
    if (reset) { box.textContent = ""; shown = 0; }
    const part = groups.slice(shown, shown + PAGE);
    box.append(...part.map((g) => ticket(g.top, g.codes.length - 1)));
    shown += part.length;
    $("more").hidden = shown >= groups.length;
  }

  function update() {
    const { count, flat } = compute();
    const what = state.favs ? "gardé" : state.brand ? `chez ${state.brand}` : state.channel ? `de ${state.channel}` : state.cat ? `dans ${state.cat}` : "";
    $("status").textContent = state.favs ? plural(count, "code gardé", "codes gardés")
      : state.q ? `${plural(count, "code")} pour « ${state.q} »${what && " " + what}`
      : flat || state.cat ? `${plural(count, "code")} ${what}` : `${plural(groups.length, "marque")} avec un code`;
    $("more").textContent = flat ? "Voir plus de codes" : "Voir plus de marques";
    draw(true);
    if (!groups.length) $("results").append(empty());
    $("clear").hidden = !(state.q || state.cat || state.brand || state.channel || state.favs);
    $("favs").setAttribute("aria-pressed", state.favs);
    for (const b of $("cats").children) b.setAttribute("aria-pressed", b.value === state.cat);
  }

  function empty() {
    const box = el("div", { className: "empty" });
    if (state.favs) box.append(el("h3", {}, "Aucun code gardé"), el("p", {}, "Touche le cœur d'un ticket pour le retrouver ici, sur cet appareil."));
    else {
      const hidden = !state.english && search(all.filter((c) => c.lang === "en" && (!state.cat || c.category === state.cat)), state.q).length;
      box.append(el("h3", {}, state.q ? `Pas de code pour « ${state.q} » en ce moment` : "Aucun code ici"),
        el("p", {}, "La liste change chaque matin. Essaie un mot plus large, comme « chaussures » ou « voyage »."));
      if (hidden) box.append(el("button", { type: "button", className: "clear", onclick: () => go({ english: true }, false) }, `Voir ${plural(hidden, "code")} de vidéos en anglais`));
    }
    return box;
  }

  // ------------------------------------------------ navigation (l'adresse garde la recherche)
  const PARAMS = { q: "q", cat: "categorie", brand: "marque", channel: "chaine", sort: "tri" };
  function toUrl(push) {
    const p = new URLSearchParams();
    for (const k in PARAMS) if (state[k] && !(k === "sort" && state[k] === "best")) p.set(PARAMS[k], state[k]);
    const url = location.pathname + (p.size ? "?" + p : "");
    if (url !== location.pathname + location.search) history[push ? "pushState" : "replaceState"](null, "", url);
  }
  function fromUrl() {
    const p = new URLSearchParams(location.search);
    for (const k in PARAMS) state[k] = p.get(PARAMS[k]) || (k === "sort" ? "best" : "");
    if (!$("sort").querySelector(`[value="${CSS.escape(state.sort)}"]`)) state.sort = "best";
    if ((state.brand || state.channel) && !all.some((c) => c.lang !== "en" && (c.brand === state.brand || c.sources.some((s) => s.channel === state.channel)))) setEnglish(true);
    $("q").value = state.q; $("sort").value = state.sort;
  }
  const setEnglish = (v) => { state.english = v; $("english").checked = v; };
  // Ouvre une nouvelle vue (marque, youtubeur, catégorie...) et remonte aux résultats.
  function go(change, reset = true) {
    if (reset) Object.assign(state, { q: "", cat: "", brand: "", channel: "", favs: false });
    Object.assign(state, change);
    if (change.english != null) setEnglish(change.english);
    $("q").value = state.q;
    toUrl(true); update();
    if ($("codes").getBoundingClientRect().top < 0 || change.brand || change.channel || change.q) $("codes").scrollIntoView();
  }

  // ------------------------------------------------ parties fixes
  const favLabel = () => { $("favs").textContent = favs.size ? `Mes codes gardés (${favs.size})` : "Mes codes gardés"; };

  function build(data) {
    const fr = all.filter((c) => c.lang !== "en");
    const tally = (list) => list.reduce((m, k) => m.set(k, (m.get(k) || 0) + 1), new Map());
    const brands = tally(fr.map((c) => c.brand));
    const people = tally(fr.flatMap((c) => [...new Set(c.sources.map((s) => s.channel))]));

    $("stats").replaceChildren("On lit les descriptions des vidéos YouTube et on range tout ici : ",
      el("b", {}, plural(fr.length, "code")), " chez ", el("b", {}, plural(brands.size, "marque")), ", donnés par ", el("b", {}, plural(people.size, "youtubeur")), ".");
    const top = [...brands].sort((a, b) => b[1] - a[1]);
    $("popular").append(...top.filter(([b]) => b !== "Amazon").slice(0, 6).map(([b]) => el("button", { type: "button", onclick: () => go({ brand: b }) }, b)));

    const cats = [...tally(fr.map((c) => c.category))].sort((a, b) => (a[0] === "Autre") - (b[0] === "Autre") || b[1] - a[1]);
    const chip = (label, value, n) => {
      const b = el("button", { type: "button", value, onclick: () => go({ cat: value, sort: state.sort }) }, label, el("small", {}, String(n)));
      value ? b.style.setProperty("--h", HUES[value] ?? 50) : b.classList.add("all");
      return b;
    };
    $("cats").append(chip("Tout", "", fr.length), ...cats.map(([c, n]) => chip(c, c, n)));

    // À la une : trois marques connues, récentes, avec une vraie réduction.
    const pick = new Map();
    for (const c of [...fr].sort((a, b) => (brands.get(b.brand) - brands.get(a.brand)) || b.rank - a.rank))
      if (c.category !== "Généraliste" && /^-\d+[%€]$/.test(c.discount || "") && c.value <= 50 && c.age < 60 && c.code.length <= 13 && c.brand.length <= 14 && !pick.has(c.category)) pick.set(c.category, c);
    $("fan").append(...[...pick.values()].slice(0, 3).reverse().map((c) => ticket(c)));

    $("people").append(...[...people].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "fr")).slice(0, 24)
      .map(([p, n]) => el("button", { type: "button", onclick: () => go({ channel: p }) }, el("b", {}, p), el("small", {}, plural(n, "code")))));

    const letters = new Map();
    for (const b of [...brands.keys()].sort((a, b) => a.localeCompare(b, "fr", { sensitivity: "base" }))) {
      const l = /^[a-z]/.test(norm(b)) ? norm(b)[0].toUpperCase() : "0–9";
      (letters.get(l) || letters.set(l, []).get(l)).push(b);
    }
    $("brands").append(...[...letters].map(([l, list]) => el("div", {}, el("h3", {}, l),
      ...list.map((b) => el("button", { type: "button", onclick: () => go({ brand: b }) }, b, brands.get(b) > 1 && el("small", {}, ` ${brands.get(b)}`))))));

    const d = new Date(data.updated_at);
    if (!isNaN(d)) $("updated").textContent = `Dernière mise à jour le ${d.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })}.`;
  }

  // ------------------------------------------------ événements
  let typing;
  $("q").addEventListener("input", () => {
    clearTimeout(typing);
    typing = setTimeout(() => {
      Object.assign(state, { q: $("q").value.trim(), brand: "", channel: "", favs: false });
      toUrl(false); update();
    }, 120);
  });
  $("form").addEventListener("submit", (e) => { e.preventDefault(); clearTimeout(typing); $("q").blur(); go({ q: $("q").value.trim(), cat: state.cat }); });
  $("sort").onchange = () => { state.sort = $("sort").value; toUrl(false); update(); };
  $("english").onchange = () => { state.english = $("english").checked; update(); };
  $("favs").onclick = () => go({ favs: !state.favs });
  $("clear").onclick = () => go({});
  $("more").onclick = () => draw(false);
  addEventListener("popstate", () => { state.favs = false; fromUrl(); update(); });

  favLabel();
  fetch("data/codes.json")
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then((data) => { all = (data.codes || []).map(prepare); build(data); fromUrl(); update();
      if (state.q || state.cat || state.brand || state.channel) $("codes").scrollIntoView({ behavior: "instant" }); // lien partagé
    })
    .catch((e) => { console.error(e); $("status").textContent = "Les codes n'ont pas pu être chargés. Recharge la page dans un instant."; });
})();
