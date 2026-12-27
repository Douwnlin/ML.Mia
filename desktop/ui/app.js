"use strict";
const $ = id => document.getElementById(id);
const token = document.querySelector("meta[name=mia]").content;
let currency = "USD";
const usd = (v, d = 2, cur = currency) => new Intl.NumberFormat("en-US", {style: "currency", currency: cur === "USDC" ? "USD" : cur, minimumFractionDigits: d, maximumFractionDigits: d}).format(v);
const signed = v => (v > 0 ? "+" : v < 0 ? "−" : "") + usd(Math.abs(v));
const pct = (v, d = 1) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v * 100).toFixed(d) + "%";
const price = (v, cur) => usd(v, v >= 1000 ? 0 : v >= 10 ? 2 : 4, cur);
const tone = v => v > 0 ? "up" : v < 0 ? "down" : "";
let state = null, lost = 0;

// All text from the engine goes in as text, never as markup.
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k === "class" ? n.className = v : k in n ? n[k] = v : n.setAttribute(k, v);
  n.append(...kids.filter(k => k != null));
  return n;
}
function svg(tag, props = {}, text) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(props)) n.setAttribute(k, v);
  if (text != null) n.textContent = text;
  return n;
}
async function api(path, method = "GET", body) {
  const r = await fetch("/api/" + path, {method, headers: {"X-MIA": token, "Content-Type": "application/json"}, body: body && JSON.stringify(body)});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "That did not work. Check the values and try again.");
  return data;
}
const act = fn => async e => {
  e?.preventDefault?.();
  try { await fn(e); await refresh(); } catch (x) { notice(x.message); }
};
let pinned = 0;
function notice(text) { pinned = Date.now(); $("notice").textContent = text; $("notice").hidden = !text; }
function ask(text, yes, type) {
  $("asktext").textContent = text; $("askyes").textContent = yes;
  $("typeline").hidden = !type; $("typed").value = ""; $("askyes").disabled = !!type;
  if (type) { $("typeline").firstChild.textContent = `Type ${type} to confirm`; $("typed").oninput = () => $("askyes").disabled = $("typed").value.trim().toUpperCase() !== type; }
  const d = $("ask"); d.returnValue = "no"; d.showModal();
  return new Promise(r => d.addEventListener("close", () => r(d.returnValue === "yes"), {once: true}));
}
function ago(sec) {
  return sec < 90 ? "just now" : sec < 5400 ? Math.round(sec / 60) + " minutes ago" : sec < 129600 ? Math.round(sec / 3600) + " hours ago" : Math.round(sec / 86400) + " days ago";
}

function showStatus(s) {
  const age = s.now - s.checked, n = s.markets.length;
  $("status").textContent = !s.engine_ok ? "The trading engine stopped. Quit and reopen MIA."
    : s.mode === "live" && !s.live.ready ? "LIVE is not set up"
    : !s.running ? (s.mode === "live" ? "LIVE is stopped" : "MIA is stopped. Open positions are kept but not watched.")
    : age > 600 ? "MIA is running, but its last check was " + ago(age)
    : s.mode === "live" ? (s.live.selling ? "Selling everything" : `Trading ${n} ${n === 1 ? "coin" : "coins"} with real money`)
    : `Watching ${n} markets. Paper money only.`;
  const p = $("power");
  p.hidden = s.mode === "live" && !s.live.ready; p.textContent = s.running ? "Stop MIA" : s.mode === "live" ? "Start LIVE trading" : "Start MIA"; p.classList.toggle("main", !s.running);
  if (Date.now() - pinned > 8000) {
    const w = s.warning.includes("ALPACA_API_KEY") ? "Stocks, gold and silver are waiting for price keys. Add them in Settings. Crypto is not affected." : s.warning;
    $("notice").textContent = w; $("notice").hidden = !w;
  }
}

