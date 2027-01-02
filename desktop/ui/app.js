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

function say(text) { $("status").textContent = text; $("status").hidden = !text; }
function showStatus(s) {
  const age = s.now - s.checked;
  // The button says whether MIA runs. This line only appears when something needs attention.
  say(!s.engine_ok ? "The trading engine stopped. Quit and reopen MIA."
    : s.running && age > 600 ? "MIA is running, but its last check was " + ago(age)
    : s.mode === "live" && s.live.selling ? "Selling everything" : "");
  const p = $("power");
  p.hidden = s.mode === "live" && !s.live.ready; p.textContent = s.running ? "STOP" : "START"; p.className = s.running ? "stop" : "go";
  p.setAttribute("aria-label", s.running ? "Stop MIA" : s.mode === "live" ? "Start trading with real money" : "Start MIA");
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
  if (!ready) for (const v of VIEWS) $(v).hidden = true;
  else if (VIEWS.every(v => $(v).hidden)) $("today").hidden = false;
  const bar = $("realmoney"); bar.hidden = !live || !ready;
  if (live && ready) bar.textContent = s.live.loss_stop ? "Real money. The loss limit was reached: MIA buys nothing new until you start it again."
    : !s.running && s.live.holding ? "Real money. MIA is stopped and does not watch the coins it holds. Start it, or sell everything in Settings."
    : `Real money. MIA may use up to ${usd(s.live.limit, 0)} of your Coinbase account.`;
  $("feedbox").hidden = $("paperbox").hidden = $("fundkey").hidden = live; $("livebox").hidden = !live;
  if (live) {
    $("livestate").textContent = `Limit ${usd(s.live.limit, 0)}. MIA stops buying after losing ${Math.round(s.live.max_loss * 100)}% of it. Holding ${s.live.holding} ${s.live.holding === 1 ? "position" : "positions"}, ${s.live.waiting} ${s.live.waiting === 1 ? "order" : "orders"} waiting. Waiting orders stay on Coinbase for up to 6 hours, even when MIA is closed.`;
    if (s.live.highest_limit) $("livestate").textContent += ` You can raise the limit to at most ${usd(s.live.highest_limit, 0)} until MIA has passed the trial in the SIM account.`;
    $("sellall").disabled = s.live.selling || !(s.live.holding || s.live.waiting); $("forgetlive").disabled = !!(s.live.holding || s.live.waiting);
  }
}

