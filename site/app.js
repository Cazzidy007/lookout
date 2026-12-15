(() => {
  const data = window.LOOKOUT;
  const $ = (s, el = document) => el.querySelector(s);
  const stage = $("#stage");
  const FRESH_DAYS = 120;      // counts as new for this long
  const JUST_OUT_DAYS = 365;

  // ---- small helpers
  const midnight = d => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const today = midnight(new Date());
  const asDate = s => { const [y, m = 1, d = 1] = s.split("-").map(Number); return new Date(y, m - 1, d); };
  const exact = t => t.date.length === 10;
  const daysAway = t => Math.round((asDate(t.date) - today) / 864e5);
  const isOut = t => !t.upcoming && daysAway(t) <= 0;
  const isFresh = t => exact(t) && isOut(t) && daysAway(t) >= -FRESH_DAYS;
  const el = (tag, props = {}, ...kids) => {
    const n = Object.assign(document.createElement(tag), props);
    n.append(...kids.filter(k => k !== null && k !== undefined && k !== ""));
    return n;
  };
  const list = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a.at(-1);
  const store = {
    get(k, fallback) { try { return JSON.parse(localStorage.getItem("lookout." + k)) ?? fallback; } catch { return fallback; } },
    set(k, v) { try { localStorage.setItem("lookout." + k, JSON.stringify(v)); } catch { /* private window: forget it when the tab closes */ } },
  };
  const longDate = t => asDate(t.date).toLocaleDateString("en-US",
    { month: "long", day: "numeric", ...(asDate(t.date).getFullYear() !== today.getFullYear() && { year: "numeric" }) });

  const seen = new Set(store.get("seen", []));
  const recent = store.get("recent", {});       // what was shown lately, per mood
  let freeOnly = store.get("free", false);
  let lastSeen = null;
  let looked = 0;               // picks shown in this visit

  // ---- choosing
  const isFree = t => (t.where || []).some(w => w.kind === "free");
  const ukOnly = t => t.where?.length > 0 && t.where.every(w => w.kind === "uk");
  const outOfReach = ukOnly;          // can't be watched in the US yet, so never picked for tonight
  const pool = mood => data.titles.filter(t => t.mood === mood && isOut(t) && !outOfReach(t) && !seen.has(t.id));
  function choose(mood) {
    let options = pool(mood);
    if (freeOnly && options.some(isFree)) options = options.filter(isFree);
    if (!options.length) return null;
    let shown = (recent[mood] || []).filter(id => options.some(t => t.id === id));
    if (shown.length >= options.length) shown = shown.slice(-1);          // been through them all, start over
    const left = options.filter(t => !shown.includes(t.id));
    const from = left.length ? left : options;
    const weights = from.map(t => isFresh(t) ? 4 : t.picked ? 2 : 1);      // lean towards new ones, then the hand-picked
    let r = Math.random() * weights.reduce((a, b) => a + b, 0);
    const pick = from.find((_, i) => (r -= weights[i]) < 0) || from[0];
    recent[mood] = [...shown, pick.id];
    store.set("recent", recent);
    return pick;
  }

  // ---- cards
  // A photo when there is one, otherwise (or if it fails to load) the drawing.
  function picture(t, className) {
    const box = el("span", { className });
    const drawing = () => { box.innerHTML = COVERS(t); };
    if (t.image) box.append(el("img", { alt: "", src: t.image.replace("/w1280/", className === "still" ? "/w1280/" : "/w780/"), loading: "lazy", onerror: drawing }));
    else drawing();
    return box;
  }
  function card(t, { tag, small, when, blurb, go }) {
    const line = (className, text) => text ? el("span", { className, textContent: text }) : null;
    const n = el(tag, { className: "card" }, picture(t, "cover"),
      el("span", { className: "cap" },
        el("span", { className: "small" }, line("when", small), line("name", t.title)),
        el("span", { className: "big" }, line("when", when), line("name", t.title), line("blurb", blurb))));
    n.querySelectorAll(".cover, .cap").forEach(x => x.setAttribute("aria-hidden", "true"));
    n.setAttribute("aria-label", [t.title, when, blurb].filter(Boolean).join(". "));
    go(n);
    return n;
  }
  // One card in the row is always open. Because they swap width, the row never jumps under the cursor.
  function rowOfCards(row, nodes) {
    row.replaceChildren(...nodes);
    const cards = nodes.filter(n => n.classList.contains("card"));
    const open = n => {
      cards.forEach(c => c.classList.toggle("on", c === n));
      clearTimeout(row.nudge);
      row.nudge = setTimeout(() => {
        const a = n.getBoundingClientRect(), b = row.getBoundingClientRect(), pad = parseFloat(getComputedStyle(row).paddingLeft);
        const by = a.right > b.right - pad ? a.right - b.right + pad : a.left < b.left + pad ? a.left - b.left - pad : 0;
        if (by && row.scrollWidth > row.clientWidth) row.scrollBy({ left: by, behavior: "smooth" });
      }, 520);
    };
    if (cards[0]) cards[0].classList.add("on");
    cards.forEach(n => {
      let tapped = false;
      n.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") open(n); });
      n.addEventListener("pointerdown", e => { tapped = e.pointerType !== "mouse" && !n.classList.contains("on"); });
      n.addEventListener("focus", () => { if (!tapped) open(n); });
      n.addEventListener("click", e => { if (tapped) { e.preventDefault(); e.stopImmediatePropagation(); tapped = false; open(n); } }, true);
    });
  }

  // ---- showing a pick
  function size(t) {
    if (t.type === "series") return t.episodes ? `${t.episodes} episodes` : "Series";
    const one = /^(NOVA|Nature|Secrets of the Dead): /.test(t.title) ? "One episode" : "Film";
    return t.minutes ? `${one}, ${t.minutes} minutes` : one;
  }
  function facts(t) {
    const s = [`${t.maker}, ${t.date.slice(0, 4)}.`, `${size(t)}${t.voice ? `, with ${t.voice}` : ""}.`];
    if (isFresh(t)) s.unshift(daysAway(t) === 0 ? "New, out today." : `New, out since ${longDate(t)}.`);
    return s.join(" ");
  }
  function watchButton(t) {
    const direct = t.link && !/justwatch\.com|themoviedb\.org/.test(t.link);
    const w = (t.where || [])[0];
    const label = direct && w ? `Watch ${w.kind === "free" ? "free " : ""}on ${w.name}` : "Find where to watch";
    return el("a", { className: "btn go", href: t.link, target: "_blank", rel: "noopener", textContent: label });
  }
  function whereLine(t) {
    const w = t.where || [];
    if (!w.length) return "";
    if (ukOnly(t)) return `On ${list(w.map(x => x.name))}, not in the US yet.`;
    if (w.length === 1 && w[0].name === "PBS" && w[0].kind === "sub") return "On PBS, where older episodes may need a station membership.";
    return `${w.every(x => x.kind === "rent") ? "To rent or buy on" : "On"} ${list(w.map(x => x.name))}.`;
  }
  function show(mood, t, focus = true) {
    looked++;
    const band = $(`.band[data-mood=${mood}]`);
    const box = $(".pick", band);
    box.replaceChildren();
    void box.offsetWidth;                                                  // restart the fade
    const text = el("div");
    if (!t) {
      text.append(el("h3", { tabIndex: -1, textContent: "You've seen them all" }),
        el("p", { className: "hook", textContent: "Try another mood, or bring a few back from the full list below." }));
    } else {
      const again = el("button", { type: "button", className: "btn", textContent: "Another one" });
      again.onclick = () => { lastSeen = null; show(mood, choose(mood)); };
      const done = el("button", { type: "button", textContent: "I've seen it" });
      done.onclick = () => { mark(t.id, true); lastSeen = t; show(mood, choose(mood)); };
      const share = el("button", { type: "button", textContent: "Share it" });
      share.onclick = async () => {
        const url = location.origin + location.pathname + "#" + t.id;
        if (navigator.share && matchMedia("(hover: none)").matches) return navigator.share({ title: t.title, text: `${t.title}: ${t.hook}`, url }).catch(() => {});
        try { await navigator.clipboard.writeText(url); share.textContent = "Link copied"; } catch { prompt("Copy this link", url); }
      };
      const side = el("div", { className: "side" }, done, share);
      if (pool(mood).some(isFree) && !pool(mood).every(isFree)) {
        const box = el("input", { type: "checkbox", checked: freeOnly });
        box.onchange = () => { freeOnly = box.checked; store.set("free", freeOnly); if (freeOnly && !isFree(t)) show(mood, choose(mood)); };
        side.append(el("label", {}, box, "Only free ones"));
      }
      text.append(
        el("h3", { tabIndex: -1, textContent: t.title, className: t.title.length > 26 ? "long" : "" }),
        el("p", { className: "hook", textContent: t.hook }),
        el("p", { className: "facts", textContent: [facts(t), whereLine(t)].filter(Boolean).join(" ") }),
        el("div", { className: "act" }, watchButton(t), again), side);
    }
    if (lastSeen) {
      const gone = lastSeen;
      const undo = el("button", { type: "button", textContent: "Undo" });
      undo.onclick = () => { mark(gone.id, false); lastSeen = null; show(mood, gone); };
      const line = el("div", { className: "side" }, el("span", { textContent: `${gone.title} won't come up again.` }), undo);
      text.append(line);
    }
    box.append(text);
    band.classList.toggle("pictured", !!t);
    if (t) box.append(picture(t, "still"));
    open(mood, t?.id);        // the address always points at what's on screen, so it can be shared
    if (focus) $("h3", box).focus({ preventScroll: true });
  }
  function open(mood, id) {
    document.querySelectorAll(".band").forEach(b => {
      const on = b.dataset.mood === mood;
      b.classList.toggle("open", on);
      $("h2 button", b).setAttribute("aria-expanded", on);
    });
    clearTimeout(intent);
    peek(null);
    if (mood) stage.dataset.open = mood;
    else { if (stage.dataset.open) fillPeek(stage.dataset.open); delete stage.dataset.open; }
    history.replaceState(null, "", mood ? "#" + (id || mood) : location.pathname + location.search);
  }

  // ---- pointing at a mood
  let intent;
  function peek(mood) {
    document.querySelectorAll(".band").forEach(b => b.classList.toggle("peeking", b.dataset.mood === mood));
    if (mood) stage.dataset.peek = mood; else delete stage.dataset.peek;
  }
  function fillPeek(mood) {
    const all = pool(mood).map(t => [Math.random(), t]).sort((a, b) => a[0] - b[0]).map(x => x[1]);
    const fresh = all.filter(isFresh).sort((a, b) => b.date.localeCompare(a.date)).slice(0, 2);
    const covers = new Set();          // no two cards with the same drawing
    const four = [...fresh, ...all.filter(t => !fresh.includes(t))]
      .filter(t => t.image || !t.cover || (!covers.has(t.cover) && covers.add(t.cover))).slice(0, 4);
    const surprise = el("button", { type: "button", className: "surprise", textContent: "Pick one for me" });
    surprise.onclick = () => { lastSeen = null; show(mood, choose(mood)); };
    const row = el("div", { className: "cards" });
    rowOfCards(row, [surprise, ...four.map(t => card(t, {
      tag: "button", blurb: [isFresh(t) ? "New." : "", size(t) + ".", whereLine(t)].filter(Boolean).join(" "),
      go: n => { n.type = "button"; n.onclick = () => { lastSeen = null; show(mood, t); }; },
    }))]);
    $(`.band[data-mood=${mood}] .peek`).replaceChildren(row);
  }

  document.querySelectorAll(".band").forEach(b => {
    const mood = b.dataset.mood;
    fillPeek(mood);
    b.addEventListener("pointerenter", e => {
      if (e.pointerType !== "mouse" || stage.dataset.open) return;
      clearTimeout(intent);
      intent = setTimeout(() => peek(mood), stage.dataset.peek ? 60 : 110);      // ignore a cursor just passing through
    });
    b.addEventListener("focusin", e => { if (!stage.dataset.open && e.target.matches(":focus-visible")) peek(mood); });
    $("h2 button", b).onclick = () => {
      if (b.classList.contains("open")) return open(null);
      lastSeen = null;
      show(mood, choose(mood));
      if (stage.getBoundingClientRect().top < -80) scrollTo({ top: 0 });
    };
  });
  stage.addEventListener("pointerleave", () => { clearTimeout(intent); peek(null); });
  stage.addEventListener("focusout", e => { if (!stage.contains(e.relatedTarget)) peek(null); });
  $("#home").onclick = e => { e.preventDefault(); open(null); scrollTo({ top: 0 }); };
  addEventListener("keydown", e => { if (e.key === "Escape") open(null); });

  // ---- coming up and just out
  function when(t) {
    if (!exact(t)) return `Sometime in ${t.date.slice(0, 4)}`;
    const n = daysAway(t);
    return n === 0 ? "Today" : n === 1 ? "Tomorrow" : n === -1 ? "Yesterday" : longDate(t);
  }
  const shortDate = t => !exact(t) ? t.date.slice(0, 4) : Math.abs(daysAway(t)) <= 1 ? when(t)
    : asDate(t.date).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  function shelf(id, titles, empty) {
    const row = $(id), head = $(".head", row.parentElement);
    if (!titles.length) return row.replaceWith(el("p", { textContent: empty }));
    rowOfCards(row, titles.map(t => card(t, {
      tag: "a", small: shortDate(t), when: when(t) + (t.where?.length ? `, on ${list(t.where.map(w => w.name))}` : ""), blurb: t.hook,
      go: n => { n.classList.add(t.mood); Object.assign(n, { href: t.link, target: "_blank", rel: "noopener" }); },
    })));
    const arrows = [["Back", "M11 2L4 9l7 7", -1], ["Forward", "M7 2l7 7-7 7", 1]].map(([name, d, way]) => {
      const b = el("button", { type: "button" });
      b.setAttribute("aria-label", name);
      b.innerHTML = `<svg viewBox="0 0 18 18" aria-hidden="true"><path d="${d}" fill="none" stroke="currentColor" stroke-width="3"/></svg>`;
      b.onclick = () => row.scrollBy({ left: way * row.clientWidth * .7, behavior: "smooth" });
      return b;
    });
    const update = () => {
      const room = row.scrollWidth - row.clientWidth;
      arrows.forEach((b, i) => { b.hidden = room < 4; b.disabled = i ? row.scrollLeft > room - 4 : row.scrollLeft < 4; });
    };
    head.append(...arrows);
    row.addEventListener("scroll", update, { passive: true });
    addEventListener("resize", update);
    update();
  }
  const soon = data.titles.filter(t => !isOut(t))
    .sort((a, b) => (exact(b) - exact(a)) || a.date.localeCompare(b.date));
  shelf("#soon", soon, "Nothing good has a release date right now. This fills in by itself.");
  shelf("#out", data.titles.filter(t => exact(t) && isOut(t) && daysAway(t) >= -JUST_OUT_DAYS).slice(0, 12), "Nothing new lately. This fills in by itself.");
  const first = soon.find(exact);
  if (first) {
    const n = daysAway(first);
    Object.assign($("#next"), { hidden: false, textContent: `${n === 1 ? "Tomorrow" : longDate(first)}: ${first.title}` });
  }

  // ---- the full list
  const names = { space: "Space", nature: "Nature", history: "History" };
  const ready = data.titles.filter(isOut);
  const year = t => +t.date.slice(0, 4);
  const sortName = t => t.title.replace(/^(The|A|An) /, "");
  const newest = (a, b) => b.date.localeCompare(a.date) || sortName(a).localeCompare(sortName(b));
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

  // Makers are written many ways ("BBC Studios", "Natural History Unit"). Whoever is named first gets the credit.
  const studios = [["BBC", /\bbbc\b|natural history unit/i], ["PBS", /\bpbs\b|^nature$|\bnova\b|secrets of the dead|\bwgbh\b|\bgbh\b|\bwnet\b/i],
    ["National Geographic", /national geographic/i], ["Silverback Films", /silverback/i], ["Cosmos Studios", /cosmos studios|carl sagan/i],
    ["Lion Television", /lion (tv|television)/i], ["Plimsoll", /plimsoll/i], ["Ken Burns", /florentine/i], ["Werner Herzog", /herzog/i],
    ["NASA", /\bnasa\b/i], ["Smithsonian", /smithsonian/i]];
  const studio = t => studios.map(([name, rx]) => [name, t.maker.search(rx)]).filter(s => s[1] >= 0).sort((a, b) => a[1] - b[1])[0]?.[0] || t.maker.split(/ (?:and|for) /)[0];
  const length = t => t.type !== "series" ? 0 : t.episodes && t.episodes <= 6 ? 1 : 2;
  const service = t => outOfReach(t) ? "Not in the US" : t.where?.[0]?.name || "Look it up";

  // Each way to arrange the list: how to name a title's group, and the order the groups go in.
  const ways = {
    Year: { group: t => year(t) >= 2020 ? `${year(t)}` : `${Math.floor(year(t) / 10) * 10}s`, order: (a, b) => b.name.localeCompare(a.name) },
    Studio: { group: studio, rest: "Everyone else", min: 3 },
    Mood: { group: t => names[t.mood], order: (a, b) => Object.values(names).indexOf(a.name) - Object.values(names).indexOf(b.name) },
    Length: { group: t => ["One sitting", "A few evenings", "A long haul"][length(t)], note: ["Films and single episodes", "Series of up to 6 episodes", "7 episodes or more"],
      order: (a, b) => length(a.items[0]) - length(b.items[0]) },
    "A to Z": { group: t => { const c = sortName(t)[0].toUpperCase(); return c < "G" ? "A to F" : c < "N" ? "G to M" : c < "T" ? "N to S" : "T to Z"; },
      order: (a, b) => a.name.localeCompare(b.name), sort: (a, b) => sortName(a).localeCompare(sortName(b)) },
  };
  // Grouping by service is only useful once the daily check has filled in where most things stream.
  if (ready.filter(t => t.where?.length).length > ready.length * .6) ways.Service = { group: service, rest: "Look it up", min: 2, last: "Not in the US" };

  const heat = ["#5A1D17", "#78291C", "#963A24", "#B24A2C", "#CB5630", "#E8912F", "#F5B82E"];
  // Any number of layers, evenly spread from cool rock to the molten core.
  function depth(i, n) {
    const at = (n < 2 ? 0 : i / (n - 1)) * (heat.length - 1), low = Math.min(Math.floor(at), heat.length - 2), mix = at - low;
    const rgb = h => [1, 3, 5].map(k => parseInt(h.slice(k, k + 2), 16)), [a, b] = [rgb(heat[low]), rgb(heat[low + 1])];
    return [`rgb(${a.map((v, k) => Math.round(v + (b[k] - v) * mix)).join(" ")})`, at > 4.5 ? "#2A1208" : "#F7F5EE"];
  }
  const moodGround = { Space: ["#1D2B7B"], Nature: ["#BFE3E0", "#1D2B7B"], History: ["#963A24"] };
  let by = ways[store.get("arrange", "Year")] ? store.get("arrange", "Year") : "Year";
  let only = "", wanted = "", hideSeen = store.get("hide", false);

  function groups() {
    const way = ways[by], found = new Map();
    const words = wanted.toLowerCase().split(/\s+/).filter(Boolean);
    const text = t => [t.title, t.maker, t.voice, studio(t), t.hook, t.date.slice(0, 4)].join(" ").toLowerCase();
    ready.filter(t => (!only || t.mood === only) && !(hideSeen && seen.has(t.id)) && words.every(w => text(t).includes(w)))
      .forEach(t => { const g = way.group(t); found.set(g, [...(found.get(g) || []), t]); });
    let out = [...found].map(([name, items]) => ({ name, items }));
    if (way.min && !words.length) {
      const small = out.filter(g => g.name !== way.rest && g.items.length < way.min);
      if (small.length) {
        out = out.filter(g => !small.includes(g));
        let rest = out.find(g => g.name === way.rest);
        if (!rest) out.push(rest = { name: way.rest, items: [] });
        rest.items.push(...small.flatMap(g => g.items));
      }
    }
    out.forEach(g => g.items.sort(way.sort || newest));
    return out.sort(way.order || ((a, b) => (a.name === way.last) - (b.name === way.last) || (a.name === way.rest) - (b.name === way.rest) || b.items.length - a.items.length || a.name.localeCompare(b.name)));
  }

  const tiles = new Map();          // built once, then moved around
  function tile(t) {
    if (tiles.has(t.id)) return tiles.get(t.id);
    const link = el("a", { href: t.link, target: "_blank", rel: "noopener", textContent: t.title });
    const toggle = el("button", { type: "button", className: "btn" });
    toggle.onclick = () => mark(t.id, !seen.has(t.id));
    const go = watchButton(t);
    const stamp = el("span", { className: "stamp" });
    stamp.innerHTML = '<svg viewBox="0 0 20 20" role="img" aria-label="Seen"><path d="M3 10.5l5 5L17 5" fill="none" stroke="currentColor" stroke-width="3.5"/></svg>';
    const li = el("li", { className: "tile" }, el("div", { className: "in" },
      picture(t, "cover"), stamp,
      el("div", { className: "cap" }, el("h4", {}, link), el("p", { className: "meta", textContent: `${year(t)}, ${t.maker}` }),
        el("div", { className: "more" },
        el("p", { textContent: t.hook }),
        el("p", { textContent: [`${size(t)}${t.voice ? `, with ${t.voice}` : ""}.`, whereLine(t)].filter(Boolean).join(" ") }),
        el("div", { className: "do" }, go, toggle)))));
    // On a touch screen the first tap opens the tile and the second one follows the link.
    let tapped = false;
    li.addEventListener("pointerdown", e => { tapped = e.pointerType !== "mouse" && !li.classList.contains("on"); });
    li.addEventListener("click", e => {
      if (!tapped) return;
      e.preventDefault(); e.stopImmediatePropagation(); tapped = false;
      tiles.forEach(x => x.classList.toggle("on", x === li));
    }, true);
    li.refresh = () => { li.classList.toggle("seen", seen.has(t.id)); toggle.textContent = seen.has(t.id) ? "Not seen" : "I've seen it"; };
    li.refresh();
    tiles.set(t.id, li);
    return li;
  }

  function drawList() {
    const way = ways[by], all = groups();
    $("#layers").replaceChildren(...all.map((g, i) => {
      const [ground, ink = "#F7F5EE"] = by === "Mood" ? moodGround[g.name] : depth(i, all.length);
      const note = way.note ? way.note[length(g.items[0])] + ". " : "";
      const n = el("section", { className: "layer" + (by === "Mood" ? "" : " soil") },
        el("ul", { className: "tiles" + (g.items.length > 1 && g.items.length < 5 ? " few" : "") },
          el("li", { className: "sign" }, el("h3", { textContent: g.name, className: g.name.length > 7 ? "wordy" : g.name.length > 5 ? "mid" : "" }), el("p", { textContent: note + plural(g.items.length, "title", "titles") })),
          ...g.items.map(tile)));
      n.style.setProperty("--ground", ground);
      n.style.setProperty("--ink", ink);
      return n;
    }));
    if (!all.length) $("#layers").append(el("p", { className: "none", textContent: wanted ? `Nothing here matches "${wanted}".` : "You've seen everything here. Untick \"Hide seen\" to bring them back." }));
    $("#all-title").textContent = `All ${ready.length} documentaries`;
  }
  // Tiles slide to their new places where the browser can do it. Elsewhere the list just changes.
  function rearrange() {
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!document.startViewTransition || calm) return drawList();
    const near = () => [...tiles.values()].filter(x => { const r = x.isConnected && x.getBoundingClientRect(); return r && r.bottom > 0 && r.top < innerHeight; });
    const name = list => list.forEach(x => { x.style.viewTransitionName = "t" + [...tiles.values()].indexOf(x); });
    const before = near();
    name(before);
    const move = document.startViewTransition(() => { drawList(); name(near()); });
    move.finished.finally(() => tiles.forEach(x => { x.style.viewTransitionName = ""; }));
  }
  function mark(id, yes) {
    yes ? seen.add(id) : seen.delete(id);
    store.set("seen", [...seen]);
    tiles.get(id)?.refresh();
    if (hideSeen) drawList();
  }

  function choices(box, options, current, pick) {
    const buttons = options.map(([label, value]) => {
      const b = el("button", { type: "button", textContent: label });
      b.setAttribute("aria-pressed", value === current);
      b.onclick = () => { buttons.forEach(x => x.setAttribute("aria-pressed", x === b)); pick(value); toTop(); rearrange(); };
      return b;
    });
    $(box).append(...buttons);
  }
  // Keep the start of the list in view when it changes from far down the page.
  function toTop() {
    const top = $("#layers").getBoundingClientRect().top;
    if (top < 0) scrollTo({ top: scrollY + top - $(".tools").offsetHeight - 8, behavior: "instant" });
  }
  choices("#arrange", Object.keys(ways).map(w => [w, w]), by, v => { by = v; store.set("arrange", v); });
  choices("#only", [["Everything", ""], ...Object.entries(names).map(([k, v]) => [v, k])], only, v => { only = v; });
  $("#find").addEventListener("input", e => { wanted = e.target.value.trim(); toTop(); drawList(); });
  $("#hide").checked = hideSeen;
  $("#hide").onchange = e => { hideSeen = e.target.checked; store.set("hide", hideSeen); rearrange(); };
  drawList();

  // ---- the email
  const invite = $("#invite");
  const REST_DAYS = 60;                         // after a "no thanks", leave people alone for this long
  if (new URLSearchParams(location.search).get("from") === "email") {
    store.set("joined", true);                  // they came from the email, so they already get it
    history.replaceState(null, "", location.pathname + location.hash);
  }
  function showInvite(asked) {
    if (!invite.hidden) return;
    $(".scene", invite).innerHTML = COVERS({ mood: "space", title: "", cover: "dome" });
    invite.hidden = false;
    if (asked) $("input", invite).focus();      // only when they asked for it: never grab the cursor otherwise
  }
  function hideInvite() {
    if (invite.hidden) return;
    invite.hidden = true;
    if (!store.get("joined", false)) store.set("asked", Date.now());
  }
  if (data.buttondown) {
    document.querySelectorAll("#alerts form, #invite form").forEach(form => {
      form.action = `https://buttondown.com/api/emails/embed-subscribe/${encodeURIComponent(data.buttondown)}`;
      form.addEventListener("submit", e => {
        if (data.demo) e.preventDefault();
        store.set("joined", true);
        $("#email-me").hidden = true;
        setTimeout(() => form.replaceWith(el("p", { className: "done", textContent: "Almost there. Check your inbox and confirm, and you're in." })), 50);
      });
    });
    const joined = store.get("joined", false);
    $("#alerts").hidden = joined;
    $("#email-me").hidden = joined;
    $("#email-me").onclick = () => showInvite(true);
    $(".close", invite).onclick = hideInvite;
    addEventListener("keydown", e => { if (e.key === "Escape") hideInvite(); });
    // Ask once, and only someone who is clearly enjoying it: three picks in, or a good while on the page.
    const rested = Date.now() - store.get("asked", 0) > REST_DAYS * 864e5;
    if (!joined && rested) {
      const began = Date.now();
      const watch = setInterval(() => {
        const busy = document.hidden || document.activeElement?.matches("input");
        const seconds = (Date.now() - began) / 1000;
        if (store.get("joined", false) || !invite.hidden) return clearInterval(watch);
        if (!busy && ((looked >= 3 && seconds > 20) || (seconds > 75 && scrollY > innerHeight * .6))) { clearInterval(watch); showInvite(); }
      }, 1500);
    }
  }

  // ---- credits
  $("#credit").hidden = !data.live;
  $("#checked").textContent = `Last checked for new titles on ${asDate(data.checked).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" })}.`;

  // ---- links like /#space open that mood
  const start = decodeURIComponent(location.hash.slice(1));
  const shared = data.titles.find(t => t.id === start);
  if (names[start]) show(start, choose(start), false);
  else if (shared) show(shared.mood, shared, false);
})();