function showMode(s) {
  const live = s.mode === "live", ready = !live || s.live.ready;
  currency = s.currency; document.body.dataset.mode = s.mode; document.title = live ? "MIA LIVE" : "MIA";
  document.querySelectorAll("#modes button").forEach(b => b.setAttribute("aria-pressed", b.dataset.mode === s.mode));
  document.querySelector("nav").hidden = !ready; $("setup").hidden = ready;
  if (!ready) {
    const saved = s.live.saved_key;
    $("lsaved").hidden = !saved; $("lkeys").hidden = saved; $("lk").disabled = $("ls").disabled = saved;
  }
  if (!ready) for (const v of ["today", "trades", "settings"]) $(v).hidden = true;
  else if (["today", "trades", "settings"].every(v => $(v).hidden)) $("today").hidden = false;
  const bar = $("realmoney"); bar.hidden = !live || !ready;
  if (live && ready) bar.textContent = s.live.loss_stop ? "Real money. The loss limit was reached: MIA buys nothing new until you start it again."
    : !s.running && s.live.holding ? "Real money. MIA is stopped and does not watch the coins it holds. Start it, or sell everything in Settings."
    : `Real money. MIA may use up to ${usd(s.live.limit, 0)} of your Coinbase account.`;
  $("feedbox").hidden = $("paperbox").hidden = $("fundkey").hidden = live; $("livebox").hidden = !live;
  if (live) {
    $("livestate").textContent = `Limit ${usd(s.live.limit, 0)}. MIA stops buying after losing ${Math.round(s.live.max_loss * 100)}% of it. Holding ${s.live.holding} ${s.live.holding === 1 ? "position" : "positions"}, ${s.live.waiting} ${s.live.waiting === 1 ? "order" : "orders"} waiting. Waiting orders stay on Coinbase for up to 6 hours, even when MIA is closed.`;
    $("sellall").disabled = s.live.selling || !(s.live.holding || s.live.waiting); $("forgetlive").disabled = !!(s.live.holding || s.live.waiting);
  }
}

function showBalance(s) {
  const gain = s.nav - s.base;
  $("nav").textContent = usd(s.nav);
  if (s.mode === "live" && !s.base) return;
  $("navline").replaceChildren(el("b", {class: tone(Math.round(gain * 100))}, signed(gain)), ` (${pct(s.base ? gain / s.base : 0)}) ${s.mode === "live" ? "on the" : "since you started with"} ${usd(s.base, 0)}${s.mode === "live" ? " MIA may use" : ""}`);
  $("navmore").textContent = `${usd(s.invested, 0)} invested. ` + (s.drawdown > 0.0005 ? `${pct(s.drawdown).slice(1)} below its best level.` : "At its best level.");
}

function showCurve(s) {
  const box = $("equity"), h = s.history;
  box.replaceChildren();
  $("equitynote").textContent = h.length < 3 ? "The balance curve appears here once MIA has run for about an hour." : "";
  if (h.length < 3) return;
  const W = box.clientWidth, H = 150, right = 74, vals = h.flatMap(p => [p.nav, p.base]);
  let lo = Math.min(...vals), hi = Math.max(...vals); const pad = Math.max((hi - lo) * .12, hi * .002); lo -= pad; hi += pad;
  const t0 = h[0].time, t1 = h.at(-1).time, X = t => (t - t0) / (t1 - t0) * (W - right), Y = v => 6 + (hi - v) / (hi - lo) * (H - 30);
  const path = k => h.map((p, i) => (i ? "L" : "M") + X(p.time).toFixed(1) + " " + Y(p[k]).toFixed(1)).join("");
  const last = h.at(-1), day = t => new Date(t * 1000).toLocaleDateString("en-GB", {day: "numeric", month: "short"});
  let yNow = Y(last.nav) + 4, yBase = Y(last.base) + 4;
  if (Math.abs(yNow - yBase) < 15) yBase = yNow + (last.nav >= last.base ? 15 : -15);
  box.append(svg("path", {d: path("base"), fill: "none", stroke: "var(--soft)", "stroke-width": 1, "stroke-dasharray": "3 4"}),
    svg("path", {d: path("nav"), fill: "none", stroke: "var(--ink)", "stroke-width": 2, "stroke-linejoin": "round"}),
    svg("circle", {cx: X(last.time), cy: Y(last.nav), r: 4, fill: "var(--ink)"}),
    svg("text", {x: W - right + 10, y: yNow, class: "strong"}, usd(last.nav, 0)), svg("text", {x: W - right + 10, y: yBase}, "paid in"),
    svg("text", {x: 0, y: H - 2}, day(t0)), svg("text", {x: W - right, y: H - 2, "text-anchor": "end"}, day(t1)));
  hover(box, H, W - right, x => {
    const t = t0 + x / (W - right) * (t1 - t0), p = h.reduce((a, b) => Math.abs(b.time - t) < Math.abs(a.time - t) ? b : a);
    return {x: X(p.time), y: Y(p.nav), text: new Date(p.time * 1000).toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}) + "\n" + usd(p.nav)};
  });
}

