// Codes promo des youtubeurs : recherche, filtres et tickets. Aucune librairie.
// Promo codes of YouTubers: search, filters and tickets. No library.
//
// How it works: load() reads the files of site/data -> prepare() completes each code -> compute() filters
// and sorts according to `state` -> draw() shows the tickets. Any action changes `state` and then calls
// update().
(() => {
  "use strict";
  // PAGE: tickets shown at a time. DAY: milliseconds in a day. $: shortcut to find an element by its id.
  const PAGE = 24, DAY = 864e5;
  const $ = (id) => document.getElementById(id);
  // Colour of each category (hue from 0 to 360). A new category must be added here and in brands.json.
  const HUES = {
    "Alimentation & boissons": 95, "Animaux": 20, "Auto & mobilité": 200, "Banque & finance": 160, "Beauté & soin": 335,
    "Généraliste": 28, "Jeux vidéo": 265, "Livres & loisirs": 12, "Logiciels & services": 225, "Maison": 45,
    "Mode & vêtements": 300, "Sport & nutrition": 75, "Tech & gaming": 250, "Télécom": 185, "VPN & sécurité": 212, "Voyage": 178,
  };
  // Textes et mots de recherche : un fichier par langue, dans site/langues/. Le français est à la racine du site, les
  // autres langues dans leur dossier (/en/, /es/...).
  // Texts and search words: one file per language, in site/langues/. French is at the root of the site, the other
  // languages in their own folder (/en/, /es/...). To add a language: CODE_GUIDE.md.
  const LANGS = ["fr", "en", "es", "de", "it", "pt", "pl", "nl"];
  let T = { texts: {}, categories: {}, when: {} }, SYN = {}, EMPTY = new Set();

  // Kept codes, in this browser only. The empty catch is for private browsing.
  const store = {
    get: () => { try { return new Set(JSON.parse(localStorage.getItem("gardes") || "[]")); } catch { return new Set(); } },
    set: (s) => { try { localStorage.setItem("gardes", JSON.stringify([...s])); } catch { /* navigation privée */ } },
  };
  const favs = store.get();
  // What is being shown: search, category, brand, channel, sorting, kept codes, country ("*" = all).
  const state = { q: "", cat: "", brand: "", channel: "", sort: "best", favs: false, country: "FR" };
  // ROOT: address of the home page, also right from a brand page. SERVER: small counting server; empty =
  // nothing is sent.
  const ROOT = new URL(document.documentElement.dataset.base || "./", location.href).pathname;
  // LANG: language of the page, read in its address. baseOf: home page of a language. KINDS: folder names.
  const LANG = LANGS.find((l) => l !== "fr" && location.pathname.slice(ROOT.length).split("/")[0] === l) || "fr";
  const baseOf = (l) => ROOT + (l === "fr" ? "" : `${l}/`);
  const kindsOf = (l) => (l === "fr" ? { brand: "marque", channel: "youtubeur", cat: "categorie" } : { brand: "brand", channel: "youtuber", cat: "category" });
  const BASE = baseOf(LANG), KINDS = kindsOf(LANG);
  const SERVER = document.querySelector('meta[name="serveur"]').content;
  // Loaded data. ids: id -> code. links: offers without a code. about: brand -> sentence. people: channel
  // -> { n: name, s: subscribers, a: photo }. loaded: language -> loading in progress.
  const ids = new Map();      // identifiant -> code (toutes langues chargées)
  const PARTNER = "Lien partenaire"; // même mot que dans collector/extract.py
  const links = new Map();    // offres sans code : la réduction est dans le lien
  const about = new Map();    // marque -> une phrase qui dit ce qu'elle vend
  const people = new Map();   // identifiant de chaîne -> { n: nom, s: abonnés, a: photo }
  const loaded = new Map();   // langue -> promesse de chargement
  let index = { countries: {}, markets: {} }, all = [], offers = [], groups = [], shown = 0, dealsShown = 0, slugs = { brand: new Map(), channel: new Map() };

  // ------------------------------------------------ outils
  // Small tools. norm: "L'Oréal" -> "l oreal". slug: same as in export.py. nice: tidy discount. compact:
  // 12000 -> "12 k". here: is the code valid in the chosen country?
  const fold = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
  const norm = (s) => fold((s || "").replace(/[łŁ]/g, "l").replace(/ß/g, "ss"));
  const slug = (s) => fold(s).replace(/ /g, "-");
  // t("copy_code", { x: "HOLY10" }): text in the language of the page. p("codes", 3): the same with a number,
  // singular or plural (three forms in Polish). num: number written as in this language.
  const t = (key, vars = {}) => [T.texts[key] ?? ""].flat()[0].replace(/\{(\w+)\}/g, (all, k) => vars[k] ?? all);
  const num = (n) => n.toLocaleString(T.texts.locale);
  const p = (key, n, vars = {}) => {
    const forms = [T.texts[key]].flat(), rule = new Intl.PluralRules(LANG).select(n);
    return (forms[rule === "one" ? 0 : rule === "few" ? 1 : forms.length - 1] || "").replace(/\{(\w+)\}/g, (all, k) => ({ n: num(n), ...vars })[k] ?? all);
  };
  // Same as t(), but {x} can be an element (bold text, link...).
  const rich = (key, nodes) => t(key).split(/\{(\w+)\}/).map((part, i) => (i % 2 ? nodes[part] : part)).filter((x) => x !== "");
  const catName = (c) => T.categories[c] || c;
  const day = (d, options) => new Date(d).toLocaleDateString(T.texts.locale, options);
  const compact = (n) => new Intl.NumberFormat(T.texts.locale, { notation: "compact", maximumFractionDigits: 1 }).format(n);
  const countryName = (c) => { try { return new Intl.DisplayNames(LANG, { type: "region" }).of(c); } catch { return c; } };
  const flag = (c) => String.fromCodePoint(...[...c].map((l) => 127397 + l.charCodeAt()));
  const here = (c) => state.country === "*" || c.countries.includes(state.country);

  // Réductions : écrites en français par le robot (« Jusqu'à -20% », « 3 mois offerts »), traduites ici.
  // Discounts: written in French by the robot, translated here. pages.py does the same (offer).
  const AMOUNT = /^(-?)(\d[\d.,]*)\s?(%|€|R\$|\$|£|zł)$/;
  const amount = (x) => {
    const [, minus, n, unit] = AMOUNT.exec(x) || [];
    if (!unit) return x;
    const sign = minus && "−";
    if (unit !== "%" && unit !== "zł" && ["en", "pt", "nl"].includes(LANG)) return sign + unit + n;
    return sign + n + (unit === "%" && !["fr", "es", "de"].includes(LANG) ? "" : "\u00a0") + unit;
  };
  const FIXED = { "Lien partenaire": "partner", "Livraison offerte": "shipping", "Réduction exclusive": "exclusive" };
  const pieces = (x) => { const [, upto, what, free] = /^(jusqu'à )?(.*?)( offerts?)?$/i.exec(x); return { upto, what, free, months: /^(\d+) mois$/.exec(what)?.[1] }; };
  const wrap = (x, { upto, free }) => { const y = free ? t("free", { x }) : x; return upto ? t("upto", { x: y }) : y; };
  const offer = (d) => (d || "").split(" + ").map((x) => {
    if (FIXED[x]) return t(FIXED[x]);
    const c = pieces(x);
    return c.months ? wrap(p("free_months", +c.months), { upto: c.upto }) : wrap(amount(c.what), c);
  }).join(" + ");
  // Create an element: el("a", { href: "..." }, "text"). Texts are never read as HTML.
  const el = (tag, props = {}, ...kids) => {
    const { data, aria, ...rest } = props;
    const n = Object.assign(document.createElement(tag), rest);
    for (const k in aria) n.setAttribute(k, aria[k]);
    n.append(...kids.filter((k) => k != null && k !== false));
    return n;
  };
  const ago = (iso) => {
    const d = Math.max(0, Math.floor((Date.now() - new Date(iso + "T00:00:00")) / DAY));
    if (d < 2) return t(d ? "yesterday" : "today");
    return d < 31 ? p("days_ago", d) : p("months_ago", Math.round(d / 30.4));
  };
  // Distance d'édition avec inversion de lettres (« nordpvn » / « nordvpn » = 1).
  // Number of typing mistakes between two words, two swapped letters counting as one ("nordpvn" / "nordvpn"
  // = 1). Stops above `max`.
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
  // Complete a code once: fields to search in, age, value, rank.
  function prepare(c) {
    c.brand ||= "Marque inconnue";
    c.countries ||= [];
    c.sources = (c.sources || []).map((s) => ({ video_id: s.v, title: s.t, channel: s.c, id: s.i, published: s.d }));
    // [text, weight in the search, are typing mistakes accepted?]. The brand counts most, the title of the
    // video least.
    c.fields = [[c.brand, 4, 1], [c.brand_domain, 2.5, 0], [c.code, 2, 0], [catName(c.category), 1.5, 1]]
      .concat(c.sources.map((s) => [s.channel, 3, 1]), c.sources.map((s) => [s.title, .6, 0]))
      .map(([t, w, fuzzy]) => { const n = norm(t); return { n, tight: n.replace(/ /g, ""), words: n.split(" "), w, fuzzy }; });
    c.age = (Date.now() - new Date(c.last_seen)) / DAY;
    const m = /(\d+)\s*(%|€|R\$|\$|£|zł)?/.exec(c.discount || "");
    const n = m ? +m[1] : 0, upto = /^jusqu/i.test(c.discount || "") ? .4 : 1;
    // Pour comparer : 10 € valent à peu près 10 %, plafonné.
    // To compare: 10 € is worth about 10 %, with a limit.
    c.value = n * upto * (!m || m[2] === "%" ? 1 : m[2] ? Math.min(1, 40 / n) * (m[2] === "R$" || m[2] === "zł" ? .3 : 1) : 3);
    // Les codes Amazon, Temu... ne valent souvent que pour un seul produit : ils passent après.
    // Default order. Points for: recent, large discount, link, big channel, often copied. Codes from
    // Amazon, Temu... are often valid for one product only: they come after. To change the order of the
    // home page, edit this line.
    c.rank = Math.exp(-c.age / 30) * 3 - (c.category === "Généraliste" ? 3 : 0) + Math.min(c.value, 40) / 20 + (c.link ? .5 : 0) + Math.log10(1 + Math.max(0, ...c.sources.map((s) => people.get(s.id)?.s || 0))) / 3 + (c.discount && c.discount !== PARTNER ? 1 : 0) + Math.log2(1 + (c.copies || 0)) / 3;
    // Votes des visiteurs sur 30 jours : un code souvent signalé comme mort passe après les autres.
    // Votes over 30 days: a code often reported as dead comes after the others.
    const [yes, no] = c.votes || [0, 0];
    c.dead = no >= 3 && no > yes * 2;
    if (yes + no) c.rank += c.dead ? -4 : (yes - no) / (yes + no);
    return c;
  }

  // How well a code matches a word (0 = not at all): exact, whole word, start, inside, typing mistake.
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

  // Codes that match ALL the words, with their score. Words such as "code" or "promo" are ignored.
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
      // "back market" written as one or two words.
      if (terms.length > 1) total = Math.max(total, c.fields.some((f) => f.tight === whole) ? 8 : 0);
      return [c, total];
    }).filter(([, s]) => s > 0);
  }

  // Apply filters and search, then group: one ticket per brand on the home page, one per code on a detailed
  // page (flat).
  function compute() {
    let list = all.filter((c) =>
      (state.favs ? favs.has(c.id) : here(c)) &&
      (!state.cat || c.category === state.cat) && (!state.brand || c.brand === state.brand) &&
      (!state.channel || c.sources.some((s) => s.channel === state.channel)));
    const scored = search(list, state.q);
    const flat = state.brand || state.channel || state.favs; // liste détaillée : un ticket par code
    const map = new Map();
    for (const [c, s] of scored) {
      const k = flat ? c.id : c.brand;
      const g = map.get(k) || map.set(k, { codes: [], s: 0 }).get(k);
      g.codes.push(c); g.s = Math.max(g.s, s);
    }
    // Sorting choices. To add one: a line here and an option in index.html.
    const order = {
      best: (a, b) => b.rank - a.rank, recent: (a, b) => a.age - b.age || b.rank - a.rank,
      copied: (a, b) => (b.copies || 0) - (a.copies || 0) || b.rank - a.rank,
      discount: (a, b) => b.value - a.value || b.rank - a.rank, az: (a, b) => b.rank - a.rank,
    }[state.sort];
    groups = [...map.values()];
    for (const g of groups) {
      g.codes.sort(order); g.top = g.codes[0];
      g.rank = g.top.rank + Math.log2(1 + g.codes.length);
    }
    groups.sort((a, b) =>
      state.sort === "az" ? a.top.brand.localeCompare(b.top.brand, LANG) || b.top.rank - a.top.rank
      : state.sort === "best" ? b.s - a.s || b.rank - a.rank
      : order(a.top, b.top));
    return { count: scored.length, flat };
  }

  // « 9 offres sans code et 2 liens partenaires » : un lien sans avantage annoncé n'est pas compté comme une offre.
  // "9 offers without a code and 2 partner links": a link without any announced benefit is not counted as
  // an offer.
  function extras(list) {
    const partners = list.filter((c) => c.discount === PARTNER).length, offers = list.length - partners;
    return [offers && p("offers", offers), partners && p("partners", partners)].filter(Boolean);
  }

  // ------------------------------------------------ ticket
  // Discount in large type; a sentence when it is not a simple number.
  function deal(c) {
    const box = el("div", { className: "deal" });
    const [first, ...rest] = (c.discount || "").split(" + "), parts = pieces(first);
    if (AMOUNT.test(parts.what)) {
      const [before, after] = wrap("\u0001", parts).split("\u0001").map((x) => x.trim());
      box.append(...[before && el("span", {}, before), el("b", {}, amount(parts.what)), after && el("span", {}, after), rest.length && el("span", {}, `+ ${offer(rest.join(" + "))}`)].filter(Boolean));
    } else { box.classList.add("words"); box.append(el("b", {}, offer(c.discount) || t("mystery"))); }
    return box;
  }

  // Logo de la marque ; sa première lettre s'il n'existe pas.
  // Logo of the brand; its first letter if there is none. Loaded hidden, shown only if it is good.
  function logo(brand, domain, category) {
    const box = el("span", { className: "logo-box", aria: { "aria-hidden": "true" } }, brand[0].toUpperCase());
    box.style.setProperty("--h", HUES[category] ?? 50);
    if (domain) {
      const img = el("img", { alt: "", width: 32, height: 32, loading: "lazy", referrerPolicy: "no-referrer" });
      img.onload = () => { if (img.naturalWidth > 16) box.replaceChildren(img), box.classList.add("ok"); };
      img.src = `https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=64`;
      box.append(img); // chargé caché, montré seulement s'il est bon
    }
    return box;
  }
  function photo(name, info, size = 40) {
    const box = el("span", { className: "photo", aria: { "aria-hidden": "true" } }, (name || "?")[0].toUpperCase());
    if (info?.a) {
      const img = el("img", { alt: "", width: size, height: size, loading: "lazy", referrerPolicy: "no-referrer", src: `https://yt3.googleusercontent.com/${info.a}=s${size * 2}-c-k-c0x00ffffff-no-rj` });
      img.onerror = () => img.remove();
      box.append(img);
    }
    return box;
  }

  // Copy the code, with an older method if the browser refuses the first one.
  async function copy(c, btn) {
    let ok = true;
    try { await navigator.clipboard.writeText(c.code); }
    catch {
      const t = el("textarea", { value: c.code });
      document.body.append(t); t.select(); ok = document.execCommand("copy"); t.remove();
    }
    if (!ok) return toast(t("copy_fail", { x: c.code }));
    note({ copie: c.id });
    const label = btn.querySelector("span");
    btn.classList.add("done"); label.textContent = t("copied_ok");
    toast(t("copied_toast", { x: c.code, brand: c.brand }));
    setTimeout(() => { btn.classList.remove("done"); label.textContent = t("copy"); }, 1800);
  }

  let toastTimer;
  // Small message at the bottom, for 2.6 s.
  function toast(text) {
    $("toast").textContent = text; $("toast").classList.add("on");
    clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("on"), 2600);
  }

  // « Ce code marche ? » : un vote par code et par navigateur, à nouveau possible après 30 jours.
  // "Does this code work?": one vote per code and per browser, possible again after 30 days.
  const votes = (() => {
    try { return Object.fromEntries(Object.entries(JSON.parse(localStorage.getItem("votes") || "{}")).filter(([, t]) => Date.now() - t < 30 * DAY)); } catch { return {}; }
  })();
  // Result of the votes and Yes / No buttons. Without a server, only the result.
  function feedback(c) {
    const [yes, no] = c.votes || [0, 0];
    const score = yes + no > 0 && el("p", { className: c.dead ? "score dead" : "score" }, c.dead ? t("score_dead", { no, n: yes + no }) : p("score", yes, { yes, n: yes + no }));
    if (!SERVER) return score;
    const thanks = () => el("p", { className: "thanks" }, t("thanks"));
    if (votes[c.id]) return el("div", { className: "vote" }, score, thanks());
    const question = t(c.code ? "ask_code" : "ask_offer");
    const ask = el("div", { className: "ask" }, el("span", {}, question));
    for (const [label, works] of [[t("yes"), true], [t("no"), false]]) {
      const b = el("button", { type: "button", aria: { "aria-label": `${question} ${label} (${c.code || c.brand})` } }, label);
      b.onclick = async () => {
        for (const x of ask.querySelectorAll("button")) x.disabled = true;
        try {
          const r = await fetch(`${SERVER}/noter`, { method: "POST", body: JSON.stringify({ vote: c.id, marche: works }), credentials: "omit", referrerPolicy: "origin" });
          if (!r.ok) throw new Error(r.status);
        } catch {
          for (const x of ask.querySelectorAll("button")) x.disabled = false;
          return toast(t("vote_fail"));
        }
        votes[c.id] = Date.now();
        try { localStorage.setItem("votes", JSON.stringify(votes)); } catch { /* navigation privée */ }
        ask.replaceWith(thanks());
        toast(t(works ? "vote_yes" : "vote_no"));
      };
      ask.append(b);
    }
    return el("div", { className: "vote" }, score, ask);
  }

  // One ticket. `extra`: number of other codes of this brand.
  // To change what a ticket shows, look at `card` below.
  function ticket(c, extra = 0) {
    const src = c.sources[0] || {};
    const heart = el("button", { type: "button", className: "heart", aria: { "aria-pressed": favs.has(c.id), "aria-label": c.code ? t("keep_code", { x: c.code }) : t("keep_offer", { x: c.brand }) } });
    heart.onclick = () => {
      favs.has(c.id) ? favs.delete(c.id) : favs.add(c.id);
      store.set(favs); heart.setAttribute("aria-pressed", favs.has(c.id)); favLabel();
      if (state.favs) update();
    };
    const btn = c.code ? el("button", { type: "button", className: "copy", aria: { "aria-label": t("copy_code", { x: c.code }) } }, el("code", {}, c.code), el("span", {}, t("copy")))
      : el("a", { className: "copy use", href: c.link, target: "_blank", rel: "noopener nofollow sponsored" }, t(c.discount === PARTNER ? "see_site" : "use_offer"));
    if (c.code) btn.onclick = () => copy(c, btn);
    const href = /^https?:\/\//i.test(c.link || "") ? c.link : c.brand_domain ? `https://${c.brand_domain}` : "";
    const info = people.get(src.id);
    const old = c.age > 90 ? t("maybe_expired") : "";
    const video = /^[\w-]{11}$/.test(src.video_id || "") ? `https://www.youtube.com/watch?v=${src.video_id}` : "";
    const more = new Set(c.sources.map((s) => s.channel)).size - 1;
    const fans = [info?.s && t("subs", { n: compact(info.s) }), more > 0 && p("plus_others", more)].filter(Boolean).join(" · ") || t("youtuber");
    const chez = !!state.brand; // page d'une marque : c'est le youtubeur qui change d'un ticket à l'autre
    // Days before the end, and the sentence that goes with it.
    const days = c.expires ? Math.ceil((new Date(c.expires + "T23:59:59") - Date.now()) / DAY) : null;
    const end = days === null ? "" : days <= 1 ? t("last_day") : days <= 7 ? p("days_left", days) : t("until", { d: day(c.expires, { day: "numeric", month: "long" }) });
    // `when`: known condition, translated. `detail`: words of the YouTuber, in their language.
    const detail = T.when[c.when] || c.detail;
    const card = el("article", { className: "ticket" },
      el("div", { className: "head" },
        el("div", { className: "who" }, chez ? photo(src.channel, info, 46) : logo(c.brand, c.brand_domain, c.category),
          chez ? el("h3", {}, link({ channel: src.channel }, src.channel || "YouTube"), el("small", {}, fans))
            : el("h3", {}, link({ brand: c.brand }, c.brand), el("small", {}, about.get(c.brand) || (c.category === "Autre" ? "" : catName(c.category)))), heart),
        deal(c), el("p", { className: "detail" }, detail ? detail[0].toUpperCase() + detail.slice(1) : c.discount === PARTNER ? t("no_discount") : "")),
      el("div", { className: "tail" }, btn,
        (end || c.copies > 2) && el("p", { className: days !== null && days <= 7 ? "end soon" : "end" }, [end, c.copies > 2 && t("copied_week", { n: num(c.copies) })].filter(Boolean).join(" · ")),
        feedback(c),
        !chez && el("div", { className: "giver" }, photo(src.channel, info),
          el("div", {}, link({ channel: src.channel }, src.channel || "YouTube"), el("span", {}, fans))),
        el("div", { className: "others" },
          video && el("a", { href: video, target: "_blank", rel: "noopener", title: src.title }, t("video", { ago: ago(src.published) }) + old),
          extra > 0 ? link({ brand: c.brand }, p("other_codes", extra))
            : href && c.code && el("a", { href, target: "_blank", rel: "noopener nofollow sponsored" }, t("go_site")))));
    card.style.setProperty("--h", HUES[c.category] ?? 50);
    return card;
  }

  // ------------------------------------------------ affichage
  // Add the next tickets; reset = true starts again from the first.
  function draw(reset) {
    const box = $("results");
    if (reset) { box.textContent = ""; shown = 0; }
    const part = groups.slice(shown, shown + PAGE);
    box.append(...part.map((g) => ticket(g.top, g.codes.length - 1)));
    shown += part.length;
    $("more").hidden = shown >= groups.length;
  }

  // Redraw everything according to `state`.
  function update() {
    let { count, flat } = compute();
    // Rien dans cette catégorie ? On cherche partout plutôt que d'afficher une page vide.
    // Nothing in this category? Search everywhere rather than show an empty page.
    if (!count && state.q && state.cat) { state.cat = ""; toUrl(false); ({ count, flat } = compute()); }
    const where = state.favs ? "" : state.brand ? t("where_brand", { x: state.brand }) : state.channel ? t("where_channel", { x: state.channel }) : state.cat ? t("where_cat", { x: catName(state.cat) }) : "";
    $("status").textContent = state.favs ? p("saved_codes", count)
      : state.q ? t("status_q", { codes: p("codes", count), q: state.q, where })
      : flat || state.cat ? p("codes", count) + where : t("status_home", { brands: p("brands", groups.length) });
    $("more").textContent = t(flat ? "more_codes" : "more_brands");
    draw(true);
    if (!groups.length) $("results").append(empty());
    $("clear").textContent = t(state.brand || state.channel ? "all_codes" : "clear");
    $("clear").hidden = !(state.q || state.cat || state.brand || state.channel || state.favs);
    $("favs").setAttribute("aria-pressed", state.favs);
    for (const b of $("cats").children) b.setAttribute("aria-pressed", b.value === state.cat);
    deals(true); abroad(); header();
  }

  // Offres sans code : montrées à part, sous les codes, dès qu'on cherche quelque chose de précis.
  // Offers without a code: shown separately, below the codes, as soon as something precise is searched for.
  function deals(reset) {
    const wanted = state.q || state.brand || state.channel || state.cat || state.favs;
    const list = !wanted ? [] : search(offers.filter((c) => (state.favs ? favs.has(c.id) : here(c)) && (!state.cat || c.category === state.cat) &&
      (!state.brand || c.brand === state.brand) && (!state.channel || c.sources.some((s) => s.channel === state.channel))), state.q)
      .sort((a, b) => (a[0].discount === PARTNER) - (b[0].discount === PARTNER) || b[1] - a[1] || b[0].rank - a[0].rank).map(([c]) => c);
    if (reset) { dealsShown = 0; $("deals-list").textContent = ""; }
    $("deals").hidden = !list.length;
    $("deals-title").textContent = extras(list).join(t("and"));
    $("deals-list").append(...list.slice(dealsShown, dealsShown + 12).map((c) => ticket(c)));
    dealsShown += 12;
    $("deals-more").hidden = dealsShown >= list.length;
    if (reset) $("sort").parentElement.hidden = !groups.length;
    if (reset && list.length && !groups.length) { // pas de « rien trouvé » s'il y a des offres
      $("results").replaceChildren();
      $("status").textContent = state.q ? t("but_q", { q: state.q }) : t("but");
    }
  }

  // « Nike » n'a rien en France mais 12 codes ailleurs : on le dit.
  // "Nike" has nothing in France but 12 codes elsewhere: say so.
  function abroad() {
    const wanted = (state.q || state.brand || state.channel) && !state.favs && state.country !== "*";
    const n = wanted ? search(all.filter((c) => !here(c) && (!state.brand || c.brand === state.brand) && (!state.cat || c.category === state.cat) &&
      (!state.channel || c.sources.some((s) => s.channel === state.channel))), state.q).length : 0;
    $("elsewhere").hidden = !n;
    if (n) $("elsewhere").replaceChildren(el("button", { type: "button", className: "clear", onclick: () => go({ country: "*" }, false) }, p("elsewhere", n)));
  }

  const HOME = {}; // sentence with the figures, prepared by build()
  // Top of the page: general sentence, or brand / YouTuber with its summary.
  function header() {
    const view = state.brand || state.channel;
    $("hero").classList.toggle("mini", !!view);
    $("face").hidden = !view;
    if (!view) {
      $("title").textContent = t("title");
      document.title = state.cat ? `${t("cat_h", { x: catName(state.cat) })} | ${t("site")}` : t("site");
      $("stats").replaceChildren(...HOME.stats || []);
      return;
    }
    const mine = (c) => (state.brand ? c.brand === state.brand : c.sources.some((s) => s.channel === state.channel)) && here(c);
    const codes = all.filter(mine), extra = offers.filter(mine), list = [...codes, ...extra];
    const how = !list.length ? "" : [codes.length && p("codes", codes.length), ...extras(extra)].filter(Boolean).reduce((a, b, i, l) => a + (i === l.length - 1 ? t("and") : ", ") + b);
    const names = (l, max = 3) => { const u = [...new Set(l)]; return u.slice(0, max).join(", ") + (u.length > max ? p("and_others", u.length - max) : ""); };
    const top = [...list].filter((c) => c.discount && c.discount !== PARTNER).sort((a, b) => !!b.code - !!a.code || b.value - a.value)[0];
    const strong = top ? t("strongest", { x: offer(top.discount) }) : "";
    if (state.brand) {
      const c = list.find((x) => x.brand_domain) || list[0];
      $("face").replaceChildren(logo(state.brand, c?.brand_domain, c?.category));
      const kind = codes.length || !extra.length ? "brand_h" : "offer_h";
      $("title").replaceChildren(...rich(kind, { x: el("mark", {}, state.brand) }));
      $("stats").replaceChildren(list.length ? `${about.get(state.brand) ? about.get(state.brand) + " " : ""}${t("brand_stats", { how, who: names(list.flatMap((x) => x.sources.map((s) => s.channel))) })}${strong} ` : `${t("none")} `,
        c?.brand_domain ? el("a", { href: `https://${c.brand_domain}`, target: "_blank", rel: "noopener nofollow" }, c.brand_domain) : "");
      document.title = `${t(kind, { x: state.brand })}${top ? t("colon") + offer(top.discount) : ""} | ${t("site")}`;
    } else {
      const src = list.flatMap((x) => x.sources).find((s) => s.channel === state.channel), info = people.get(src?.id);
      $("face").replaceChildren(photo(state.channel, info, 72));
      $("title").replaceChildren(...rich("channel_h", { x: el("mark", {}, state.channel) }));
      $("stats").replaceChildren(list.length ? `${t("channel_stats", { how, who: names(list.map((x) => x.brand)) })}${info?.s ? ` ${t("subs", { n: compact(info.s) })}.` : ""} ` : `${t("none")} `,
        src?.id ? el("a", { href: `https://www.youtube.com/channel/${src.id}`, target: "_blank", rel: "noopener" }, t("channel_link")) : "");
      document.title = `${t("channel_h", { x: state.channel })} | ${t("site")}`;
    }
  }

  // Message when there is no result.
  function empty() {
    const box = el("div", { className: "empty" });
    if (state.favs) box.append(el("h3", {}, t("no_favs_h")), el("p", {}, t("no_favs")));
    else box.append(el("h3", {}, state.q ? t("no_result_q", { q: state.q }) : t("no_result")), el("p", {}, t(SERVER && state.q ? "noted" : "tip")));
    return box;
  }

  // ------------------------------------------------ recherches notées (mot + pays, rien sur la personne)
  // Recorded searches (word + country, nothing about the person). Nothing is sent if the browser asks not
  // to be tracked.
  const noted = new Set();
  function note(data) {
    const key = JSON.stringify(data.copie ?? norm(data.q));
    if (!SERVER || noted.has(key) || navigator.globalPrivacyControl || navigator.doNotTrack === "1") return;
    noted.add(key);
    fetch(`${SERVER}/noter`, { method: "POST", body: JSON.stringify(data), keepalive: true, credentials: "omit", referrerPolicy: "origin" }).catch(() => { /* tant pis */ });
  }
  const noteSearch = () => {
    const q = $("q").value.trim();
    if (norm(q).length > 1) note({ q, pays: state.country === "*" ? DEFAULTS.country : state.country, trouves: search(all.filter(here), q).length });
  };

  // ------------------------------------------------ navigation (chaque marque et chaque youtubeur a sa page)
  // Navigation: every brand and YouTuber has its own page. PARAMS: field of `state` -> name in the address.
  const PARAMS = { q: "q", sort: "tri", country: "pays" };
  const DEFAULTS = { sort: "best", country: "FR" }; // country: first country of the language, set at the start
  // Address of a view. fromUrl() does the reverse.
  function address(st) {
    const params = new URLSearchParams();
    for (const k in PARAMS) if (st[k] && st[k] !== DEFAULTS[k]) params.set(PARAMS[k], st[k]);
    const path = st.brand && slug(st.brand) ? `${KINDS.brand}/${slug(st.brand)}/` : st.channel && slug(st.channel) ? `${KINDS.channel}/${slug(st.channel)}/` : st.cat ? `${KINDS.cat}/${slug(catName(st.cat))}/` : "";
    if (st.cat && !path.startsWith(KINDS.cat)) params.set("categorie", st.cat);
    return BASE + path + (params.size ? "?" + params : "");
  }
  // La même vue dans une autre langue, avec les youtubeurs de cette langue.
  // The same view in another language, with the YouTubers of that language.
  function elsewhereIn(lang) {
    const params = new URLSearchParams(), kinds = kindsOf(lang);
    for (const k of ["q", "sort"]) if (state[k] && state[k] !== DEFAULTS[k]) params.set(PARAMS[k], state[k]);
    if (state.cat) params.set("categorie", state.cat);
    const path = ["brand", "channel"].filter((k) => state[k] && slug(state[k])).map((k) => `${kinds[k]}/${slug(state[k])}/`)[0] || "";
    return baseOf(lang) + path + (params.size ? "?" + params : "");
  }
  function toUrl(push) {
    const url = address(state);
    if (url !== location.pathname + location.search) history[push ? "pushState" : "replaceState"](null, "", url);
  }
  function fromUrl() {
    const params = new URLSearchParams(location.search);
    for (const k in PARAMS) state[k] = params.get(PARAMS[k]) || (k === "country" ? state.country : DEFAULTS[k] || "");
    if (state.country !== "*" && !index.countries[state.country]) state.country = DEFAULTS.country;
    if (!$("sort").querySelector(`[value="${CSS.escape(state.sort)}"]`)) state.sort = "best";
    const [kind, name] = location.pathname.slice(BASE.length).split("/");
    state.cat = params.get("categorie") || (kind === KINDS.cat ? [...Object.keys(HUES), "Autre"].find((c) => slug(catName(c)) === name) || "" : "");
    state.brand = params.get("marque") || (kind === KINDS.brand && name ? slugs.brand.get(name) || name : "");
    state.channel = params.get("chaine") || (kind === KINDS.channel && name ? slugs.channel.get(name) || name : "");
    // Page d'une marque absente du pays choisi : on montre tous les pays plutôt qu'une page vide.
    // Page of a brand missing from the chosen country: show all countries rather than an empty page.
    const mine = (c) => (state.brand ? c.brand === state.brand : c.sources.some((s) => s.channel === state.channel));
    if ((state.brand || state.channel) && ![...all, ...offers].some((c) => mine(c) && here(c)) && [...all, ...offers].some(mine)) state.country = "*";
    $("q").value = state.q; $("sort").value = state.sort; $("country").value = state.country;
  }
  // Ouvre une nouvelle vue (marque, youtubeur, catégorie...) et remonte aux résultats.
  // Open a new view (brand, YouTuber, category...) and go back up to the results.
  function go(change, reset = true) {
    if (reset) Object.assign(state, { q: "", cat: "", brand: "", channel: "", favs: false });
    Object.assign(state, change);
    $("q").value = state.q;
    if (change.country) { $("country").value = change.country; build(); }
    toUrl(true); update();
    if (change.brand || change.channel) scrollTo({ top: 0, behavior: "instant" });
    else if ($("codes").getBoundingClientRect().top < 0 || change.q) $("codes").scrollIntoView();
  }
  // Vrai lien (clic du milieu, moteurs de recherche), mais sans recharger la page.
  // Real link (middle click, search engines), but without reloading the page.
  function link(change, ...kids) {
    const a = el("a", { href: address({ ...DEFAULTS, country: state.country, ...change }) }, ...kids);
    a.onclick = (e) => { if (e.metaKey || e.ctrlKey || e.shiftKey) return; e.preventDefault(); go(change); };
    return a;
  }

  // ------------------------------------------------ parties fixes
  const favLabel = () => { $("favs").textContent = t("favs") + (favs.size ? ` (${favs.size})` : ""); };

  const tally = (list) => list.reduce((m, k) => m.set(k, (m.get(k) || 0) + 1), new Map());
  let everyone = false;

  // Parts that only depend on the country: figures, popular brands, categories, headline tickets,
  // YouTubers, list from A to Z.
  function build() {
    const mine = all.filter(here);
    const brands = tally(mine.map((c) => c.brand));
    const givers = tally(mine.flatMap((c) => [...new Set(c.sources.map((s) => s.channel))]));
    const faces = new Map(mine.flatMap((c) => c.sources.map((s) => [s.channel, people.get(s.id)])));

    HOME.stats = [...rich("country_stats", { country: state.country === "*" ? t("everywhere") : countryName(state.country),
      codes: el("b", {}, p("codes", mine.length)), brands: el("b", {}, p("brands", brands.size)), people: el("b", {}, p("youtubers", givers.size)) }),
      ...(links.size ? rich("extra_stats", { offers: el("b", {}, p("offers", offers.filter((c) => here(c) && c.discount !== PARTNER).length)) }) : [])];
    const strong = (b) => brands.get(b) + (mine.some((c) => c.brand === b && c.age < 14) ? 3 : 0);
    const general = new Set(mine.filter((c) => c.category === "Généraliste").map((c) => c.brand));
    $("popular").replaceChildren(...[...brands.keys()].filter((b) => !general.has(b)).sort((a, b) => strong(b) - strong(a)).slice(0, 6).map((b) => link({ brand: b }, b)));

    const cats = [...tally(mine.map((c) => c.category))].sort((a, b) => (a[0] === "Autre") - (b[0] === "Autre") || b[1] - a[1]);
    const chip = (label, value, n) => {
      const b = el("button", { type: "button", value, onclick: () => go({ cat: value, sort: state.sort }) }, label, el("small", {}, num(n)));
      value ? b.style.setProperty("--h", HUES[value] ?? 50) : b.classList.add("all");
      return b;
    };
    $("cats").replaceChildren(chip(t("all"), "", mine.length), ...cats.map(([c, n]) => chip(catName(c), c, n)));

    // À la une : trois marques connues, récentes, avec une vraie réduction.
    // Headlines: three well-known, recent brands, with a real discount, one per category.
    const pick = new Map();
    for (const c of [...mine].sort((a, b) => (brands.get(b.brand) - brands.get(a.brand)) || b.rank - a.rank))
      if (c.category !== "Généraliste" && c.category !== "Autre" && /^-\d+[%€]$/.test(c.discount || "") && c.value <= 50 && c.age < 60 && c.code.length <= 13 && c.brand.length <= 14 && !pick.has(c.category)) pick.set(c.category, c);
    $("fan").replaceChildren(...[...pick.values()].slice(0, 3).reverse().map((c) => ticket(c)));

    const person = ([name, n]) => link({ channel: name }, photo(name, faces.get(name), 44), el("b", {}, name), el("small", {}, p("codes", n)));
    const best = [...givers].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], LANG));
    const list = everyone ? [...givers].sort((a, b) => a[0].localeCompare(b[0], LANG, { sensitivity: "base" })) : best.slice(0, 24);
    $("people").replaceChildren(...list.map(person));
    $("all-people").hidden = best.length <= 24;
    $("all-people").textContent = everyone ? t("only_first") : t("see_people", { n: num(best.length) });

    const letters = new Map();
    for (const b of [...new Set([...brands.keys(), ...offers.filter(here).map((c) => c.brand)])].sort((a, b) => a.localeCompare(b, LANG, { sensitivity: "base" }))) {
      const l = /^[a-z]/.test(norm(b)) ? norm(b)[0].toUpperCase() : "0–9";
      (letters.get(l) || letters.set(l, []).get(l)).push(b);
    }
    $("letters").replaceChildren(...[...letters.keys()].map((l) => el("a", { href: `#lettre-${l[0]}`, onclick: (e) => { e.preventDefault(); document.getElementById(`lettre-${l[0]}`).scrollIntoView(); } }, l)));
    $("brands").replaceChildren(...[...letters].map(([l, list]) => el("div", { id: `lettre-${l[0]}` }, el("h3", {}, l),
      ...list.map((b) => link({ brand: b }, b, brands.get(b) > 1 && el("small", {}, ` ${brands.get(b)}`))))));

    $("sort").querySelector('[value="copied"]').hidden = !mine.some((c) => c.copies);
  }

  // List of countries and date of the last update.
  function countries() {
    const list = Object.entries(index.countries).sort((a, b) => (b[0] === DEFAULTS.country) - (a[0] === DEFAULTS.country) || b[1] - a[1]);
    const total = index.total || 0;
    $("country").replaceChildren(...list.map(([c, n]) => el("option", { value: c }, `${flag(c)} ${countryName(c)} (${num(n)})`)),
      el("option", { value: "*" }, `${t("all_countries")} (${num(total)})`));
    const d = new Date(index.updated_at);
    if (!isNaN(d)) $("updated").textContent = t("updated", { d: day(d, { day: "numeric", month: "long", year: "numeric" }) });
  }

  // Grand compteur : tous les codes montrés sur le site, tous pays confondus.
  // Big counter: all the codes shown on the site, all countries together. Rises for 0.9 s, except for
  // people who ask for less motion.
  function counter() {
    const total = index.total || 0, n = Object.keys(index.countries).length;
    const box = $("counter"), digits = box.querySelector(".digits");
    const show = (v) => digits.replaceChildren(...num(v).replace(/\s/g, " ").split("").map((ch) => el("i", { className: /\d/.test(ch) ? "" : "gap" }, ch)));
    box.querySelector(".what").textContent = t("counter_what") + (n > 1 ? t("in_countries", { n }) : "");
    box.setAttribute("aria-label", `${num(total)} ${t("counter_what")}`);
    $("q").placeholder = t("search_in", { n: num(total) });
    show(total);
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden) return;
    const start = performance.now(), from = Math.round(total * .8);
    const step = (now) => {
      const t = Math.min(1, (now - start) / 900);
      show(Math.round(from + (total - from) * (1 - (1 - t) ** 3)));
      if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
    setTimeout(() => show(total), 1100); // si l'onglet s'endort pendant l'animation, le vrai nombre reste affiché
  }

  const langsOf = (country) => Object.keys(index.markets).filter((l) => country === "*" || index.markets[l].includes(country));
  // Read the file of a language, only once.
  function load(lang) {
    if (!loaded.has(lang)) loaded.set(lang, fetch(`${ROOT}data/codes-${lang}.json?${encodeURIComponent(index.updated_at)}`)
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then((d) => {
        for (const [id, who] of Object.entries(d.people)) people.set(id, who);
        if (LANG === "fr") for (const [b, text] of Object.entries(d.about || {})) about.set(b, text);
        for (const o of d.offers || []) if (!links.has(o.id)) links.set(o.id, prepare(o));
        for (const c of d.codes) if (!ids.has(c.id)) ids.set(c.id, prepare(c));
      }));
    return loaded.get(lang);
  }
  async function loadAll(langs) {
    await Promise.all(langs.map(load));
    all = [...ids.values()]; offers = [...links.values()];
    for (const c of [...all, ...offers]) {
      if (!slugs.brand.has(slug(c.brand))) slugs.brand.set(slug(c.brand), c.brand);
      for (const s of c.sources) if (!slugs.channel.has(slug(s.channel))) slugs.channel.set(slug(s.channel), s.channel);
    }
  }
  // Pays retenu : celui de la dernière visite, sinon celui du navigateur (fr-BE -> Belgique), sinon le premier de la langue.
  // Country used: that of the last visit, otherwise that of the browser (fr-BE -> Belgium), otherwise the first one
  // of the language.
  function firstCountry() {
    let saved = ""; try { saved = localStorage.getItem("pays") || ""; } catch { /* navigation privée */ }
    const regions = (navigator.languages || []).map((l) => l.split("-")[1]);
    const guess = (index.markets[LANG] || []).find((c) => regions.includes(c)) || DEFAULTS.country;
    return [new URLSearchParams(location.search).get("pays"), saved, guess].find((c) => c && (c === "*" || index.countries[c])) || DEFAULTS.country;
  }

  // ------------------------------------------------ événements
  // What each button and field does. The search waits for 120 ms without typing.
  let typing;
  $("q").addEventListener("input", () => {
    clearTimeout(typing);
    typing = setTimeout(() => {
      Object.assign(state, { q: $("q").value.trim(), brand: "", channel: "", favs: false });
      toUrl(false); update();
    }, 120);
  });
  $("q").addEventListener("change", noteSearch); // recherche finie : le champ est quitté ou validé
  $("form").addEventListener("submit", (e) => { e.preventDefault(); clearTimeout(typing); $("q").blur(); go({ q: $("q").value.trim(), cat: state.cat }); });
  $("sort").onchange = () => { state.sort = $("sort").value; toUrl(false); update(); };
  $("country").onchange = async () => {
    const c = $("country").value;
    try { localStorage.setItem("pays", c); } catch { /* navigation privée */ }
    await loadAll(langsOf(c)).catch(() => toast(t("fail_country")));
    go({ country: c }, !(state.q || state.cat));
  };
  $("all-people").onclick = () => { everyone = !everyone; build(); if (!everyone) $("youtubeurs").scrollIntoView(); };
  $("favs").onclick = () => go({ favs: !state.favs });
  $("clear").onclick = () => go({});
  $("deals-more").onclick = () => deals(false);
  $("more").onclick = () => draw(false);
  addEventListener("popstate", () => { const before = state.country; Object.assign(state, { favs: false, country: DEFAULTS.country }); fromUrl(); if (before !== state.country) build(); update(); });

  // L'adresse change quand on ouvre une marque : les liens de la page doivent rester justes.
  // The address changes when a brand is opened: the links of the page must stay right.
  for (const a of document.querySelectorAll('a[href]:not([href^="#"])')) a.href = a.href;
  $("privacy").hidden = !SERVER;

  // ------------------------------------------------ langue
  const json = (path) => fetch(ROOT + path).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
  const VERSION = new URL(document.querySelector('script[src*="app.js"]').src).search; // ?v=8 : jamais de vieux textes
  const langue = { get: () => { try { return localStorage.getItem("langue"); } catch { return null; } }, set: (l) => { try { localStorage.setItem("langue", l); } catch { /* navigation privée */ } } };

  // Texts of the language, then the page itself if it was written in French (404.html serves every language).
  async function language() {
    T = await json(`langues/${LANG}.json${VERSION}`);
    SYN = Object.fromEntries(Object.entries(T.synonyms).map(([k, v]) => [k, v.split(" ")]));
    EMPTY = new Set(T.stop.split(" "));
    $("lang").value = LANG;
    if (document.documentElement.lang === LANG) return;
    document.documentElement.lang = LANG;
    for (const n of document.querySelectorAll("[data-t]")) n.textContent = t(n.dataset.t);
    for (const n of document.querySelectorAll("[data-ta]")) for (const pair of n.dataset.ta.split(",")) { const [name, key] = pair.split(":"); n.setAttribute(name, t(key)); }
    document.querySelector(".logo").href = BASE; $("mentions").href = `${BASE}mentions.html`;
  }

  // Le visiteur lit une autre langue ? On propose, sans jamais le déplacer de force.
  // Does the visitor read another language? Offer it, without ever moving them by force.
  async function suggest() {
    const wanted = (navigator.languages || []).map((l) => l.slice(0, 2).toLowerCase()).find((l) => LANGS.includes(l));
    if (langue.get() || !wanted || wanted === LANG) return;
    const { texts } = await json(`langues/${wanted}.json${VERSION}`);
    const bar = el("div", { className: "suggest", lang: wanted }, el("a", { href: elsewhereIn(wanted), onclick: () => langue.set(wanted) }, texts.suggest),
      el("button", { type: "button", onclick: () => { langue.set(LANG); bar.remove(); } }, texts.close));
    document.body.prepend(bar);
  }
  $("lang").onchange = () => { const l = $("lang").value; langue.set(l); location.href = elsewhereIn(l); };

  (async () => {
    try {
      [index] = await Promise.all([json("data/index.json"), language()]);
      DEFAULTS.country = index.markets[LANG]?.[0] || "FR";
      favLabel();
      if (index.about?.includes(LANG)) for (const [b, text] of Object.entries(await json(`data/about-${LANG}.json${VERSION}`))) about.set(b, text);
      state.country = firstCountry();
      countries(); counter();
      const page = location.pathname.slice(BASE.length) || location.search.includes("chaine=") || location.search.includes("marque=");
      // Une page de marque a besoin de toutes les langues ; l'accueil, seulement de celle du pays.
      // A brand page needs all languages; the home page only that of the country.
      await loadAll(page ? Object.keys(index.markets) : langsOf(state.country));
      fromUrl(); build(); update(); toUrl(false);
      suggest().catch(() => { /* tant pis */ });
      if (state.q || state.cat) $("codes").scrollIntoView({ behavior: "instant" }); // lien partagé
      // Le reste arrive ensuite, pour signaler les codes trouvés dans d'autres pays.
      // The rest comes next, to point out codes found in other countries.
      await loadAll(Object.keys(index.markets));
      if (state.q || state.favs) update();
    } catch (e) {
      console.error(e);
      $("status").textContent = t("fail_load") || "Les codes n'ont pas pu être chargés. Recharge la page dans un instant.";
    }
  })();
})();