function showBalance(s) {
  const gain = s.nav - s.base;
  $("nav").textContent = usd(s.nav);
  if (s.mode === "live" && !s.base) return;
  $("navline").replaceChildren(el("b", {class: tone(Math.round(gain * 100))}, signed(gain)), ` (${pct(s.base ? gain / s.base : 0)}) ${s.mode === "live" ? "on the" : "since you started with"} ${usd(s.base, 0)}${s.mode === "live" ? " MIA may use" : ""}`);
  document.querySelectorAll("#styles button").forEach(b => b.setAttribute("aria-pressed", b.dataset.style === s.settings.profile));
  $("stylenote").textContent = s.settings.profile === "trend" ? "Lets profits run. Fewer wins, larger ones." : "Takes half the profit early. Wins more often.";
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
    return el("div", {class: "pos"}, el("b", {}, name + (p.strategy === "SWING_DIP" ? ", dip trade" : p.strategy === "SWING_CORE" ? ", core" : "")), el("b", {class: tone(p.unrealized_pnl)}, `${signed(p.unrealized_pnl)} (${pct(ret)})`),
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
function showLearning(l) {
  const key = JSON.stringify([l.log, l.running]); if ($("learned").dataset.key === key) return; $("learned").dataset.key = key;
  const day = t => new Date(t * 1000).toLocaleDateString("en-GB", {day: "numeric", month: "long", year: "numeric"});
  const rows = [["crypto", "Crypto"], ["fund", "Stocks and metals"]].map(([k, name]) => {
    const e = l.log.filter(x => x.market === k).at(-1), good = l.log.filter(x => x.market === k && !x.error).at(-1); if (!e) return null;
    const p = [];
    if (good) {
      const better = good.naive ? 1 - good.ml / good.naive : null;
      p.push(better == null ? "Risk forecast: not enough history yet, not used." : `Risk forecast: ${Math.abs(better * 100).toFixed(0)}% ${better >= 0 ? "more" : "less"} accurate than the simple method, ${good.size_with_ml ? "used for trade sizes" : "not used"}.`);
      p.push(k === "fund" ? "Dip picker: not used, stock and metal dips never looked good enough to buy." : good.dip_skill == null ? "Dip picker: too few examples to judge." : `Dip picker: ranked winners above losers ${(good.dip_skill * 100).toFixed(0)}% of the time (50% is chance, 55% is a pass), ${good.use_dips ? "used" : "switched off"}.`);
      if (good.rejected) p.push(`The new model was rejected (${good.rejected}). MIA kept the previous one.`);
    }
    if (e.error) p.push("The last attempt did not work. MIA tries again tomorrow.");
    return el("p", {class: "exam"}, el("b", {}, `${name}${good ? ", " + day(good.at) : ""}`), " " + p.join(" "));
  }).filter(Boolean);
  $("learned").replaceChildren(...(rows.length ? rows : [el("p", {}, "MIA takes its first exam about five minutes after it starts.")]));
  $("learnnow").disabled = l.running; $("learnstate").textContent = l.running ? "Learning. This takes a minute or two and does not interrupt trading." : "";
}
async function changeStyle(style) {
  if (style === state.settings.profile) return;
  const t = state.mode === "sim" && state.trial, days = t ? Math.floor(Date.now() / 86400000 - t.started / 86400) : 0;
  const name = style === "trend" ? "Trend" : "Steady";
  if (days >= 1 && !await ask(`Switch to ${name}? The SIM trial has run for ${days} ${days === 1 ? "day" : "days"} and starts again from zero. Open trades carry on.`, `Switch to ${name}`)) return;
  await api("settings", "POST", {profile: style});
}
function showTrial(t, mode) {
  $("trialbox").hidden = !t || mode === "live"; if (!t) return;
  const key = JSON.stringify(t); if ($("trialchecks").dataset.key === key) return; $("trialchecks").dataset.key = key;
  $("trialstate").textContent = `Started ${new Date(t.started * 1000).toLocaleDateString("en-GB", {day: "numeric", month: "long", year: "numeric"})}. ` + {running: "Still running.", passed: "Passed.", failed: "Not passed. Look at the points marked with a cross."}[t.status]
    + (t.longest_gap >= 24 ? ` Longest time offline: ${Math.round(t.longest_gap)} hours.` : "");
  $("trialchecks").replaceChildren(...t.checks.map(c => el("li", {class: c.ok === true ? "yes" : c.ok === false ? "no" : ""}, el("span", {"aria-hidden": "true"}, c.ok === true ? "✓" : c.ok === false ? "✕" : "·"), c.text)));
}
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
    document.querySelectorAll("[name=profile]").forEach(r => r.onchange = act(() => changeStyle(r.value)));
  }
  $("picks").querySelectorAll("input").forEach(i => i.checked = f.markets.includes(i.value));
  document.querySelectorAll("[name=profile]").forEach(r => r.checked = r.value === f.profile);
  $("keystate").textContent = f.keys ? "Price keys are saved. Stocks, gold and silver are on." : "S&P 500, Nasdaq, smaller US companies, gold and silver need a free Alpaca account. Create paper trading keys at alpaca.markets and enter them here. They are encrypted on this computer.";
  $("keyform").hidden = f.keys; $("forget").hidden = !f.keys;
  $("bootline").hidden = !f.can_start_with_windows; $("boot").checked = f.start_with_windows;
  $("version").textContent = "Version " + s.version;
  showLearning(s.learning); showTrial(s.trial, s.mode);
  $("phonebox").hidden = s.mode === "live"; $("phoneon").checked = s.phone.on; $("phonetest").hidden = !s.phone.on;
  $("phonestate").textContent = s.phone.on ? `Install the free app ntfy on your phone and subscribe to the topic ${s.phone.channel}. Anyone who knows this name can read the messages, so keep it to yourself. They contain no amounts, coins or keys.`
    : "Off. MIA uses the free app ntfy for this. You need no account.";
  $("awakeline").hidden = s.mode === "live" || !f.can_start_with_windows; $("awake").checked = f.stay_awake;
  const k = s.check, p1 = x => (x * 100).toFixed(1).replace("-", "−") + "%";
  $("tradecheck").textContent = !k || k.status === "collecting" ? `Trade check: ${k?.trades || 0} of the first 10 trades finished. Then MIA compares her real results with the replay.`
    : k.status === "below" ? `Trade check after ${k.checked} trades: worse than normal bad luck (${p1(k.average)} per trade, normal is above ${p1(k.limit)}). New purchases are half size.`
    : `Trade check after ${k.checked} trades: within the normal range.`;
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

// ---- Chart page: candles that move with every trade
const VIEWS = ["today", "live", "trades", "replay", "settings"];
const C = {symbol: "BTC-USD", span: "1D", data: null, last: null, error: "", asked: 0, cross: null, open: true};
const chartOn = () => !$("live").hidden && !document.hidden;
const marketName = sym => state?.markets.find(m => m.symbol === sym)?.name ?? sym;
function showChips(s) {
  const key = s.markets.map(m => m.symbol).join() + C.symbol + s.feeds?.keys;
  if ($("chips").dataset.key === key) return;
  $("chips").dataset.key = key;
  $("chips").replaceChildren(...s.markets.map(m => { const b = el("button", {type: "button"}, m.name); b.setAttribute("aria-pressed", m.symbol === C.symbol); b.onclick = () => pick(m.symbol); return b; }));
}
function pick(symbol, span = C.span) {
  const same = symbol === C.symbol && C.last;
  Object.assign(C, {symbol, span, data: null, error: "", cross: null, last: same ? C.last : null, open: same ? C.open : true});
  document.querySelectorAll("#spans button").forEach(b => b.setAttribute("aria-pressed", b.dataset.span === span));
  showChips(state); listen(); drawCandles(); loadCandles();
}
async function loadCandles() {
  const ask = ++C.asked;
  try {
    const d = await api(`chart/${encodeURIComponent(C.symbol)}?span=${C.span}`);
    if (ask !== C.asked) return;
    C.data = d; C.error = ""; C.last ??= {price: d.candles.at(-1)[4], time: d.candles.at(-1)[0]};
    if (d.kind === "crypto") { const t = ticks.get(C.symbol); if (t) livePrice(t, Date.now() / 1000); }
  } catch (x) { if (ask !== C.asked) return; if (!C.data) C.error = x.message; }
  drawCandles();
}
function livePrice(p, time, session = true) {
  C.last = {price: p, time};
  const d = C.data; if (!d || !session) return;
  const c = d.candles, start = d.step >= 86400 && d.kind === "fund" ? c.at(-1)[0] : Math.floor(time / d.step) * d.step, now = c.at(-1);
  if (start > now[0]) { c.push([start, p, p, p, p, 0]); c.shift(); }
  else if (start === now[0]) { now[2] = Math.max(now[2], p); now[3] = Math.min(now[3], p); now[4] = p; }
}
async function followStock() {
  for (;;) {
    let wait = 1000;
    if (chartOn() && C.data?.kind === "fund") {
      const sym = C.symbol;
      try { const q = await api("quote/" + encodeURIComponent(sym)); if (sym === C.symbol) { C.open = q.open; livePrice(q.price, q.time, q.open); drawCandles(); } if (!q.open) wait = 15000; } catch { wait = 5000; }
      for (let i = 0; i < wait / 250 && sym === C.symbol; i++) await new Promise(r => setTimeout(r, 250));
    } else await new Promise(r => setTimeout(r, 250));
  }
}
setInterval(() => { if (chartOn() && state) loadCandles(); }, 30000);
let drawing = false;
function drawCandles() { if (!drawing) { drawing = true; requestAnimationFrame(() => { drawing = false; if (!$("live").hidden) paintCandles(); }); } }
function paintCandles() {
  const cv = $("candles"), W = cv.clientWidth, H = cv.clientHeight, dpr = devicePixelRatio || 1, d = C.data, css = getComputedStyle(document.body);
  if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
  const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  $("cname").textContent = marketName(C.symbol);
  if (!d) { $("cprice").textContent = $("cchange").textContent = ""; $("cnote").textContent = C.error || "Loading prices"; return; }
  // resolve light-dark() to real colours once per paint
  const probe = $("candleprobe") ?? document.body.appendChild(Object.assign(el("i"), {id: "candleprobe", hidden: true})), color = v => { probe.style.color = `var(--${v})`; return getComputedStyle(probe).color; };
  const ink = color("ink"), soft = color("soft"), line = color("line"), up = color("up"), down = color("down"), sheet = color("sheet"), accent = color("button"), onaccent = color("onbutton");
  const cs = d.candles, right = 82, bottom = 26, w = (W - right) / cs.length, m = state.markets.find(x => x.symbol === C.symbol), buy = m?.line;
  let lo = Math.min(...cs.map(c => c[3])), hi = Math.max(...cs.map(c => c[2])); const room = (hi - lo) * .08 || hi * .001; lo -= room; hi += room;
  const showBuy = buy && buy > lo - (hi - lo) * .35 && buy < hi + (hi - lo) * .35; if (showBuy) { lo = Math.min(lo, buy - room); hi = Math.max(hi, buy + room); }
  const Y = v => 6 + (hi - v) / (hi - lo) * (H - bottom - 12), X = i => (i + .5) * w;
  g.font = `12.5px ${css.fontFamily}`; g.textBaseline = "middle"; g.lineWidth = 1;
  const p = C.last.price, yp = Y(p), step = [1, 2, 2.5, 5, 10].map(k => k * 10 ** Math.floor(Math.log10((hi - lo) / 5))).find(k => (hi - lo) / k <= 7);
  const digits = v => usd(v, p >= 10 ? 2 : p >= .1 ? 4 : 6, "USD");
  for (let v = Math.ceil(lo / step) * step; v < hi; v += step) {
    const y = Math.round(Y(v)) + .5; g.strokeStyle = line; g.beginPath(); g.moveTo(0, y); g.lineTo(W - right, y); g.stroke();
    if (Math.abs(y - yp) > 16 && !(showBuy && Math.abs(y - Y(buy)) < 14)) { g.fillStyle = soft; g.fillText(digits(v), W - right + 10, y); }
  }
  const when = (t, full) => { const day = d.step >= 86400, o = day ? {day: "numeric", month: "short", ...(full ? {year: "numeric"} : {}), timeZone: "UTC"} : C.span === "1W" && !full ? {weekday: "short", day: "numeric"} : {...(full ? {weekday: "short", day: "numeric", month: "short"} : {}), hour: "2-digit", minute: "2-digit"}; return new Date(t * 1000).toLocaleString("en-GB", o); };
  const marks = Math.max(2, Math.floor((W - right) / 130)); g.fillStyle = soft; g.textAlign = "center";
  for (let k = 0; k < marks; k++) { const i = Math.round((k + .5) / marks * (cs.length - 1)); g.fillText(when(cs[i][0]), X(i), H - 9); }
  g.textAlign = "left";
  const body = Math.max(1, Math.min(14, w * .68));
  cs.forEach((c, i) => {
    const x = X(i), rise = c[4] >= c[1]; g.fillStyle = g.strokeStyle = rise ? up : down;
    g.fillRect(Math.round(x) - .5, Y(c[2]), 1, Math.max(1, Y(c[3]) - Y(c[2])));
    const a = Y(Math.max(c[1], c[4])), b = Y(Math.min(c[1], c[4])); g.fillRect(x - body / 2, a, body, Math.max(1, b - a));
  });
  if (showBuy) {
    const y = Math.round(Y(buy)) + .5; g.strokeStyle = accent; g.setLineDash([5, 4]); g.beginPath(); g.moveTo(0, y); g.lineTo(W - right, y); g.stroke(); g.setLineDash([]);
    g.fillStyle = accent; if (Math.abs(y - yp) > 16) g.fillText("Buy line", W - right + 10, y);
  }
  g.strokeStyle = ink; g.setLineDash([1, 3]); g.beginPath(); g.moveTo(0, Math.round(yp) + .5); g.lineTo(W - right, Math.round(yp) + .5); g.stroke(); g.setLineDash([]);
  const tag = digits(p); g.fillStyle = accent; g.beginPath(); g.roundRect(W - right + 4, yp - 11, g.measureText(tag).width + 13, 22, 5); g.fill(); g.fillStyle = onaccent; g.fillText(tag, W - right + 10.5, yp + .5);
  let shown = null;
  if (C.cross != null) {
    const i = Math.max(0, Math.min(cs.length - 1, Math.floor(C.cross / w))); shown = cs[i];
    g.strokeStyle = soft; g.beginPath(); g.moveTo(Math.round(X(i)) + .5, 0); g.lineTo(Math.round(X(i)) + .5, H - bottom); g.stroke();
  }
  const first = cs[0][1], diff = p - first, word = {"1H": "in the last hour", "1D": d.kind === "fund" ? "on this trading day" : "in 24 hours", "1W": "in a week", "3M": "in 3 months", "1Y": "in a year"}[C.span];
  $("cprice").textContent = digits(p);
  $("cchange").textContent = shown ? `${when(shown[0], true)}   Open ${digits(shown[1])}   High ${digits(shown[2])}   Low ${digits(shown[3])}   Close ${digits(shown[4])}` : `${diff < 0 ? "−" : "+"}${digits(Math.abs(diff))} (${diff < 0 ? "−" : "+"}${Math.abs(diff / first * 100).toFixed(2)}%) ${word}`;
  $("cchange").className = shown ? "" : diff < 0 ? "down" : "up";
  cv.setAttribute("aria-label", `${marketName(C.symbol)}, ${digits(p)}, ${$("cchange").textContent}`);
  const streaming = d.kind === "crypto" ? ticks.has(C.symbol) && Date.now() - feedSeen < 15000 : C.open;
  $("cnote").textContent = (streaming ? d.kind === "crypto" ? "Live from Coinbase, trade by trade." : "Live from Alpaca (IEX exchange), every second." : d.kind === "crypto" ? "Waiting for live prices. The candles refresh every 30 seconds." : `The US market is closed. Last price from ${when(C.last.time, true)}. It opens Monday to Friday at 15:30 German time.`)
    + (buy ? ` MIA's buy line is ${digits(buy)}, ${p < buy ? `${((buy / p - 1) * 100).toFixed(1)}% above this price` : "below this price"}.` : m ? "" : " MIA does not trade this one; it is only for watching.");
}
$("candles").onpointermove = e => { C.cross = e.offsetX; drawCandles(); };
$("candles").onpointerleave = () => { C.cross = null; drawCandles(); };
document.querySelectorAll("#spans button").forEach(b => b.onclick = () => pick(C.symbol, b.dataset.span));
$("find").onsubmit = e => { e.preventDefault(); const v = $("findname").value.trim().toUpperCase().replace("/", "-"); if (v) { pick(v); $("findname").value = ""; } };
addEventListener("resize", drawCandles);

// ---- Replay page
let replaySeen = 0, replayBusy = false;
const dayText = x => new Date(x + "T12:00").toLocaleDateString("en-GB", {day: "numeric", month: "short", year: "numeric"});
async function watchReplay() {
  if (replayBusy) return; replayBusy = true;
  try {
    for (;;) {
      const r = await api("replay");
      $("rrun").disabled = r.running; $("rstop").hidden = !r.running;
      $("rstage").textContent = r.running ? r.stage ?? "Starting" : r.error ?? "";
      if (r.result && r.result.made !== replaySeen) { replaySeen = r.result.made; showReplay(r.result); }
      if (!r.running || $("replay").hidden) break;
      await new Promise(f => setTimeout(f, 400));
    }
  } catch (x) { $("rstage").textContent = x.message; }
  replayBusy = false;
}
let lastReplay = null;
function showReplay(r) {
  lastReplay = r; $("rresult").hidden = false;
  const end = r.money * (1 + r.result);
  $("rline").replaceChildren(el("b", {class: r.result < 0 ? "down" : "up"}, pct(r.result)), ` ${usd(r.money, 0, "USD")} became ${usd(end, 0, "USD")}`);
  $("rfacts").textContent = `${dayText(r.start)} to ${dayText(r.end)}, ${r.profile === "trend" ? "Trend" : "Steady"} style. ` + (r.yearly != null ? `That is ${pct(r.yearly)} a year. ` : "")
    + `Biggest drop on the way: ${pct(r.drop)}. ` + (r.count ? `Won ${r.won} of ${r.count} finished trades (${Math.round(r.won / r.count * 100)}%). ` : "No finished trades. ") + `${r.months_up} of ${r.months} months ended higher. `
    + `Buying everything and holding it: ${pct(r.hold)}, biggest drop ${pct(r.hold_drop)}.` + (r.funds ? "" : r.markets_wanted === "coins" ? " Coins only, like LIVE." : " Coins only, because no Alpaca key was saved.");
  $("rluck").hidden = !r.luck;
  if (r.luck) $("rluck").textContent = `One year with the same rules, depending on luck: 9 of 10 years between ${pct(r.luck.bad)} and ${pct(r.luck.good)}, typically ${pct(r.luck.middle)}. About ${Math.round(r.luck.losing * 100)} of 100 years lose money. The future can be worse than this past.`;
  drawReplay();
  const head = (...x) => el("tr", {}, ...x.map((t, i) => el("th", i ? {class: "n"} : {}, t))), cell = (t, c = "n") => el("td", {class: c}, t);
  $("rmarkets").replaceChildren(head("Market", "Trades", "Won", "Average result"), ...r.markets.map(m => el("tr", {}, el("td", {}, m.name), cell(m.trades), cell(m.trades ? m.won : "–"), cell(m.average == null ? "–" : pct(m.average), "n " + (m.average == null ? "" : m.average < 0 ? "down" : "up")))));
  $("rtrades").replaceChildren(head("Market", "Bought", "Sold", "Kind", "Result"), ...[...r.trades].reverse().map(t => el("tr", {}, el("td", {}, t.name), cell(dayText(t.opened)), cell(dayText(t.closed)), cell(t.kind === "dip" ? "Dip" : "Trend"), cell(pct(t.result), "n " + (t.result < 0 ? "down" : "up")))));
}
function drawReplay() {
  const r = lastReplay, box = $("rcurve"); if (!r || $("replay").hidden) return;
  box.replaceChildren();
  const c = r.curve, W = box.clientWidth, H = 260, right = 84, v = c.flatMap(p => [p[1], p[2]]); let lo = Math.min(...v), hi = Math.max(...v); const pad = (hi - lo) * .06 || 1; lo -= pad; hi += pad;
  const X = i => i / Math.max(1, c.length - 1) * (W - right), Y = x => 8 + (hi - x) / (hi - lo) * (H - 38), path = k => c.map((p, i) => (i ? "L" : "M") + X(i).toFixed(1) + " " + Y(p[k]).toFixed(1)).join("");
  box.append(svg("line", {x1: 0, x2: W - right, y1: Y(r.money), y2: Y(r.money), stroke: "var(--line)"}), 
    svg("path", {d: path(2), fill: "none", stroke: "var(--soft)", "stroke-width": 1.5, "stroke-dasharray": "4 4"}), svg("path", {d: path(1), fill: "none", stroke: "var(--ink)", "stroke-width": 2, "stroke-linejoin": "round"}));
  let a = Y(c.at(-1)[1]) + 4, b = Y(c.at(-1)[2]) + 4; if (Math.abs(a - b) < 15) b = a + (b >= a ? 15 : -15);
  if (Math.min(Math.abs(Y(r.money) + 4 - a), Math.abs(Y(r.money) + 4 - b)) > 15) box.append(svg("text", {x: W - right + 8, y: Y(r.money) + 4}, "Start"));
  box.append(svg("text", {x: W - right + 8, y: a, class: "strong"}, usd(c.at(-1)[1], 0, "USD")), svg("text", {x: W - right + 8, y: b}, usd(c.at(-1)[2], 0, "USD")), svg("text", {x: 0, y: H - 4}, dayText(c[0][0])), svg("text", {x: W - right, y: H - 4, "text-anchor": "end"}, dayText(c.at(-1)[0])));
  box.setAttribute("aria-label", $("rfacts").textContent);
  hover(box, H, W - right, x => { const i = Math.round(x / (W - right) * (c.length - 1)), p = c[i]; return {x: X(i), y: Y(p[1]), text: `${dayText(p[0])}\nMIA ${usd(p[1], 0, "USD")}\nHeld ${usd(p[2], 0, "USD")}`}; });
}
addEventListener("resize", drawReplay);
$("rperiod").onchange = () => document.querySelectorAll("#replayform .own").forEach(x => x.hidden = $("rperiod").value !== "own");
$("replayform").onsubmit = async e => {
  e.preventDefault();
  const iso = d => d.toISOString().slice(0, 10), now = new Date(), year = new Date(now - 365 * 864e5), kind = $("rperiod").value;
  const start = {mar: "2026-03-01", year: iso(year), two: "2025-01-01", long: "2019-01-01"}[kind] ?? $("rfrom").value, end = kind === "own" ? $("rto").value : iso(now);
  if (!start || !end) { $("rstage").textContent = "Choose both dates."; return; }
  try { $("rrun").disabled = true; await api("replay", "POST", {start, end, profile: $("rstyle").value, markets: $("rmix").value}); watchReplay(); } catch (x) { $("rrun").disabled = false; $("rstage").textContent = x.message; }
};
$("rstop").onclick = act(() => api("replay", "DELETE"));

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
  const extra = !$("live").hidden && /-/.test(C.symbol) ? [C.symbol] : [];
  const want = [...new Set([...coins.flatMap(c => [quoted(c, "USD"), quoted(c, state.currency)]), ...extra])].sort(), key = want.join();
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
    for (const ev of m.events ?? []) for (const t of ev.tickers ?? []) if (+t.price > 0) { ticks.set(t.product_id, +t.price); if (chartOn() && t.product_id === C.symbol) { livePrice(+t.price, Date.now() / 1000); drawCandles(); } }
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
  $("replaytab").hidden = s.mode === "live"; if (!$("live").hidden) showChips(s);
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
    if (wait > 1500) say(wait < 60000 ? (state?.update?.installing ? "Installing the update" : "Reconnecting to MIA") : "MIA is closed. Open it again from the Start menu.");
    if (wait > 60000) $("power").hidden = true;
    await new Promise(r => setTimeout(r, wait < 60000 ? 250 : 3000));
  }
}
document.querySelectorAll("nav button").forEach(b => b.onclick = () => {
  document.querySelectorAll("nav button").forEach(x => x === b ? x.setAttribute("aria-current", "page") : x.removeAttribute("aria-current"));
  for (const v of VIEWS) $(v).hidden = v !== b.dataset.view;
  if (b.dataset.view === "trades") showTrades().catch(x => notice(x.message));
  if (state) { showCurve(state); paint(); }
  if (b.dataset.view === "live" && state) pick(C.symbol);
  if (b.dataset.view === "replay") { drawReplay(); watchReplay(); }
});
$("power").onclick = act(async () => {
  if (!state) return;
  if (state.mode !== "live") return api(state.running ? "stop" : "start", "POST");
  if (state.running) {
    if (await ask("Stop LIVE trading? Waiting orders are cancelled. Coins MIA holds stay on Coinbase and are no longer watched.", "Stop MIA")) await api("stop", "POST");
  } else if (await ask(`MIA will buy and sell on Coinbase by itself, using up to ${usd(state.live.limit, 0)} of your real money. You can lose it.`, "Start LIVE trading", "LIVE")) { await api("start", "POST", {confirm: "LIVE"}); notice(""); }
});
document.querySelectorAll("#styles button").forEach(b => b.onclick = act(() => changeStyle(b.dataset.style)));
document.querySelectorAll("#modes button").forEach(b => b.onclick = async () => {
  if (!state || b.dataset.mode === state.mode) return;
  say(`Opening ${b.textContent}`);
  try { location.href = (await api("switch", "POST")).url; } catch (x) { say(""); notice(x.message); }
});
const liveKey = () => ({quote: $("lq").value, ...(state.live.saved_key ? {} : {key: $("lk").value.trim(), secret: $("ls").value.trim()})});
for (const id of ["lk", "ls", "lq"]) $(id).addEventListener("input", () => { $("lmoney").hidden = true; $("lresult").textContent = ""; });
$("lcheck").onclick = async () => {
  $("lcheck").disabled = true; $("lresult").textContent = "Asking Coinbase";
  try {
    const r = await api("live/check", "POST", liveKey());
    $("lresult").textContent = `Key works. ${usd(r.cash, 2, $("lq").value)} available. Coins: ${r.coins.join(", ")}.` + (r.warning ? " " + r.warning : "");
    const top = Math.min(Math.floor(r.cash), state.live.highest_limit ?? 1e5); $("lb").max = top; $("lb").value = Math.min(200, top); $("lmoney").hidden = false;
  } catch (x) { $("lresult").textContent = x.message; }
  $("lcheck").disabled = false;
};
$("liveform").onsubmit = act(async () => { await api("live/setup", "POST", {...liveKey(), budget: +$("lb").value, max_loss: +$("ll").value}); $("liveform").reset(); $("lmoney").hidden = true; $("lresult").textContent = ""; notice("LIVE account saved. Nothing is traded until you press START."); });
$("limitform").onsubmit = act(async () => { const v = +$("newlimit").value; if (await ask(`Let MIA use up to ${usd(v, 0)} of your real money?`, "Change limit")) { await api("live/limit", "POST", {budget: v}); $("newlimit").value = ""; } });
$("sellall").onclick = act(async () => { if (await ask("Sell every coin MIA holds right now, at up to 1% below the current price, and stop? Your other coins are not touched.", "Sell everything")) await api("live/sell-all", "POST"); });
$("forgetlive").onclick = act(async () => { if (await ask("Remove the Coinbase key from this computer? You should also delete it at Coinbase.", "Remove key")) await api("live/forget", "POST"); });
$("awake").onchange = act(e => api("settings", "POST", {stay_awake: e.target.checked}));
$("phoneon").onchange = act(e => api("phone", "POST", {on: e.target.checked}));
$("phonetest").onclick = async () => { $("phoneresult").textContent = "Sending"; try { await api("phone/test", "POST"); $("phoneresult").textContent = "Sent. Look at your phone."; } catch (x) { $("phoneresult").textContent = x.message; } };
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
$("learnnow").onclick = act(() => api("learn", "POST"));
$("updatenow").onclick = act(async () => { $("updatestate").textContent = "Looking for a new version"; await api("update", "POST"); });
$("quit").onclick = act(async () => { if (await ask("Quit MIA? It stops trading until you open it again.", "Quit MIA")) { await api("quit", "POST"); window.close(); } });
addEventListener("resize", () => state && showCurve(state));
follow(); followStock();