function hover(box, H, W, at) {
  const line = svg("line", {y1: 0, y2: H - 20, stroke: "var(--soft)", "stroke-width": 1, visibility: "hidden"}), dot = svg("circle", {r: 5, fill: "var(--ink)", stroke: "var(--sheet)", "stroke-width": 2, visibility: "hidden"});
  box.append(line, dot);
  box.onpointermove = e => {
    const r = box.getBoundingClientRect(), p = at(Math.max(0, Math.min(W, e.clientX - r.left)));
    line.setAttribute("x1", p.x); line.setAttribute("x2", p.x); dot.setAttribute("cx", p.x); dot.setAttribute("cy", p.y);
    line.setAttribute("visibility", "visible"); dot.setAttribute("visibility", "visible");
    const tip = $("tip"); (box.closest("dialog") || document.body).append(tip);
    tip.textContent = p.text; tip.hidden = false;
    tip.style.left = Math.min(r.left + p.x + 14, innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = r.top + Math.max(0, p.y - 50) + "px";
  };
  box.onpointerleave = () => { $("tip").hidden = true; line.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); };
}

// One shared scale: every market's distance from its highest trend average. Zero is the buy line.
const LOW = -.3, HIGH = .15, at = g => (Math.max(LOW, Math.min(HIGH, g)) - LOW) / (HIGH - LOW) * 100;
function showBoard(s) {
  const board = $("board");
  if (!board.firstChild) {
    const marks = el("div", {}, ...[[-.3, "−30%"], [-.15, "−15%"], [0, "Buy line"], [.15, "+15%"]].map(([g, t]) => el("span", {style: `left:${at(g)}%`}, t)));
    board.append(el("div", {class: "scale"}, el("span"), marks, el("span")));
    board.style.setProperty("--buy", at(0) + "%");
  }
  const list = [...s.markets].sort((a, b) => (b.gap ?? -9) - (a.gap ?? -9)), rows = new Map([...board.querySelectorAll(".market")].map(r => [r.dataset.id, r]));
  const order = [];
  for (const m of list) {
    let r = rows.get(m.symbol);
    if (!r) {
      r = el("button", {class: "market", type: "button"}, el("b", {}, m.name, el("small")), el("span", {class: "track"}, el("i", {class: m.kind}), el("u", {class: m.kind})), el("em"));
      r.dataset.id = m.symbol; r.onclick = () => openMarket(m.symbol);
    }
    rows.delete(m.symbol);
    r.querySelector("small").textContent = m.price ? price(m.price, "USD") : "";
    const [bar, dot] = r.querySelectorAll("i,u"), em = r.querySelector("em"), known = m.gap != null, g = m.gap ?? 0;
    bar.hidden = dot.hidden = !known;
    dot.style.left = at(g) + "%"; bar.style.left = Math.min(at(g), at(0)) + "%"; bar.style.width = Math.abs(at(g) - at(0)) + "%";
    dot.classList.toggle("held", m.held);
    em.textContent = m.order ? `${m.order === "BUY" ? "Buy" : "Sell"} order waiting` : m.held ? "Held by MIA" : !known ? (m.kind === "fund" && !s.settings.keys ? "Needs price keys" : "No price yet") : g > 0 ? (!m.confirmed ? "Above, waits for the daily close" : m.open ? "Trend is on" : "Buys when market opens") : `Needs ${pct(1 / (1 + g) - 1)}`;
    em.classList.toggle("near", m.held || !!m.order || g > -.03 && known);
    order.push(r);
  }
  rows.forEach(r => r.remove());
  // Moving a row while the pointer is on the board would make it jump away from the click.
  const now = [...board.querySelectorAll(".market")];
  if (order.some((r, i) => r !== now[i]) && (now.length !== order.length || !board.matches(":hover"))) board.append(...order);
}

