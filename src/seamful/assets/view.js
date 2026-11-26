(() => {
  "use strict";

  const data = JSON.parse(document.getElementById("overview").textContent);
  const SVGNS = "http://www.w3.org/2000/svg";
  const ROOT = "(root)";
  const PAIRS = ["import-not-allowed", "private-reach"];

  // ---------- small helpers ----------

  function fill(node, attrs, children) {
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "text") node.textContent = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat(Infinity)) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }
  const el = (tag, attrs, ...children) => fill(document.createElement(tag), attrs, children);
  const svg = (tag, attrs, ...children) =>
    fill(document.createElementNS(SVGNS, tag), attrs, children);
  const count = (n, one, many) => `${num(n)} ${n === 1 ? one : many || one + "s"}`;
  const num = (n) => Number(n || 0).toLocaleString("en-US");
  const list = (value) => (Array.isArray(value) ? value : []);
  const cut = (text, room) => (text.length > room ? text.slice(0, Math.max(1, room - 1)) + "…" : text);

  // ---------- the model ----------

  const code = list(data.modules).filter((m) => m.name !== ROOT);
  const part = new Map();
  for (const m of code) part.set(m.name, m);
  for (const o of list(data.outside)) part.set(o.name, { ...o, outside: true });
  const total = code.reduce((sum, m) => sum + (m.lines || 0), 0);
  const share = (m) => (total ? (m.lines || 0) / total : 0);
  const percent = (fraction) => `${Math.round(fraction * 100)}%`;

  // A group with a rule is drawn as a band. `past`: the names a member takes past the rule.
  const groups = list(data.groups).filter((g) => g.uses);
  const groupOf = new Map();
  for (const g of groups) for (const name of g.members) if (!groupOf.has(name)) groupOf.set(name, g);
  const past = (name) => (groupOf.has(name) && groupOf.get(name).past[name]) || 0;
  const kept = (g) => g.members.filter((name) => !past(name)).length;
  // more parts than this, and an allowed use is drawn only for what is chosen or pointed at
  const MANY = 15;
  const many = part.size > MANY;
  // this many parts or fewer, and each tile says what its part is for; more, and it says
  // so when pointed at or focused
  const FEW = 10;
  const purposeShown = code.length <= FEW;
  const purposeOf = (p) => (p.purpose || "").trim();
  const keeperOf = new Map(list(data.data).map((d) => [d.name, d.owner]));

  // The parts a side names: itself, or for `plugins/*` what is shown under plugins or
  // lives directly in its folder.
  function named(side) {
    if (!side.endsWith("/*")) return part.has(side) ? [side] : [];
    const holder = side.slice(0, -2);
    const under = (list(data.groups).find((g) => g.name === holder) || { members: [] }).members;
    return [...part.keys()].filter((name) => under.includes(name) || name.slice(0, name.lastIndexOf("/")) === holder);
  }

  // What does not fit, as the tool gives it: `lines` are drawn, `also` is lit with it.
  const misfits = list(data.misfits).map((m, index) => {
    const pair = PAIRS.includes(m.kind) ? m.about.split(" -> ") : [];
    const writer = m.kind === "second-writer" ? m.about.split(": ") : [];
    const fit = { index, ...m, where: m.part === "entry" ? "the entry point" : m.part, lines: [], also: [] };
    if (pair.length === 2 && part.has(pair[1])) {
      fit.lines = m.parts.map((name) => [name, pair[1]]);
      fit.also = [pair[1]];
    } else if (writer.length === 2) {
      const owner = keeperOf.get(writer[0]);
      const writers = named(writer[1]).filter((name) => m.parts.includes(name) || part.get(name).outside);
      fit.lines = part.has(owner) ? writers.map((name) => [name, owner]) : [];
      fit.also = [...writers, owner].filter((name) => part.has(name));
      fit.writes = writer[0];
    } else {
      fit.use = list(data.uses).some((u) => u.name === m.about) ? m.about : null;
    }
    return fit;
  });
  const misfitsOf = (name) => misfits.filter((m) => m.parts.includes(name));

  // The lines of the picture. `may`: an allowed use. `out`: to or from an outside part,
  // said and not checked. `misfit`: accepted as not fitting. `breaks`: neither allowed nor
  // accepted. Under a rule a member's allowed uses are not drawn: the band says them.
  const edges = [];
  const edgeKey = (a, b) => `${a}\n${b}`;
  const drawn = new Set();
  function addEdge(from, to, kind, misfit) {
    if (from === to || !part.has(from) || !part.has(to) || drawn.has(edgeKey(from, to))) return {};
    drawn.add(edgeKey(from, to));
    const edge = { from, to, kind, misfit };
    edges.push(edge);
    return edge;
  }
  for (const m of misfits) for (const [from, to] of m.lines) addEdge(from, to, "misfit", m);
  for (const u of list(data.undeclared_imports)) addEdge(u.from, u.to, "breaks", null);
  // an outside part that names a part outside the package runs it, and with a rule its
  // members: that line goes to their band
  const bandName = (name) => `${name}/*`;
  const runs = (p, target) => p.outside && part.get(target).run;
  for (const p of part.values()) {
    const rule = groupOf.has(p.name) ? groupOf.get(p.name).uses : [];
    for (const target of list(p.uses)) {
      if (rule.includes(target) || !part.has(target)) continue;
      if (runs(p, target) && groups.some((g) => g.name === target)) {
        edges.push({ from: p.name, to: bandName(target), kind: "out", runs: true });
        continue;
      }
      const edge = addEdge(p.name, target, p.outside || part.get(target).outside ? "out" : "may", null);
      if (runs(p, target)) edge.runs = true;
    }
  }
  const loud = (edge) => edge.kind === "misfit" || edge.kind === "breaks";
  const breaks = edges.filter((e) => e.kind === "breaks");
  const fitting = code.filter((m) => !misfitsOf(m.name).length).length;

  // What the last agree does not hold yet: parts by name, misfit entries by kind and about.
  // Known only of the working tree, and for the entries only when that agree can be read.
  const agreedParts = !data.ref && data.agreed ? list(data.agreed.parts) : null;
  const agreed = list(data.agreements).filter((a) => a.misfits); // those whose bones can be read
  const lastHeld = agreed[agreed.length - 1];
  const newPart = (name) => Boolean(agreedParts && !agreedParts.includes(name));
  const newMisfit = (m) => Boolean(!data.ref && lastHeld && !lastHeld.misfits.includes(`${m.kind}: ${m.about}`));

  // ---------- the layout: fixed rules, no chance ----------
  //
  // Parts stand in rows by who uses whom: a part is one row above the highest part it may
  // use, so what the app stands on is at the bottom and what starts it at the top. A group
  // with a rule is a band: its members in rows, and under them a well holding the parts
  // the rule lets them use. The other parts are a column to the left. Outside services
  // that call the app are above it, those it calls below.

  const GAP = 14; // between tiles in a row
  const ROWGAP = 34; // between rows: room for the lines
  const PAD = 16;
  const CHAR = 7.9; // width of a character of a part's name
  const SMALL = 6.1; // and of the small text under it

  const wellOf = new Map(); // part -> the group whose well it stands in
  for (const g of groups) {
    for (const name of g.uses) {
      if (part.has(name) && !part.get(name).outside && !groupOf.has(name) && !wellOf.has(name)) {
        wellOf.set(name, g);
      }
    }
  }
  const plain = code.filter((m) => !groupOf.has(m.name)).map((m) => m.name);

  // the row of each plain part: 0 uses nothing in the app
  const depth = new Map();
  const below = (name) => list(part.get(name).uses).filter((u) => u !== name && plain.includes(u));
  (function rows() {
    const walking = new Set();
    const visit = (name) => {
      if (depth.has(name)) return depth.get(name);
      if (walking.has(name)) return -1; // a cycle: this use does not lift the part
      walking.add(name);
      let d = 0;
      for (const used of below(name)) d = Math.max(d, visit(used) + 1);
      walking.delete(name);
      depth.set(name, d);
      return d;
    };
    plain.forEach(visit);
    const top = Math.max(0, ...depth.values());
    // a part nothing in the app uses, and that uses nothing, is started from outside: top
    for (const name of plain) {
      if (!below(name).length && !plain.some((other) => below(other).includes(name))) {
        depth.set(name, top);
      }
    }
  })();

  const members = (name) => groupOf.get(name).members;
  const usedByMembers = (name, g) =>
    g.members.filter((member) => list(part.get(member).imports).includes(name)).length;

  // the small lines under a part's name
  function notes(name) {
    const p = part.get(name);
    const fresh = newPart(name) ? ["+ not agreed yet"] : [];
    if (p.outside) return ["outside the app", ...direction(p), ...fresh];
    const lines = [`${count(p.lines, "line")} · ${percent(share(p))}`, ...fresh];
    if (p.drift === "undeclared") lines.push("in the code, not in the bones");
    if (p.drift === "missing") lines.push("no code yet");
    const g = wellOf.get(name);
    if (g) {
      lines.push(`offers ${count(p.exports, "name")}`);
      lines.push(`${usedByMembers(name, g)} of ${g.members.length} members use it`);
    } else if (!groupOf.has(name) && list(p.used_by).length) {
      lines.push(`used by ${list(p.used_by).length}`);
    }
    if (list(p.keeps).length) lines.push(`keeps ${p.keeps.join(", ")}`);
    if (list(p.started_by).length) lines.push(`started by ${p.started_by.join(", ")}`);
    return lines;
  }
  // which way the lines of an outside part go
  function direction(p) {
    const said = list(p.uses).filter((n) => part.has(n));
    const run = said.filter((n) => part.get(n).run);
    return [
      list(p.used_by).length ? "the app calls it" : "",
      said.length > run.length ? "it calls the app" : "",
      run.length ? "it runs these" : "",
    ].filter(Boolean);
  }
  const shortName = (name) =>
    groupOf.has(name) && name.startsWith(groupOf.get(name).name + "/")
      ? name.slice(groupOf.get(name).name.length + 1)
      : name;

  const box = new Map(); // part -> {x, y, w, h, row}
  function size(name) {
    const p = part.get(name);
    const grow = p.outside ? 0 : Math.sqrt(share(p));
    const text = notes(name);
    const badge = misfitsOf(name).length || groupOf.has(name) ? 34 : 0;
    const w = Math.max(
      92 + 200 * grow,
      shortName(name).length * CHAR + 22 + badge,
      Math.min(230, Math.max(...text.map((line) => line.length)) * SMALL + 22),
      purposeShown ? Math.min(210, purposeOf(p).length * SMALL + 22) : 0,
    );
    const said = purposeShown && purposeOf(p) ? 1 : 0;
    const h = Math.max(44 + 100 * grow, 30 + 14 * (text.length + said) + 6);
    return { w: Math.round(w), h: Math.round(h) };
  }

  // Rows of tiles, each centred, no row wider than `room`. Returns the block's size and
  // sets each tile's place relative to the block.
  function stack(rows, room) {
    const lines = [];
    for (const row of rows) {
      let line = [];
      let width = 0;
      for (const name of row) {
        const s = size(name);
        if (line.length && width + GAP + s.w > room) {
          lines.push(line);
          line = [];
          width = 0;
        }
        width += (line.length ? GAP : 0) + s.w;
        line.push({ name, ...s });
      }
      if (line.length) lines.push(line);
    }
    const widthOf = (line) => line.reduce((sum, t) => sum + t.w, 0) + GAP * (line.length - 1);
    const w = Math.max(0, ...lines.map(widthOf));
    let y = 0;
    lines.forEach((line, row) => {
      const h = Math.max(...line.map((t) => t.h));
      let x = (w - widthOf(line)) / 2;
      for (const t of line) {
        box.set(t.name, { x, y: y + (h - t.h) / 2, w: t.w, h: t.h, row });
        x += t.w + GAP;
      }
      y += h + ROWGAP;
    });
    return { w, h: Math.max(0, y - ROWGAP), names: lines.flat().map((t) => t.name) };
  }
  function move(block, dx, dy) {
    for (const name of block.names) {
      const b = box.get(name);
      b.x += dx;
      b.y += dy;
    }
    return block;
  }

  // The rows of some plain parts, top first; in a row, by where the parts they use and the
  // parts that use them stand, so lines cross less. Ties go to the name.
  function inRows(names) {
    const levels = [...new Set(names.map((n) => depth.get(n)))].sort((a, b) => a - b);
    const rows = levels.map((d) => names.filter((n) => depth.get(n) === d).sort());
    const at = new Map();
    const settle = () => rows.forEach((row) => row.forEach((n, i) => at.set(n, (i + 0.5) / row.length)));
    const mean = (n, near) => {
      const seen = near(n).filter((other) => at.has(other) && other !== n);
      return seen.length ? seen.reduce((sum, o) => sum + at.get(o), 0) / seen.length : at.get(n);
    };
    const order = (row, near) => {
      const key = new Map(row.map((n) => [n, mean(n, near)]));
      row.sort((a, b) => key.get(a) - key.get(b) || (a < b ? -1 : 1));
    };
    settle();
    for (const row of rows.slice(1)) order(row, below), settle();
    for (const row of rows.slice(0, -1).reverse()) order(row, (n) => list(part.get(n).used_by)), settle();
    return rows.reverse();
  }

  const frames = []; // {group, x, y, w, h, well: {x, y, w, h} | null}
  const bandBox = new Map(); // `<group>/*` -> its frame, where a line to all its members ends
  const at = (name) => box.get(name) || bandBox.get(name);
  const HEAD = 46; // a band's two lines of words
  let sheet = { w: 0, h: 0, app: null };
  (function layout() {
    const left = stack(inRows(plain.filter((n) => !wellOf.has(n))), groups.length ? 470 : 1100);
    const bands = groups.map((g) => {
      const inside = plain.filter((n) => wellOf.get(n) === g);
      const well = stack(inRows(inside), 600);
      const room = Math.max(well.w + 2 * PAD, 520);
      const tiles = stack([[...g.members].sort((a, b) => part.get(b).lines - part.get(a).lines || (a < b ? -1 : 1))], room);
      const words = Math.max(ruleWords(g).length, 40) * SMALL + 150;
      const w = Math.max(tiles.w, well.w + 2 * PAD, words) + 2 * PAD;
      const wellH = inside.length ? well.h + 2 * PAD + 14 : 0;
      const h = HEAD + (tiles.h ? tiles.h + ROWGAP : 0) + wellH + PAD;
      return { g, well, tiles, w, h, wellH, inside };
    });
    const out = list(data.outside).map((o) => o.name);
    const callers = out.filter((n) => list(part.get(n).uses).length);
    const called = out.filter((n) => !callers.includes(n));
    const strip = (names) => (names.length ? Math.max(...names.map((n) => size(n).h)) : 0);
    const EDGE = 26; // from the app's boundary to what is in it
    const above = callers.length ? strip(callers) + 46 : 22;
    const bandsH = bands.reduce((sum, b) => sum + b.h, 0) + 24 * Math.max(0, bands.length - 1);
    const bandsW = Math.max(0, ...bands.map((b) => b.w));
    const inner = Math.max(left.h, bandsH);
    const gap = left.w && bandsW ? 56 : 0;
    const x0 = 14 + EDGE;
    const y0 = above + EDGE + 20;
    move(left, x0, y0 + inner - left.h);
    let y = y0 + inner - bandsH;
    for (const b of bands) {
      const x = x0 + left.w + gap;
      const frame = { group: b.g, x, y, w: bandsW, h: b.h, well: null };
      move(b.tiles, x + (bandsW - b.tiles.w) / 2, y + HEAD);
      if (b.inside.length) {
        const wy = y + HEAD + (b.tiles.h ? b.tiles.h + ROWGAP : 0);
        frame.well = { x: x + PAD, y: wy, w: bandsW - 2 * PAD, h: b.wellH };
        move(b.well, x + (bandsW - b.well.w) / 2, wy + PAD + 14);
      }
      frames.push(frame);
      bandBox.set(bandName(b.g.name), frame);
      y += b.h + 24;
    }
    const app = { x: 14, y: above, w: left.w + gap + bandsW + 2 * EDGE, h: inner + 2 * EDGE + 20 };
    // an outside part stands over or under the first part it is tied to, pushed right
    // past the one before it
    const tied = (n) => [...list(part.get(n).uses), ...list(part.get(n).used_by)].find((o) => box.has(o));
    const place = (names, top) => {
      const centre = (n) => (tied(n) ? box.get(tied(n)).x + box.get(tied(n)).w / 2 : app.x + app.w / 2);
      let free = app.x;
      for (const n of [...names].sort((a, b) => centre(a) - centre(b) || (a < b ? -1 : 1))) {
        const s = size(n);
        const x = Math.max(free, centre(n) - s.w / 2);
        box.set(n, { x, y: top, w: s.w, h: s.h, row: -1 });
        free = x + s.w + GAP;
      }
      return free - GAP;
    };
    const right = Math.max(app.x + app.w, place(callers, 0), place(called, app.y + app.h + 46));
    sheet = { w: Math.max(right, app.x + app.w) + 14, h: app.y + app.h + (called.length ? 46 + strip(called) : 0) + 14, app };
  })();

  function ruleWords(g) {
    const loads = g.loaded_by ? `; loaded by name only by ${g.loaded_by}` : "";
    return `each may use: ${g.uses.join(", ") || "nothing"}${loads}`;
  }

  // ---------- the lines ----------

  // A line is one curve from a side of one tile to a side of the other. An allowed use
  // runs plainly from row to row, behind whatever stands between. A line that does not fit
  // must be seen: of the sides that face the other tile it takes the pair whose curve runs
  // behind the fewest tiles, then the shortest; pairs are tried in a fixed order, so equal
  // ones always fall the same way.
  // Where several lines share a side they are spread along it in the order of where they
  // go, so they do not cross there.
  const OUTWARD = { bottom: [0, 1], top: [0, -1], left: [-1, 0], right: [1, 0] };
  const SIDES = Object.keys(OUTWARD);
  const onSide = (b, side, along) =>
    ({
      top: [b.x + b.w * along, b.y],
      bottom: [b.x + b.w * along, b.y + b.h],
      left: [b.x, b.y + b.h * along],
      right: [b.x + b.w, b.y + b.h * along],
    })[side];
  function bezier(p0, leaves, p1, arrives) {
    const reach = ([ox, oy]) =>
      leaves === arrives ? 34 : Math.max(16, 0.55 * Math.abs(ox * (p1[0] - p0[0]) + oy * (p1[1] - p0[1])));
    const c0 = [0, 1].map((i) => p0[i] + OUTWARD[leaves][i] * reach(OUTWARD[leaves]));
    const c1 = [0, 1].map((i) => p1[i] + OUTWARD[arrives][i] * reach(OUTWARD[arrives]));
    return (t) => {
      const u = 1 - t;
      const k = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t];
      return [0, 1].map((i) => k[0] * p0[i] + k[1] * c0[i] + k[2] * c1[i] + k[3] * p1[i]);
    };
  }
  const within = (b, [x, y], slack) =>
    x > b.x - slack && x < b.x + b.w + slack && y > b.y - slack && y < b.y + b.h + slack;
  const SAMPLES = Array.from({ length: 31 }, (_, i) => (i + 1) / 32);
  const behind = (point, edge) =>
    [...box].some(([name, b]) => within(b, point, name === edge.from || name === edge.to ? -1 : 4));
  const taken = []; // where the lines that do not fit already leave and arrive
  function cost(edge, leaves, arrives, p0, p1) {
    const at = bezier(p0, leaves, p1, arrives);
    let hidden = 0;
    let length = 0;
    let last = p0;
    for (const t of SAMPLES) {
      const point = at(t);
      if (behind(point, edge)) hidden += 1;
      length += Math.hypot(point[0] - last[0], point[1] - last[1]);
      last = point;
    }
    const crowded = taken.filter(([x, y]) => [p0, p1].some((p) => Math.hypot(p[0] - x, p[1] - y) < 12)).length;
    // straight across a narrow gap, a line would lie under its own sign
    const across = Math.abs(OUTWARD[leaves][0] * (p1[0] - p0[0]) + OUTWARD[leaves][1] * (p1[1] - p0[1]));
    return hidden * 60 + length + crowded * 90 + (leaves !== arrives && across < 30 ? 300 : 0);
  }
  const centre = (b) => [b.x + b.w / 2, b.y + b.h / 2];
  const facing = (b, other) => SIDES.filter((s) => OUTWARD[s][0] * (centre(other)[0] - centre(b)[0]) + OUTWARD[s][1] * (centre(other)[1] - centre(b)[1]) > 0);
  function plainSides(a, b) {
    if (b.y >= a.y + a.h + 8) return ["bottom", "top"];
    if (a.y >= b.y + b.h + 8) return ["top", "bottom"];
    const gap = b.x > a.x ? b.x - (a.x + a.w) : a.x - (b.x + b.w);
    if (gap <= GAP + 1) return b.x > a.x ? ["right", "left"] : ["left", "right"];
    return ["top", "top"]; // the same row with a tile between: an arc over it
  }
  (function anchors() {
    const sides = new Map();
    const ALONG = [0.5, 0.25, 0.75];
    for (const edge of edges.filter(loud)) {
      const a = box.get(edge.from);
      const b = box.get(edge.to);
      const pairs = facing(a, b).flatMap((leaves) => facing(b, a).map((arrives) => [leaves, arrives]));
      let best = Infinity;
      for (const [leaves, arrives] of [...pairs, ["top", "top"], ["bottom", "bottom"]]) {
        for (const t0 of ALONG) {
          for (const t1 of ALONG) {
            const [p0, p1] = [onSide(a, leaves, t0), onSide(b, arrives, t1)];
            const found = cost(edge, leaves, arrives, p0, p1);
            if (found < best - 0.5) [best, edge.leaves, edge.arrives, edge.p0, edge.p1] = [found, leaves, arrives, p0, p1];
          }
        }
      }
      taken.push(edge.p0, edge.p1);
    }
    for (const edge of edges.filter((e) => !loud(e))) {
      const a = at(edge.from);
      const b = at(edge.to);
      [edge.leaves, edge.arrives] = plainSides(a, b);
      for (const [name, where, other] of [[edge.from, edge.leaves, b], [edge.to, edge.arrives, a]]) {
        const key = `${name}\n${where}`;
        const flat = where === "top" || where === "bottom";
        const far = flat ? other.x + other.w / 2 : other.y + other.h / 2;
        sides.set(key, [...(sides.get(key) || []), { edge, name, far, start: name === edge.from }]);
      }
    }
    for (const [key, ends] of sides) {
      const where = key.split("\n")[1];
      ends.sort((p, q) => p.far - q.far || (edgeKey(p.edge.from, p.edge.to) < edgeKey(q.edge.from, q.edge.to) ? -1 : 1));
      ends.forEach((end, i) => {
        const point = onSide(at(end.name), where, 0.16 + (0.68 * (i + 1)) / (ends.length + 1));
        if (end.start) end.edge.p0 = point;
        else end.edge.p1 = point;
      });
    }
  })();
  function curve(edge) {
    const [x0, y0] = edge.p0;
    const [x1, y1] = edge.p1;
    const at = bezier(edge.p0, edge.leaves, edge.p1, edge.arrives);
    const [ax, ay] = at(1 / 3);
    const [bx, by] = at(2 / 3);
    // the two inner control points, back from two points on the curve
    const c0 = [(-5 * x0 + 18 * ax - 9 * bx + 2 * x1) / 6, (-5 * y0 + 18 * ay - 9 * by + 2 * y1) / 6];
    const c1 = [(2 * x0 - 9 * ax + 18 * bx - 5 * x1) / 6, (2 * y0 - 9 * ay + 18 * by - 5 * y1) / 6];
    // the sign of a line that does not fit stands on it where no tile hides it
    const clear = [...SAMPLES].sort((p, q) => Math.abs(p - 0.5) - Math.abs(q - 0.5) || p - q).find((t) => !behind(at(t), edge));
    const [vx, vy] = OUTWARD[edge.arrives];
    const tip = `M${x1 + vx * 7 - vy * 3.5},${y1 + vy * 7 + vx * 3.5} L${x1},${y1} L${x1 + vx * 7 + vy * 3.5},${y1 + vy * 7 - vx * 3.5}`;
    const round = (pair) => pair.map((v) => Math.round(v * 10) / 10);
    return { d: `M${round(edge.p0)} C${round(c0)} ${round(c1)} ${round(edge.p1)}`, mid: at(clear || 0.5), tip };
  }

  // ---------- drawing ----------

  const stage = document.getElementById("stage");
  const side = document.getElementById("side");
  const top = document.getElementById("top");
  const marks = []; // {node, parts: Set, edges: Set, kind, key}: what a selection lights
  let chosen = null; // {kind, key}

  function tile(name) {
    const p = part.get(name);
    const b = box.get(name);
    const wrong = misfitsOf(name).length;
    const over = past(name);
    const text = notes(name);
    const lead = purposeShown ? purposeOf(p) : "";
    const said = [
      p.outside ? `${name}, outside the app` : `${name}, ${text[0]}`,
      groupOf.has(name) ? (over ? `breaks the rule of ${groupOf.get(name).name}` : `keeps the rule of ${groupOf.get(name).name}`) : "",
      wrong ? `${count(wrong, "thing")} in it ${wrong === 1 ? "does" : "do"} not fit yet` : "",
      newPart(name) ? "not agreed yet" : "",
    ];
    const g = svg(
      "g",
      {
        class: `tile${p.outside ? " outside" : ""}${wrong || over ? " wrong" : ""}`,
        "data-part": name,
        tabindex: 0,
        role: "button",
        "aria-label": said.filter(Boolean).join(", "),
        transform: `translate(${b.x},${b.y})`,
        onclick: (event) => (event.stopPropagation(), choose("part", name)),
        onmouseenter: () => (point(name, true), hint(name, true)),
        onmouseleave: () => (point(name, false), hint(name, false)),
        onfocus: () => hint(name, true),
        onblur: () => hint(name, false),
        onkeydown: (event) => {
          if (event.key !== "Enter" && event.key !== " ") return;
          event.preventDefault();
          choose("part", name);
        },
      },
      svg("title", { text: p.purpose || name }),
      svg("rect", { class: "face", width: b.w, height: b.h, rx: p.outside ? b.h / 2 : 5 }),
      svg("text", { class: "name", x: p.outside ? 16 : 10, y: 19, text: shortName(name) }),
      lead ? svg("text", { class: "note purpose", x: p.outside ? 16 : 10, y: 34, text: cut(lead, Math.floor((b.w - 16 - (p.outside ? 12 : 0)) / SMALL)) }) : null,
      text.map((line, i) =>
        svg("text", { class: "note", x: p.outside ? 16 : 10, y: 34 + 14 * (i + (lead ? 1 : 0)), text: cut(line, Math.floor((b.w - 16) / SMALL)) }),
      ),
    );
    const sign = (words, kind) => g.append(svg("text", { class: `sign ${kind}`, x: b.w - 9, y: 19, "text-anchor": "end", text: words }));
    if (wrong) sign(`✗ ${wrong}`, "bad");
    else if (over) sign("✗", "bad");
    else if (groupOf.has(name)) sign("✓", "good");
    if (over) g.append(svg("text", { class: "note bad", x: 10, y: 34 + 14 * (text.length + (lead ? 1 : 0)), text: `${count(over, "name")} past the rule` }));
    marks.push({ node: g, kind: "tile", key: name });
    return g;
  }

  function band(frame) {
    const g = frame.group;
    const lines = g.members.reduce((sum, name) => sum + (part.get(name).lines || 0), 0);
    const room = Math.floor((frame.w - 2 * PAD) / SMALL);
    const all = kept(g) === g.members.length;
    return svg(
      "g",
      { class: "band" },
      svg("rect", { class: "rule", x: frame.x, y: frame.y, width: frame.w, height: frame.h, rx: 10 }),
      svg(
        "text",
        { class: "name", x: frame.x + PAD, y: frame.y + 20 },
        `members of ${g.name}`,
        svg("tspan", { class: "note", dx: 10, text: `${count(g.members.length, "part")} · ${percent(total ? lines / total : 0)} of the app` }),
      ),
      svg("text", { class: `sign ${all ? "good" : "bad"}`, x: frame.x + frame.w - PAD, y: frame.y + 20, "text-anchor": "end", text: `${all ? "✓" : "✗"} ${kept(g)} of ${g.members.length} keep the rule` }),
      svg("text", { class: "note", x: frame.x + PAD, y: frame.y + 36, text: cut(ruleWords(g), room) }),
      frame.well && [
        svg("rect", { class: "well", x: frame.well.x, y: frame.well.y, width: frame.well.w, height: frame.well.h, rx: 7 }),
        svg("text", { class: "note", x: frame.well.x + 10, y: frame.well.y + 17, text: "what the rule lets each member use" }),
      ],
    );
  }

  // what a line says, in words
  function lineWords(edge) {
    const to = bandBox.has(edge.to) ? `the members of ${edge.to.slice(0, -2)}` : edge.to;
    if (edge.runs) return `${edge.from} runs ${to}`;
    if (edge.misfit && edge.misfit.writes) return `${edge.from} also writes ${edge.misfit.writes}`;
    return `${edge.from} ${edge.kind === "may" || edge.kind === "out" ? "may use" : "uses"} ${to}`;
  }
  function line(edge) {
    const shape = curve(edge);
    const words = lineWords(edge);
    const g = svg("g", { class: `line ${edge.kind}${edge.runs ? " runs" : ""}` }, svg("title", { text: words }), svg("path", { class: "run", d: shape.d }), svg("path", { class: "tip", d: shape.tip }));
    edge.mid = shape.mid;
    marks.push({ node: g, kind: "line", key: edge });
    return g;
  }

  // the sign on a line that does not fit: over the tiles, and a way to choose its entry
  function knot(edge) {
    const [x, y] = edge.mid;
    const g = svg("g", { class: `line ${edge.kind} knotted` }, svg("circle", { class: "knot", cx: x, cy: y, r: 7.5 }), svg("text", { class: "cross", x, y: y + 3.6, "text-anchor": "middle", text: "✗" }));
    if (edge.misfit) g.addEventListener("click", (event) => (event.stopPropagation(), choose("misfit", edge.misfit.index + 1)));
    marks.push({ node: g, kind: "line", key: edge });
    return g;
  }

  const flags = svg("g", { class: "flags" });
  const hints = svg("g", { class: "hints", "aria-hidden": "true" });
  // what a part is for, under its tile while it is pointed at or focused
  function hint(name, on) {
    hints.replaceChildren();
    const words = purposeOf(part.get(name));
    if (!on || purposeShown || !words) return;
    const b = box.get(name);
    const text = cut(words, 90);
    const w = text.length * SMALL + 16;
    const x = Math.max(4, Math.min(b.x, sheet.w - w - 4));
    hints.append(svg("rect", { class: "hint", x, y: b.y + b.h + 4, width: w, height: 20, rx: 4 }), svg("text", { class: "hinttext", x: x + 8, y: b.y + b.h + 18, text }));
  }
  function picture() {
    const { app } = sheet;
    const drawing = svg(
      "svg",
      { class: many ? "many" : "", viewBox: `0 0 ${sheet.w} ${sheet.h}`, style: `width:min(100%, ${Math.round(sheet.w * Math.min(1.3, Math.max(1, 700 / sheet.h)))}px);min-width:${Math.min(sheet.w, 760)}px`, role: "group", "aria-label": `The parts of ${data.project} and what does not fit` },
      svg("rect", { class: "app", x: app.x, y: app.y, width: app.w, height: app.h, rx: 14 }),
      svg("text", { class: "note", x: app.x + 14, y: app.y + 20, text: `the app: ${count(code.length, "part")}, ${count(total, "line")}` }),
      frames.map(band),
      svg("g", {}, edges.filter((e) => !loud(e)).map(line)),
      svg("g", {}, edges.filter(loud).map(line)),
      svg("g", {}, [...part.keys()].filter((n) => box.has(n)).map(tile)),
      svg("g", {}, edges.filter(loud).map(knot)),
      flags,
      hints,
    );
    drawing.addEventListener("click", () => choose(null));
    return drawing;
  }

  // ---------- the lists ----------

  // A list a person walks with Tab or the arrow keys; Enter or Space picks, again unpicks.
  function listing(kind, entries, render) {
    const ul = el("ul", { class: "pick" });
    entries.forEach((entry, i) => {
      const key = entry.key !== undefined ? entry.key : i + 1;
      const button = el("button", { type: "button", "aria-pressed": "false", onclick: () => choose(kind, key) }, render(entry, i));
      button.addEventListener("keydown", (event) => {
        const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
        if (!step) return;
        event.preventDefault();
        const all = [...side.querySelectorAll("ul.pick > li > button")];
        const next = all[all.indexOf(button) + step];
        if (next) next.focus();
      });
      const more = el("div", { class: "more", hidden: true });
      ul.append(el("li", {}, button, more));
      marks.push({ node: button, kind, key, more, entry });
    });
    return ul;
  }
  const names = (parts) => parts.map((name, i) => [i ? ", " : "", el("b", { class: "mono", text: name })]);
  const section = (title, tally, ...body) =>
    el("section", {}, el("h2", {}, title, tally !== null ? el("span", { class: "tally", text: ` ${tally}` }) : null), body);

  function misfitRow(m) {
    const inParts = m.where && m.where.endsWith("/*") && m.parts.length ? [" in ", names(m.parts.map(shortName))] : null;
    return [
      el("span", { class: "what" }, el("span", { class: "x", "aria-hidden": "true", text: "✗ " }), m.where ? [el("b", { class: "mono", text: m.where }), " "] : null, m.text, inParts, newMisfit(m) ? el("span", { class: "tag", text: " + not agreed yet" }) : null),
      el("span", { class: "why", text: m.why || "" }),
      list(m.files).length ? el("span", { class: "where mono", text: m.files.join(", ") }) : null,
    ];
  }

  // What the tool says beyond the misfits: each list of the overview under its heading,
  // an item as the lines the tool prints, and only when there is one.
  const SAID = {
    tighten: "Can be tightened",
    rules: "Could be a rule",
    seen: "Seen, not something the bones can hold",
    missing_seams: "Missing seam",
  };
  const saidOf = { tighten: list(data.tighten), rules: list(data.rules), seen: list(data.seen), missing_seams: list(data.missing_seams) };
  function extra(kind) {
    const entries = saidOf[kind];
    if (!entries.length) return null;
    // the tool sets the lines of an item in columns under the name of its set of parts
    const row = (entry) => {
      const [first, ...rest] = entry.text.map((line) => line.trim());
      const head = entry.set && first.startsWith(entry.set) ? [el("b", { class: "mono", text: entry.set }), first.slice(entry.set.length)] : first;
      return [el("span", { class: "what" }, head), rest.map((line) => el("span", { class: "why", text: line }))];
    };
    return section(SAID[kind], entries.length, listing(kind, entries, row));
  }

  const built = list(data.uses);
  const worth = list(data.worth);
  function useRow(use) {
    return [
      el("span", { class: "what" }, el("b", { class: "mono", text: use.name }), use.later ? el("span", { class: "tag", text: " later" }) : null),
      el("span", { class: "why", text: use.story || use.trigger || "" }),
    ];
  }
  function useMore(use) {
    const into = list(use.enters);
    const row = (label, ...body) => el("p", {}, el("span", { class: "label", text: label }), " ", body);
    return [
      use.trigger ? row("Started by", use.trigger) : null,
      list(use.steps).length ? el("ol", {}, use.steps.map((step) => el("li", { text: step }))) : null,
      into.length ? row("Enters the code in", names(into)) : null,
      list(use.through).length ? row("Through", names(use.through)) : null,
      row("Reaches", use.later ? "nothing yet: it is planned, not built" : `${list(use.served_by).length} of ${part.size} parts`),
      list(use.stores).length ? row("Stores", names(use.stores)) : null,
      use.test ? row("Test", el("span", { class: "mono", text: use.test }), use.test_exists === false ? " (not written yet)" : "") : null,
    ];
  }

  // a part was in the bones then by its own entry, or as a member of a part that had a rule then
  const thereThen = (held, name) => name in held.parts || Boolean(groupOf.has(name) && held.parts[groupOf.get(name).name]);
  function steps() {
    if (agreed.length < 2) return null;
    const most = Math.max(1, ...agreed.map((held) => held.misfits.length));
    const strip = el("div", { class: "steps", role: "group", "aria-label": "Agreed changes, oldest first" });
    agreed.forEach((held, i) => {
      const button = el(
        "button",
        { type: "button", "aria-pressed": "false", title: held.label, "aria-label": `Agreed change ${i + 1} of ${agreed.length}: ${held.label}. Does not fit: ${held.misfits.length}`, onclick: () => choose("agreed", held.commit) },
        el("span", { class: "n", text: held.misfits.length }),
        el("span", { class: "bar", style: `height:${4 + (30 * held.misfits.length) / most}px` }),
      );
      button.addEventListener("keydown", (event) => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
        const next = step && strip.children[i + step];
        if (next) next.focus(), next.click();
      });
      strip.append(button);
      marks.push({ node: button, kind: "agreed", key: held.commit, entry: held });
    });
    const skipped = list(data.agreements).length - agreed.length;
    return section(
      "Does not fit, at each agreed change",
      null,
      strip,
      el("p", { class: "quiet", text: `Oldest on the left. ${skipped ? `${count(skipped, "earlier change")} hold bones in an older language and are left out. ` : ""}Choose one to see what was not there yet.` }),
      el("div", { class: "more", id: "then", hidden: true }),
    );
  }
  function thenWords(held) {
    const now = new Set(misfits.map((m) => `${m.kind}: ${m.about}`));
    const gone = held.misfits.filter((m) => !now.has(m));
    const since = [...now].filter((m) => !held.misfits.includes(m));
    const absent = [...part.keys()].filter((name) => !thereThen(held, name));
    const row = (label, items) => (items.length ? el("p", {}, el("span", { class: "label", text: label }), " ", items.join("; ")) : null);
    return [
      el("p", {}, el("b", { text: held.label }), " ", el("span", { class: "mono quiet", text: held.commit })),
      el("p", { text: `Does not fit then: ${held.misfits.length}. Now: ${misfits.length}.` }),
      row("Gone since:", gone),
      row("Accepted since:", since),
      row("Not in the bones then:", absent),
      el("p", { class: "quiet" }, "The whole picture as it was: ", el("code", { text: `seamful view --at ${held.commit}` })),
    ];
  }

  // ---------- a part's card ----------

  function card(name) {
    const p = part.get(name);
    const g = groupOf.get(name);
    const rule = groups.find((group) => group.name === name);
    const jump = (kind, key, words) => el("button", { type: "button", class: words ? "ref" : "ref mono", onclick: () => choose(kind, key), text: words || key });
    const refs = (items, kind) => (items.length ? items.map((n, i) => [i ? " " : "", part.has(n) || kind === "use" ? jump(kind || "part", n) : el("span", { class: "mono", text: n })]) : "nothing");
    const row = (label, ...body) => el("div", { class: "row" }, el("dt", { text: label }), el("dd", {}, body));
    const own = g ? list(p.uses).filter((n) => !g.uses.includes(n)) : list(p.uses);
    const wrong = [...new Set(edges.filter((e) => loud(e) && e.from === name).map((e) => e.to))];
    const keeps = list(data.data).filter((d) => d.owner === name);
    const offered = list(p.symbols).map((s) => s.name);
    const seam = wellOf.get(name);
    const fits = misfitsOf(name);
    return el(
      "section",
      { class: "card", "data-part": name, "aria-label": `The part ${name}` },
      el("button", { type: "button", class: "close", "aria-label": "Close this card", onclick: () => choose(null), text: "×" }),
      el("h2", { class: "mono", text: name }),
      el("p", { class: "quiet" }, p.outside ? "A service outside the app: what is said of it is not checked." : [`${count(p.lines, "line")}, ${percent(share(p))} of the app`, p.path ? [", in ", el("span", { class: "mono", text: p.path })] : "", "."], g ? [" A member of ", jump("part", g.name), "."] : ""),
      el("p", { text: p.purpose || (p.declared === false ? "In the code, and not in the bones." : "No purpose written yet.") }),
      fits.length ? el("div", { class: "unfit" }, el("h3", { text: `Does not fit yet: ${fits.length}` }), el("ul", {}, fits.map((m) => el("li", {}, jump("misfit", m.index + 1, m.parts.length > 1 || m.where !== name ? `${m.where} ${m.text}` : m.text), el("span", { class: "why", text: m.why || "" }))))) : el("p", { class: "fit", text: p.outside ? "" : "✓ Nothing in it is accepted as not fitting." }),
      el(
        "dl",
        {},
        rule ? row("Rule for its members", ruleWords(rule), ". ", `${kept(rule)} of ${rule.members.length} keep it.`) : null,
        rule ? row("Members", refs(rule.members)) : null,
        g ? row("May use, by the rule", refs(g.uses)) : null,
        g ? (own.length ? row("Its own entry adds", refs(own)) : null) : row(p.outside ? "Calls" : "May use", refs(own)),
        wrong.length ? row("Uses, and may not", refs(wrong)) : null,
        row(p.outside ? "Called by" : "Used by", refs(list(p.used_by))),
        keeps.length ? row("Keeps", keeps.map((d) => el("p", {}, el("b", { class: "mono", text: d.name }), `: ${d.stored_in}`, list(d.also_written_by).length ? [" Also written by ", names(d.also_written_by), "."] : ""))) : null,
        p.outside ? null : row("Offers", offered.length ? [`${count(p.exports, "name")}: `, el("span", { class: "mono", text: cut(offered.join(", "), 260) })] : p.run ? "nothing: it is run, not imported" : "nothing"),
        seam ? row("As a seam", `${usedByMembers(name, seam)} of ${count(seam.members.length, "member")} of ${seam.name} use it today.`) : null,
        list(p.part_of).length ? row("Serves", refs(p.part_of, "use")) : null,
        list(p.started_by).length ? row("Started by", p.started_by.join(", ")) : null,
        list(p.built_with).length ? row("Built with", p.built_with.join(", ")) : null,
      ),
    );
  }

  // ---------- choosing ----------

  // What a choice lights in the picture: parts, lines, and words set beside parts.
  function lit(kind, key) {
    const parts = new Set();
    const lines = new Set();
    const words = new Map();
    const say = (name, text) => words.set(name, [...(words.get(name) || []), text]);
    if (kind === "misfit") {
      const m = misfits[key - 1];
      [...m.parts, ...m.also].forEach((n) => parts.add(n));
      edges.filter((e) => e.misfit === m).forEach((e) => lines.add(e));
      if (m.where.endsWith("/*")) for (const [name, taken] of Object.entries(m.by)) say(name, `takes ${count(taken.length, "name")}`);
      if (m.writes) for (const [writer] of m.lines) say(writer, `also writes ${m.writes}`);
      if (m.use) lit("use", m.use).parts.forEach((n) => parts.add(n));
    } else if (kind === "part") {
      parts.add(key);
      for (const e of edges) if (e.from === key || e.to === key) lines.add(e), parts.add(e.from), parts.add(e.to);
      for (const e of edges) if (e.from === key && e.misfit && e.misfit.writes) say(key, `also writes ${e.misfit.writes}`);
      const g = groups.find((group) => group.name === key) || groupOf.get(key);
      if (g) [...g.uses, ...(g.name === key ? g.members : [])].forEach((n) => parts.add(n));
    } else if (kind === "use") {
      const use = built.find((u) => u.name === key);
      list(use.served_by).concat(list(use.through), list(use.enters)).forEach((n) => parts.add(n));
      for (const n of list(use.enters)) say(n, "enters here");
      for (const kept of list(use.stores)) if (keeperOf.has(kept)) say(keeperOf.get(kept), `stores ${kept}`), parts.add(keeperOf.get(kept));
      for (const e of edges) if (parts.has(e.from) && parts.has(e.to)) lines.add(e);
    } else if (kind === "agreed") {
      const held = agreed.find((h) => h.commit === key);
      for (const name of part.keys()) if (thereThen(held, name)) parts.add(name);
      for (const e of edges) if (parts.has(e.from) && parts.has(e.to)) lines.add(e);
    } else {
      // an item names parts, a set of them (`plugins/*`), or the parts a set takes names from
      const item = saidOf[kind][key - 1];
      [...list(item.parts), ...(item.set ? named(item.set) : []), ...list(item.uses), ...list(item.used_by)].forEach((n) => part.has(n) && parts.add(n));
      for (const target of list(item.targets)) {
        if (!part.has(target.part)) continue;
        parts.add(target.part);
        say(target.part, `${count(target.names.length, "name")} taken by ${target.members}`);
      }
      for (const e of edges) if (parts.has(e.from) && parts.has(e.to)) lines.add(e);
    }
    return { parts, lines, words };
  }
  const FOUND = {
    misfit: (key) => misfits[key - 1],
    part: (key) => box.has(key),
    use: (key) => built.some((u) => u.name === key),
    agreed: (key) => agreed.some((h) => h.commit === key),
  };
  const exists = (kind, key) => (FOUND[kind] ? FOUND[kind](key) : saidOf[kind] && saidOf[kind][key - 1]);
  // pointing at a part shows its lines, which matters where the quiet ones are not drawn
  function point(name, on) {
    for (const mark of marks) if (mark.kind === "line" && (mark.key.from === name || mark.key.to === name)) mark.node.classList.toggle("pointed", on);
  }

  function choose(kind, key, quiet) {
    const same = chosen && chosen.kind === kind && String(chosen.key) === String(key);
    chosen = kind && !same && exists(kind, key) ? { kind, key } : null;
    const now = chosen ? lit(chosen.kind, chosen.key) : null;
    const root = stage.querySelector("svg");
    if (root) root.setAttribute("class", `${many ? "many " : ""}${chosen ? `chosen by-${chosen.kind}` : ""}`);
    flags.replaceChildren();
    for (const mark of marks) {
      if (mark.kind === "tile") mark.node.classList.toggle("on", Boolean(now && now.parts.has(mark.key)));
      else if (mark.kind === "line") mark.node.classList.toggle("on", Boolean(now && now.lines.has(mark.key)));
      else {
        const on = Boolean(chosen && chosen.kind === mark.kind && String(chosen.key) === String(mark.key));
        mark.node.setAttribute("aria-pressed", String(on));
        // an entry about the chosen part is marked too, so the list and the picture agree
        const near = chosen && chosen.kind === "part" && mark.kind === "misfit" && mark.entry.parts.includes(chosen.key);
        mark.node.classList.toggle("near", Boolean(near));
        if (mark.more) {
          mark.more.hidden = !(on && mark.kind === "use");
          mark.more.replaceChildren(...(on && mark.kind === "use" ? useMore(mark.entry).filter(Boolean) : []));
        }
        if (on) (mark.more ? mark.node.parentNode : mark.node).scrollIntoView({ block: "nearest" });
      }
    }
    if (now) {
      for (const [name, texts] of now.words) {
        const b = box.get(name);
        if (!b) continue;
        const words = texts.join(" · ");
        const w = words.length * SMALL + 14;
        flags.append(svg("rect", { class: "flag", x: b.x + 6, y: b.y - 13, width: w + 8, height: 18, rx: 9 }), svg("text", { class: "flagtext", x: b.x + 14, y: b.y, text: words }));
      }
    }
    const then = document.getElementById("then");
    if (then) {
      const held = chosen && chosen.kind === "agreed" && agreed.find((h) => h.commit === chosen.key);
      then.hidden = !held;
      then.replaceChildren(...(held ? thenWords(held).filter(Boolean) : []));
      if (held) then.scrollIntoView({ block: "nearest" });
    }
    const holder = document.getElementById("card");
    const back = holder.contains(document.activeElement) && holder.firstChild && !(chosen && chosen.kind === "part");
    const from = back ? marks.find((mark) => mark.kind === "tile" && mark.key === holder.firstChild.dataset.part) : null;
    holder.replaceChildren(...(chosen && chosen.kind === "part" ? [card(chosen.key)] : []));
    if (from) from.node.focus();
    const hash = chosen ? `#${chosen.kind}=${encodeURIComponent(chosen.key)}` : " ";
    if (!quiet) history.replaceState(null, "", hash === " " ? location.pathname + location.search : hash);
  }
  function fromHash() {
    const found = /^#(\w+)=(.+)$/.exec(location.hash);
    if (!found) return;
    const key = decodeURIComponent(found[2]);
    chosen = null;
    choose(found[1], /^\d+$/.test(key) && found[1] !== "part" && found[1] !== "use" && found[1] !== "agreed" ? Number(key) : key, true);
  }

  // ---------- the page ----------

  function summary() {
    const said = [];
    const sentence = (good, ...words) => said.push(el("p", { class: good ? "good" : "bad" }, el("span", { class: "sign", "aria-hidden": "true", text: good ? "✓ " : "✗ " }), words));
    const failing = list(data.findings).filter((f) => f.severity === "fail").length;
    const first = data.trend && data.trend.misfits ? ` (${data.trend.misfits[0]} at the first agree)` : "";
    if (misfits.length) sentence(false, el("b", { text: `Does not fit yet: ${misfits.length}` }), `${first}. ${fitting} of ${code.length} parts fit the cutter.`);
    else if (failing) sentence(false, el("b", { text: `${count(failing, "thing")} ${failing === 1 ? "fails" : "fail"}` }), "; nothing is accepted as not fitting.");
    else sentence(true, el("b", { text: `Everything fits the cutter: ${count(code.length, "part")}.` }));
    if (breaks.length) sentence(false, el("b", { text: `${count(breaks.length, "use")} the bones neither allow nor accept.` }));
    for (const g of groups) sentence(kept(g) === g.members.length, el("b", { class: "mono", text: g.name }), `: ${kept(g)} of ${count(g.members.length, "member")} keep the rule.`);
    const freshParts = [...part.keys()].filter(newPart).length;
    const freshFits = misfits.filter(newMisfit).length;
    const fresh = [freshParts && count(freshParts, "part"), freshFits && `${count(freshFits, "entry", "entries")} of what does not fit`].filter(Boolean);
    if (fresh.length) said.push(el("p", {}, el("b", { text: "+ Not agreed yet: " }), `${fresh.join(", ")}.`));
    const moved = list(data.shapes).filter((shape) => shape.state === "changed");
    if (moved.length) said.push(el("p", {}, "The code differs from the agreed shape: ", moved.map((shape) => `${shape.file.split("/").pop()} (${count(list(shape.changes).length, "line")})`).join(", "), "."));
    if (saidOf.tighten.length) said.push(el("p", {}, `Can be tightened, no yes needed: ${saidOf.tighten.length}.`));
    if (worth.length) said.push(el("p", {}, `Worth a look: ${worth.length}.`));
    return el("div", { class: "said" }, said);
  }

  function legend() {
    // the mark it shows is the largest on a tile in the picture
    const most = Math.max(0, ...[...box.keys()].map((name) => misfitsOf(name).length));
    const sample = (kind, words) => el("span", { class: "key" }, svg("svg", { width: 34, height: 12, "aria-hidden": "true" }, svg("g", { class: `line ${kind}` }, svg("path", { class: "run", d: "M1,6 L33,6" }), loud({ kind }) ? [svg("circle", { class: "knot", cx: 17, cy: 6, r: 5.5 })] : [])), words);
    return el(
      "p",
      { class: "legend" },
      sample("may", "may use"),
      edges.some((e) => e.kind === "misfit" && !e.misfit.writes) ? sample("misfit", "uses, and does not fit yet") : null,
      edges.some((e) => e.kind === "misfit" && e.misfit.writes) ? sample("misfit", "also writes data another part keeps") : null,
      breaks.length ? sample("breaks", "uses, neither allowed nor accepted") : null,
      list(data.outside).length ? sample("out", "to or from outside the app: said, not checked") : null,
      most ? el("span", { class: "key" }, el("b", { class: "x", text: `✗ ${most}` }), "on a part: that many things in it do not fit yet") : null,
      groups.length ? el("span", { class: "key" }, el("b", { class: "ok", text: "✓" }), "a member that keeps its rule") : null,
      el("span", { class: "key", text: "A part's size follows its lines of code." }),
      groups.length ? el("span", { class: "key", text: "A member that keeps its rule has no lines drawn." }) : null,
      many ? el("span", { class: "key", text: `More than ${MANY} parts: a "may use" line is drawn only for what you choose or point at.` }) : null,
    );
  }

  if (data.ref) top.append(el("p", { class: "notice", text: `As it stood at ${data.ref}. Nothing here is checked against the code of today.` }));
  if (data.error) top.append(el("p", { class: "notice bad", text: data.error }));
  top.append(summary());
  if (!box.size) {
    stage.append(el("p", { class: "quiet", text: "No parts yet. Declare the first one in .seamful/bones.toml." }));
  } else {
    stage.append(picture(), legend());
  }
  const fails = list(data.findings).filter((f) => f.severity === "fail");
  // more than this many, and the list of what is worth a look starts closed
  const LONG = 5;
  function worthALook() {
    if (!worth.length) return null;
    const items = el("ul", { class: "plain worth" }, worth.map((text) => el("li", { text })));
    if (worth.length <= LONG) return section("Worth a look", worth.length, items);
    return el("section", {}, el("details", {}, el("summary", {}, el("h2", {}, "Worth a look", el("span", { class: "tally", text: ` ${worth.length}` }))), items));
  }
  fill(side, {}, [
    el("div", { id: "card", "aria-live": "polite" }),
    fails.length ? section("Fails the check", fails.length, el("ul", { class: "plain" }, fails.map((f) => el("li", { text: f.message })))) : null,
    section("Does not fit yet", misfits.length, misfits.length ? listing("misfit", misfits, misfitRow) : el("p", { class: "quiet", text: fails.length ? "Nothing is accepted as not fitting." : "Nothing. Every part fits the cutter." })),
    Object.keys(SAID).map(extra),
    worthALook(),
    section("Use cases", built.length, built.length ? listing("use", built.map((u) => ({ ...u, key: u.name })), useRow) : el("p", { class: "quiet", text: "None yet." })),
    steps(),
  ]);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && chosen) choose(null);
  });
  window.addEventListener("hashchange", fromHash);
  fromHash();
})();