let positionsText = "";
function showPositions(s) {
  const text = JSON.stringify([s.currency, s.positions.map(p => [p.position_id, p.strategy, p.take_profit, p.current_value_usd.toFixed(2), p.unrealized_pnl.toFixed(2)])]);
  if (text === positionsText) return;
  positionsText = text;
  $("positions").replaceChildren(...(s.positions.length ? s.positions.map(p => {
    const name = s.settings.all_markets.find(m => m.symbol === p.symbol)?.name ?? p.symbol, ret = p.unrealized_pnl / p.invested_amount;
    return el("div", {class: "pos"}, el("b", {}, name + (p.strategy === "SWING_DIP" ? ", dip trade" : "")), el("b", {class: tone(p.unrealized_pnl)}, `${signed(p.unrealized_pnl)} (${pct(ret)})`),
      el("span", {class: "quiet"}, `${usd(p.current_value_usd, 0)} bought at ${price(p.entry)}, now ${price(p.mark_price)}` + (p.take_profit ? `. Sells half at ${price(p.take_profit)}.` : ".")));
  }) : [el("p", {class: "empty"}, "Nothing held. MIA stays in cash until a market crosses its buy line.")]));
}
function showEvents(s) {
  const word = {BUY: "Bought", EXIT: "Sold", BLOCK: "Skipped"}, name = x => s.settings.all_markets.find(m => m.symbol === x)?.name ?? x;
  $("events").replaceChildren(...(s.events.length ? s.events.map(e => el("li", {}, el("time", {}, new Date(e.time).toLocaleString("en-GB", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"})),
    el("b", {}, `${word[e.action]} ${name(e.symbol)}`), e.pnl != null ? el("b", {class: tone(e.pnl)}, " " + signed(e.pnl)) : null, el("div", {class: "quiet"}, e.reason || ""))) : [el("li", {class: "empty"}, "No trades yet. Every buy, sale and skipped trade will be listed here with its reason.")]));
}

async function showTrades() {
  const rows = await api("trades"), why = {trend_end: "Trend ended", risk_trim: "Risk rose, trimmed", profit_target: "Profit target, half sold", dip_exit: "Dip trade finished"}, s = state.stats, c = state.confidence_check;
  const date = x => x ? new Date(x).toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric"}) : "";
  $("tradeline").textContent = s?.positions ? `${s.positions} finished ${s.positions === 1 ? "position" : "positions"}, ${Math.round(s.win_rate * 100)}% won. ` + (s.avg_win_usd != null ? `The average win made ${usd(s.avg_win_usd)}. ` : "") + (s.avg_loss_usd != null ? `The average loss cost ${usd(-s.avg_loss_usd)}. ` : "") + `Together: ${signed(s.net_usd)} after fees.` : "No position has been fully closed yet. Partial sales show below as they happen.";
  $("rows").replaceChildren(...(rows.length ? rows.map(t => {
    let f = {}; try { f = JSON.parse(t.features || "{}"); } catch {}
    return el("tr", {}, el("td", {}, date(t.sold)), el("td", {}, date(t.opened)), el("td", {}, t.name), el("td", {}, why[f.exit_reason] || "Sold"), el("td", {class: "n"}, price(t.entry)), el("td", {class: "n"}, price(t.exit)), el("td", {class: "n"}, usd(t.fees)), el("td", {class: "n " + tone(t.pnl)}, signed(t.pnl)));
  }) : [el("tr", {}, el("td", {colSpan: 8, class: "empty"}, "Trades appear here after MIA's first sale."))]));
  $("confidence").textContent = !c || c.status === "collecting" ? `Too early to say: ${c?.trades ?? 0} of ${c?.needed ?? 40} finished trend trades recorded. MIA stores its confidence with every trade and compares confident trades with the rest. It does not use the result to choose trades.`
    : c.status === "proven" ? `Yes, so far. Over ${c.trades} trades, the more confident half returned ${pct(c.advantage)} more per trade, and luck explains that in only ${Math.round(c.luck * 100)}% of random shuffles.`
    : `No. Over ${c.trades} trades, confident trades did no better than random ones.`;
}

let drawn = "";
function showSettings(s) {
  const f = s.settings;
  const list = f.all_markets.map(m => m.symbol).join();
  if (drawn !== list) {
    drawn = list;
    $("picks").replaceChildren(...f.all_markets.map(m => el("label", {class: "line"}, el("input", {type: "checkbox", value: m.symbol, onchange: act(async e => {
      const on = [...$("picks").querySelectorAll("input:checked")].map(i => i.value);
      if (!on.length) { e.target.checked = true; throw new Error("Keep at least one market selected."); }
      try { await api("settings", "POST", {markets: on}); } catch (x) { e.target.checked = !e.target.checked; throw x; }
    })}), el("span", {}, m.name))));
    document.querySelectorAll("[name=profile]").forEach(r => r.onchange = act(() => api("settings", "POST", {profile: r.value})));
  }
  $("picks").querySelectorAll("input").forEach(i => i.checked = f.markets.includes(i.value));
  document.querySelectorAll("[name=profile]").forEach(r => r.checked = r.value === f.profile);
  $("keystate").textContent = f.keys ? "Price keys are saved. Stocks, gold and silver are on." : "S&P 500, Nasdaq, smaller US companies, gold and silver need a free Alpaca account. Create paper trading keys at alpaca.markets and enter them here. They are encrypted on this computer.";
  $("keyform").hidden = f.keys; $("forget").hidden = !f.keys;
  $("bootline").hidden = !f.can_start_with_windows; $("boot").checked = f.start_with_windows;
  $("version").textContent = "Version " + s.version;
  const b = s.background;
  $("keepline").hidden = !b?.works; if (b) $("keep").checked = b.on;
  $("keepnote").textContent = "MIA trades only while it is running and the computer is awake. Positions are saved. "
    + (b?.reopen ? "To finish the update, quit MIA here and open it again. Then it can stay beside the clock." : b?.works && b.on ? "To end MIA, use Quit MIA here or the icon beside the clock." : b ? "Closing the window ends MIA." : "");
  const c = s.coinbase; $("coinbox").hidden = !c;
  if (c) {
    $("coinstate").textContent = c.used ? "LIVE uses your saved key. You can remove it in the LIVE settings." : c.saved ? "Your key is saved. Nothing is traded with it until you set up and start LIVE." : "SIM needs no key: coin prices from Coinbase are free. Add your key here to get LIVE ready. Saving it does not start trading.";
    $("coinform").hidden = $("coinsave").hidden = c.saved; $("cointest").hidden = !c.saved; $("coinforget").hidden = !c.saved || c.used;
  }
  const u = s.update; $("updatebox").hidden = !u?.available;
  if (u) {
    $("updatestate").textContent = u.message || (u.auto ? "MIA looks for updates every 15 minutes." : "Automatic updates are off.");
    $("updateauto").checked = u.auto;
  }
}

async function openMarket(symbol) {
  const m = state.markets.find(x => x.symbol === symbol), box = $("chart");
  $("mname").textContent = m.name; $("mreason").textContent = m.reason; $("mnote").textContent = "Loading prices"; box.replaceChildren();
  $("market").showModal();
  let d; try { d = await api("market/" + symbol); } catch (x) { $("mnote").textContent = x.message; return; }
  const days = d.days, W = box.clientWidth, H = 330, right = 84, keys = ["close", "avg20", "avg50", "avg100"], vals = days.flatMap(x => keys.map(k => x[k])).filter(v => v != null);
  if (!days.length) { $("mnote").textContent = "No prices yet."; return; }
  let lo = Math.min(...vals), hi = Math.max(...vals); const pad = (hi - lo) * .05; lo -= pad; hi += pad;
  const X = i => i / Math.max(1, days.length - 1) * (W - right), Y = v => 8 + (hi - v) / (hi - lo) * (H - 38);
  for (const f of [.1, .5, .9]) { const v = lo + (hi - lo) * f; box.append(svg("line", {x1: 0, x2: W - right, y1: Y(v), y2: Y(v), stroke: "var(--line)"}), svg("text", {x: 0, y: Y(v) - 5}, price(v, "USD"))); }
  const color = m.kind === "fund" ? "var(--fund)" : "var(--crypto)", ends = [];
  for (const [k, w, o, name] of [["avg100", 1.5, .4, "100 days"], ["avg50", 1.5, .65, "50 days"], ["avg20", 1.5, 1, "20 days"], ["close", 2, 1, "Price"]]) {
    let p = "", on = false;
    days.forEach((x, i) => { if (x[k] == null) { on = false; return; } p += (on ? "L" : "M") + X(i).toFixed(1) + " " + Y(x[k]).toFixed(1); on = true; });
    box.append(svg("path", {d: p, fill: "none", stroke: k === "close" ? "var(--ink)" : color, "stroke-width": w, "stroke-opacity": o, "stroke-linejoin": "round"}));
    if (days.at(-1)[k] != null) ends.push({y: Y(days.at(-1)[k]) + 4, name, strong: k === "close"});
  }
  ends.sort((a, b) => a.y - b.y); for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 15);
  const over = ends.at(-1).y - (H - 24); if (over > 0) ends.forEach(e => e.y -= over);
  ends.forEach(e => box.append(svg("text", {x: W - right + 8, y: e.y, class: e.strong ? "strong" : ""}, e.name)));
  const idx = new Map(days.map((x, i) => [x.date, i])); let shown = 0;
  for (const t of d.trades) {
    const i = idx.get(t.date) ?? (t.date > days.at(-1).date ? days.length - 1 : null); if (i == null) continue; shown++;
    const y = Math.max(12, Math.min(H - 36, Y(state.mode === "live" ? days[i].close : t.price))), x = X(i), buy = t.side === "BUY";
    box.append(svg("path", {d: buy ? `M${x} ${y}l7 12h-14z` : `M${x} ${y}l7 -12h-14z`, fill: buy ? "var(--up)" : "var(--down)", stroke: "var(--sheet)", "stroke-width": 1.5}));
  }
  const day = x => new Date(x + "T12:00").toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric"});
  box.append(svg("text", {x: 0, y: H - 4}, day(days[0].date)), svg("text", {x: W - right, y: H - 4, "text-anchor": "end"}, day(days.at(-1).date)));
  box.setAttribute("aria-label", `${m.name}: closing price ${price(days.at(-1).close, "USD")} on ${day(days.at(-1).date)}`);
  hover(box, H, W - right, x => { const i = Math.round(x / (W - right) * (days.length - 1)), p = days[i]; return {x: X(i), y: Y(p.close), text: `${day(p.date)}\nPrice ${price(p.close, "USD")}` + [20, 50, 100].map(n => p["avg" + n] == null ? "" : `\n${n} days ${price(p["avg" + n], "USD")}`).join("")}; });
  $("mnote").textContent = (shown ? "Triangles mark MIA's buys (pointing up) and sales (pointing down). " : "MIA has not traded this market in the last months. ") + (m.vol ? `Expected swing over a year: about ${Math.round(m.vol * 100)}%.` : "");
}

// ---- live prices: straight from Coinbase's public feed to this window
const ticks = new Map();
let feed = null, feedKey = "", feedWait = 500, feedSeen = 0;
const quoted = (sym, cur) => sym.split("-")[0] + "-" + cur;
function tick(sym, cur) {
  const t = ticks.get(quoted(sym, cur)) ?? (cur === "USDC" ? ticks.get(quoted(sym, "USD")) : null);
  return t && Date.now() - feedSeen < 15000 ? t : null;
}
function listen() {
  const coins = state.markets.filter(m => m.kind === "crypto").map(m => m.symbol);
  const want = [...new Set(coins.flatMap(c => [quoted(c, "USD"), quoted(c, state.currency)]))].sort(), key = want.join();
  if (key === feedKey && feed) return;
  feedKey = key; feed?.close(); feed = null;
  if (!want.length) return;
  const ws = feed = new WebSocket("wss://advanced-trade-ws.coinbase.com");
  ws.onopen = () => {
    ws.send(JSON.stringify({type: "subscribe", channel: "heartbeats"}));
    // One message each, so that a pair Coinbase does not know cannot block the others.
    for (const id of want) ws.send(JSON.stringify({type: "subscribe", channel: "ticker", product_ids: [id]}));
  };
  ws.onmessage = e => {
    let m; try { m = JSON.parse(e.data); } catch { return; }
    feedSeen = Date.now(); feedWait = 500;
    if (m.channel !== "ticker") return;
    for (const ev of m.events ?? []) for (const t of ev.tickers ?? []) if (+t.price > 0) ticks.set(t.product_id, +t.price);
    paint();
  };
  ws.onclose = () => { if (feed !== ws) return; feed = null; setTimeout(() => !feed && state && listen(), feedWait); feedWait = Math.min(feedWait * 2, 15000); };
}
setInterval(() => { if (feed && feed.readyState === 1 && Date.now() - feedSeen > 15000 && feedSeen) { feedSeen = 0; feed.close(); } }, 5000);

// The engine's last numbers, moved to the price of this moment. Trading decisions stay with the engine.
function withLivePrices(s) {
  let change = 0;
  const positions = s.positions.map(p => {
    const now = tick(p.symbol, s.currency);
    if (!now || !p.mark_price) return p;
    const value = p.current_value_usd * now / p.mark_price, diff = value - p.current_value_usd;
    change += diff;
    return {...p, mark_price: now, current_value_usd: value, unrealized_pnl: p.unrealized_pnl + diff};
  });
  const markets = s.markets.map(m => {
    const now = m.kind === "crypto" ? tick(m.symbol, "USD") : null, last = m.line && m.gap != null ? m.line * (1 + m.gap) : null;
    return {...m, confirmed: m.gap > 0, price: now ?? last, gap: now && m.line ? now / m.line - 1 : m.gap};
  });
  return {...s, positions, markets, nav: s.nav + change, invested: s.invested + change};
}
let painting = false;
function paint() {
  if (painting || !state) return;
  painting = true;
  requestAnimationFrame(() => { painting = false; const s = withLivePrices(state); showBalance(s); showBoard(s); showPositions(s); $("feed").textContent = ticks.size && Date.now() - feedSeen < 15000 ? "Coin prices are live from Coinbase." : "Waiting for live coin prices. MIA keeps checking them by itself."; });
}

// ---- news from the engine: pushed the moment it saves something
function busy() { return !!document.querySelector("dialog[open]") || ["lk", "ls", "k1", "k2", "ck", "cs"].some(id => $(id).value); }
function take(s) {
  lost = 0;
  if (state && s.version !== state.version && !busy()) return location.reload();  // an update brought new screens
  state = s;
  showMode(s); showStatus(s); showCurve(s); showEvents(s); showSettings(s); listen(); paint();
}
const refresh = async () => { take(await api("overview")); if (!$("trades").hidden) await showTrades(); };
async function follow() {
  let trades = "";
  for (;;) {
    try {
      const r = await fetch("/api/stream", {headers: {"X-MIA": token}});
      if (!r.ok) throw new Error();
      const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
      let rest = "";
      for (;;) {
        const {done, value} = await reader.read();
        if (done) break;
        const lines = (rest + value).split("\n"); rest = lines.pop();
        const last = lines.filter(Boolean).at(-1);
        if (!last) continue;
        take(JSON.parse(last));
        const seen = JSON.stringify([state.stats, state.events[0]?.time]);
        if (seen !== trades && !$("trades").hidden) showTrades().catch(() => {});
        trades = seen;
      }
    } catch {}
    lost ||= Date.now();
    const wait = Date.now() - lost;
    if (wait > 1500) $("status").textContent = wait < 60000 ? (state?.update?.installing ? "Installing the update" : "Reconnecting to MIA") : "MIA is closed. Open it again from the Start menu.";
    if (wait > 60000) $("power").hidden = true;
    await new Promise(r => setTimeout(r, wait < 60000 ? 250 : 3000));
  }
}
document.querySelectorAll("nav button").forEach(b => b.onclick = () => {
  document.querySelectorAll("nav button").forEach(x => x === b ? x.setAttribute("aria-current", "page") : x.removeAttribute("aria-current"));
  for (const v of ["today", "trades", "settings"]) $(v).hidden = v !== b.dataset.view;
  if (b.dataset.view === "trades") showTrades().catch(x => notice(x.message));
  if (state) { showCurve(state); paint(); }
});
$("power").onclick = act(async () => {
  if (!state) return;
  if (state.mode !== "live") return api(state.running ? "stop" : "start", "POST");
  if (state.running) {
    if (await ask("Stop LIVE trading? Waiting orders are cancelled. Coins MIA holds stay on Coinbase and are no longer watched.", "Stop MIA")) await api("stop", "POST");
  } else if (await ask(`MIA will buy and sell on Coinbase by itself, using up to ${usd(state.live.limit, 0)} of your real money. You can lose it.`, "Start LIVE trading", "LIVE")) { await api("start", "POST", {confirm: "LIVE"}); notice(""); }
});
document.querySelectorAll("#modes button").forEach(b => b.onclick = async () => {
  if (!state || b.dataset.mode === state.mode) return;
  $("status").textContent = `Opening ${b.textContent}`;
  try { location.href = (await api("switch", "POST")).url; } catch (x) { notice(x.message); }
});
const liveKey = () => ({quote: $("lq").value, ...(state.live.saved_key ? {} : {key: $("lk").value.trim(), secret: $("ls").value.trim()})});
for (const id of ["lk", "ls", "lq"]) $(id).addEventListener("input", () => { $("lmoney").hidden = true; $("lresult").textContent = ""; });
$("lcheck").onclick = async () => {
  $("lcheck").disabled = true; $("lresult").textContent = "Asking Coinbase";
  try {
    const r = await api("live/check", "POST", liveKey());
    $("lresult").textContent = `Key works. ${usd(r.cash, 2, $("lq").value)} available. Coins: ${r.coins.join(", ")}.` + (r.warning ? " " + r.warning : "");
    $("lb").max = Math.floor(r.cash); $("lb").value = Math.min(100, Math.floor(r.cash)); $("lmoney").hidden = false;
  } catch (x) { $("lresult").textContent = x.message; }
  $("lcheck").disabled = false;
};
$("liveform").onsubmit = act(async () => { await api("live/setup", "POST", {...liveKey(), budget: +$("lb").value, max_loss: +$("ll").value}); $("liveform").reset(); $("lmoney").hidden = true; $("lresult").textContent = ""; notice("LIVE account saved. Nothing is traded until you press Start LIVE trading."); });
$("limitform").onsubmit = act(async () => { const v = +$("newlimit").value; if (await ask(`Let MIA use up to ${usd(v, 0)} of your real money?`, "Change limit")) { await api("live/limit", "POST", {budget: v}); $("newlimit").value = ""; } });
$("sellall").onclick = act(async () => { if (await ask("Sell every coin MIA holds right now, at up to 1% below the current price, and stop? Your other coins are not touched.", "Sell everything")) await api("live/sell-all", "POST"); });
$("forgetlive").onclick = act(async () => { if (await ask("Remove the Coinbase key from this computer? You should also delete it at Coinbase.", "Remove key")) await api("live/forget", "POST"); });
$("keep").onchange = act(e => api("settings", "POST", {background: e.target.checked}));
const coinKey = () => api("coinbase", "POST", {quote: $("cq").value, ...($("coinform").hidden ? {} : {key: $("ck").value.trim(), secret: $("cs").value.trim()})});
async function askCoinbase() {
  const cur = $("cq").value, buttons = [$("coinsave"), $("cointest")];
  buttons.forEach(b => b.disabled = true); $("coinresult").textContent = "Asking Coinbase";
  try {
    const r = await coinKey();
    $("coinform").reset(); $("coinresult").textContent = `Connected. ${usd(r.cash, 2, cur)} available. Coins: ${r.coins.join(", ")}.` + (r.warning ? " " + r.warning : "");
    await refresh();
  } catch (x) { $("coinresult").textContent = x.message; }
  buttons.forEach(b => b.disabled = false);
}
$("coinform").onsubmit = e => { e.preventDefault(); askCoinbase(); };
$("cointest").onclick = askCoinbase;
$("coinforget").onclick = act(async () => { if (await ask("Remove the Coinbase key from this computer? You should also delete it at Coinbase.", "Remove key")) { await api("coinbase", "DELETE"); $("coinresult").textContent = ""; } });
$("keyform").onsubmit = act(async () => { await api("keys", "POST", {key: $("k1").value, secret: $("k2").value}); $("keyform").reset(); notice("Keys saved. Stocks, gold and silver join at the next check."); });
$("forget").onclick = act(async () => { if (await ask("Remove the price keys? Stocks, gold and silver will no longer be watched, including any MIA holds.", "Remove keys")) await api("keys", "DELETE"); });
$("resetform").onsubmit = act(async () => { const v = +$("amount").value; if (await ask(`Start over with ${usd(v, 0)}? All paper trades and history will be deleted.`, "Start over")) await api("reset", "POST", {balance: v}); });
$("boot").onchange = act(e => api("settings", "POST", {start_with_windows: e.target.checked}));
$("updateauto").onchange = act(e => api("update", "POST", {auto: e.target.checked}));
$("updatenow").onclick = act(async () => { $("updatestate").textContent = "Looking for a new version"; await api("update", "POST"); });
$("quit").onclick = act(async () => { if (await ask("Quit MIA? It stops trading until you open it again.", "Quit MIA")) { await api("quit", "POST"); window.close(); } });
addEventListener("resize", () => state && showCurve(state));
follow();
