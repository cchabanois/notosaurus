// What every family's preamble shares: written once, here; inlined where a preamble imports it
// (typst_families._family), each figure compiled alone, and imported as it is when a family's
// .typ is compiled whole (by the tests, in an editor).

// Icons: icon("factory"), a pictogram named by an English word (the notosaurus-icons package,
// tools/icons.py), in every family
#import "@preview/notosaurus-icons:0.3.1": icon

// Numbers written as the figure's language writes them: its decimal separator, set by
// figures_typst.source from the AI's `#set text(lang: …)` (a point when none is said)
#let decimal-separator = "."
// A number as the figure's language writes it: rounded to `digits` decimals and written with as
// few as it needs, or with all of them when `zeros` (a measure's 3,0); its decimal separator, a
// true minus sign, its thousands apart from 10 000 on (a narrow space, as school writes them)
#let written-number(x, digits: 6, zeros: false) = {
  let r = calc.round(float(x), digits: digits)
  let whole = calc.trunc(calc.abs(r))
  let unit = calc.pow(10, digits)
  let part = int(calc.round((calc.abs(r) - whole) * unit))
  if part >= unit { (whole, part) = (whole + 1, 0) }
  let tail = str(part)
  tail = "0" * (digits - tail.len()) + tail
  if not zeros { tail = tail.trim("0", at: end) }
  let w = str(int(whole))
  if w.len() > 4 {
    let n = w.len()
    w = range(n).map(i => (if i > 0 and calc.rem(n - i, 3) == 0 { "\u{202F}" } else { "" }) + w.at(i)).join()
  }
  let s = if tail == "" { w } else { w + decimal-separator + tail }
  if r < 0 and (whole > 0 or part > 0) { "−" + s } else { s }
}
// A graduation's round steps from `low` to `high`, in order: 1, 2, 2.5 and 5 times a power of
// ten, as large or as small as the values need (a city's inhabitants, a probability)
#let round-steps(low, high) = {
  let e = calc.floor(calc.log(low, base: 10))
  let steps = ()
  while e <= calc.ceil(calc.log(high, base: 10)) {
    for b in (1, 2, 2.5, 5) {
      let s = if e >= 0 { b * calc.pow(10, e) } else { calc.round(b / calc.pow(10, -e), digits: 1 - e) }
      if s >= low * (1 - 1e-9) and s <= high * (1 + 1e-9) { steps.push(if calc.fract(s) == 0 { int(s) } else { s }) }
    }
    e += 1
  }
  steps
}
// The smallest round step giving at most `most` steps over `span`
#let round-step(span, most) = if span <= 0 { 1 } else { round-steps(span / most, 10 * span / most).first() }

// Vectors: points and directions as their coordinates, (x, y), or (x, y, z) in a solid
#let _add(a, b) = a.zip(b).map(((x, y)) => x + y)
#let _sub(a, b) = a.zip(b).map(((x, y)) => x - y)
#let _mul(a, k) = a.map(x => x * k)
#let _dot(a, b) = a.zip(b).map(((x, y)) => x * y).sum()
#let _len(a) = calc.sqrt(_dot(a, a))
#let _unit(a) = { let n = _len(a); if n < 1e-9 { a.map(_ => 0) } else { _mul(a, 1 / n) } }
// in the plane: the way at angle t, a vector's angle, the point at distance d from p at angle a
#let _dir(t) = (calc.cos(t), calc.sin(t))
#let _angle(v) = calc.atan2(v.at(0), v.at(1))
#let _off(p, a, d) = (p.at(0) + d * calc.cos(a), p.at(1) + d * calc.sin(a))
// How far a point is from a segment
#let _gap(p, a, b) = {
  let (ab, ap) = (_sub(b, a), _sub(p, a))
  let t = calc.clamp(_dot(ap, ab) / calc.max(_dot(ab, ab), 1e-9), 0, 1)
  let d = _sub(p, a.zip(ab).map(((x, y)) => x + t * y))
  calc.sqrt(_dot(d, d))
}

// A curve through points, computed: monotone cubic interpolation (Fritsch–Carlson's condition),
// through each point exactly, rising or falling between two of them without a bump of its own.
// xs increasing, two at least. Its slope at each point: level at a turn (or beside a flat
// stretch), else a weighted harmonic mean of the slopes on its two sides (no overshoot, points
// unevenly apart too); at its ends, three points' estimate, kept on its side and not too steep
#let _monotone-slopes(xs, ys) = {
  let n = xs.len()
  let h = range(n - 1).map(k => xs.at(k + 1) - xs.at(k))
  let d = range(n - 1).map(k => (ys.at(k + 1) - ys.at(k)) / h.at(k))
  if n == 2 { return (d.at(0), d.at(0)) }
  let sign(v) = if v > 0 { 1 } else if v < 0 { -1 } else { 0 }
  let end(h0, h1, d0, d1) = {
    let m = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
    if sign(m) != sign(d0) { 0 } else if sign(d0) != sign(d1) and calc.abs(m) > 3 * calc.abs(d0) { 3 * d0 } else { m }
  }
  let inner = range(1, n - 1).map(k => {
    let (d0, d1, h0, h1) = (d.at(k - 1), d.at(k), h.at(k - 1), h.at(k))
    if d0 * d1 <= 0 { 0 } else { 3 * (h0 + h1) / ((2 * h1 + h0) / d0 + (h1 + 2 * h0) / d1) }
  })
  (end(h.at(0), h.at(1), d.at(0), d.at(1)),) + inner + (end(h.at(n - 2), h.at(n - 3), d.at(n - 2), d.at(n - 3)),)
}
// The curve through the points with these slopes (m), at t (0 to 1) of its stretch k
#let _cubic(xs, ys, m, k, t) = {
  let h = xs.at(k + 1) - xs.at(k)
  let (t2, t3) = (t * t, t * t * t)
  (2 * t3 - 3 * t2 + 1) * ys.at(k) + (t3 - 2 * t2 + t) * h * m.at(k) + (-2 * t3 + 3 * t2) * ys.at(k + 1) + (t3 - t2) * h * m.at(k + 1)
}

// Names placed clear of what is drawn, the same way in every family. A name is a box: its
// centre c and half sizes hw, hh (`_label-box`), in the canvas's units. What it must stay
// clear of, each an obstacle: (point: q), (segment: (a, b)), (circle: (o, r): its stroke
// only), (box: a box: a name already placed); each with its own `margin` when it needs more
// room than the others (a point's name kept off another point). `_place-label` takes the
// spots a family tries, in the order it prefers them, and keeps the first as far as its
// margin from every obstacle; none is: the one farthest from them. Never a name placed by eye.
#let _label-box(c, hw, hh) = (c: c, hw: hw, hh: hh)
// a rectangle (x0, y0, x1, y1) as a box, and back
#let _as-box(r) = _label-box(((r.at(0) + r.at(2)) / 2, (r.at(1) + r.at(3)) / 2), (r.at(2) - r.at(0)) / 2, (r.at(3) - r.at(1)) / 2)
#let _as-rect(b) = (b.c.at(0) - b.hw, b.c.at(1) - b.hh, b.c.at(0) + b.hw, b.c.at(1) + b.hh)
// the box set beside p on the side at angle a, its nearest edge d from p
#let _box-beside(p, a, d, hw, hh) = {
  let (cs, sn) = (calc.cos(a), calc.sin(a))
  let k = calc.min(if calc.abs(cs) > 1e-6 { hw / calc.abs(cs) } else { 1e9 }, if calc.abs(sn) > 1e-6 {
    hh / calc.abs(sn)
  } else { 1e9 })
  _label-box(_off(p, a, d + k), hw, hh)
}
// Gaps measured as a text needs them: a box grown by the same margin on every side (its
// corners kept square), never rounded off at them (a slanted line grazing a name's corner)
// how far a point is from a box; inside it, how deep (below 0)
#let _point-box-gap(q, b) = calc.max(calc.abs(q.at(0) - b.c.at(0)) - b.hw, calc.abs(q.at(1) - b.c.at(1)) - b.hh)
// how far a segment is from a box (below 0 when it goes through it): the least, along the
// segment, of the point's gap, a convex piecewise-linear function of where it is on it, so
// least at an end, where one of its coordinates meets the box's centre or where its two
// coordinates' gaps are equal
#let _segment-box-gap(p, q, b) = {
  let (ax, ay) = (p.at(0) - b.c.at(0), p.at(1) - b.c.at(1))
  let (dx, dy) = (q.at(0) - p.at(0), q.at(1) - p.at(1))
  let ts = (0, 1)
  if calc.abs(dx) > 1e-12 { ts.push(-ax / dx) }
  if calc.abs(dy) > 1e-12 { ts.push(-ay / dy) }
  for (sx, sy) in ((1, 1), (1, -1), (-1, 1), (-1, -1)) {
    // sx (ax + t dx) − hw = sy (ay + t dy) − hh
    let k = sx * dx - sy * dy
    if calc.abs(k) > 1e-12 { ts.push((sy * ay - sx * ax + b.hw - b.hh) / k) }
  }
  calc.min(..ts.filter(t => t >= 0 and t <= 1).map(t => calc.max(calc.abs(ax + t * dx) - b.hw, calc.abs(ay + t * dy) - b.hh)))
}
// how far an obstacle is from a box (below 0 when it goes into it: how deep)
#let _box-gap(b, o) = {
  if "point" in o { _point-box-gap(o.point, b) } else if "segment" in o { _segment-box-gap(..o.segment, b) } else if (
    "circle" in o
  ) {
    // a circle's stroke: from the box's nearest point to its farthest corner
    let (centre, r) = o.circle
    let corners = ((-1, -1), (1, -1), (1, 1), (-1, 1)).map(((i, j)) => (b.c.at(0) + i * b.hw, b.c.at(1) + j * b.hh))
    let (gx, gy) = (calc.max(calc.abs(centre.at(0) - b.c.at(0)) - b.hw, 0), calc.max(calc.abs(centre.at(1) - b.c.at(1)) - b.hh, 0))
    let near = calc.sqrt(gx * gx + gy * gy)
    let far = calc.max(..corners.map(k => _len(_sub(k, centre))))
    if r < near { near - r } else if r > far { r - far } else { 0 }
  } else if "box" in o { _point-box-gap(o.box.c, _label-box(b.c, o.box.hw + b.hw, o.box.hh + b.hh)) } else {
    panic("an obstacle is a point, a segment, a circle or a box")
  }
}
// how much room a box has: its smallest gap to an obstacle, less that obstacle's margin
// (0 or below: too near)
#let _box-room(b, obstacles, margin: 0.1) = calc.min(1e9, ..obstacles.map(o => _box-gap(b, o) - o.at("margin", default: margin)))
// whether a box has room (_box-room above 0), its obstacles measured only until one is too
// near; a segment wholly past one of its sides grown by the margin clear without measuring it
// (many lines tried, most far off: a scheme's arrows)
#let _box-clear(b, obstacles, margin: 0.1) = obstacles.all(o => {
  let m = o.at("margin", default: margin)
  if "segment" in o {
    let (p, q) = o.segment
    let (x0, x1) = (b.c.at(0) - b.hw - m, b.c.at(0) + b.hw + m)
    let (y0, y1) = (b.c.at(1) - b.hh - m, b.c.at(1) + b.hh + m)
    if (p.at(0) > x1 and q.at(0) > x1) or (p.at(0) < x0 and q.at(0) < x0) or (p.at(1) > y1 and q.at(1) > y1) or (
      p.at(1) < y0 and q.at(1) < y0
    ) { return true }
  }
  _box-gap(b, o) > m
})
// the spots beside p: each direction (angles) at each distance, nearest first
#let _spots-around(p, hw, hh, dists: (0.15,), dirs: range(8).map(k => k * 45deg)) = {
  dists.map(d => dirs.map(a => _box-beside(p, a, d, hw, hh))).flatten()
}
// the spot a name goes to: the first clear (room above 0) in the order given, else the roomiest
// (the first of those as roomy); `roomiest: true`, the roomiest of all (a name among many
// lines meeting, as a solid's vertex: the most room, never merely enough). Each spot a box,
// with what else the family keeps on it (its anchor, its line to the point); its room added
// (`room`)
#let _place-label(spots, obstacles, margin: 0.1, roomiest: false) = {
  assert(spots.len() > 0, message: "a name needs at least one spot to try")
  let best = none
  for s in spots {
    let s = (..s, room: _box-room(s, obstacles, margin: margin))
    if s.room > 0 and not roomiest { return s }
    if best == none or s.room > best.room { best = s }
  }
  best
}

// A text's characters, to measure or compare it: a name's letters, a space for what has none
#let _plain(c) = if type(c) == str { c } else if c.has("text") { c.text } else if c.has("children") { c.children.map(_plain).join() } else if c.has("body") { _plain(c.body) } else if c.has("child") { _plain(c.child) } else { " " }
// A name's width in letters, guessed where nothing can be measured (inside a canvas): a
// fraction its wider part, a root its radicand and its sign, an exponent or an index smaller,
// a prime less; a space none. Never _plain's length: a name all maths ($x^2$, $sqrt(2)$,
// $3/4$) was one letter wide there.
#let _name-chars(c) = {
  if type(c) == str { return c.clusters().len() }
  let f = c.func()
  if f == [ ].func() { 0 } else if f == math.accent { _name-chars(c.base) } else if f == math.frac {
    calc.max(_name-chars(c.num), _name-chars(c.denom))
  } else if f == math.root { _name-chars(c.radicand) + 1 } else if f == math.primes { 0.3 * c.count } else if (
    f == math.attach
  ) {
    let scripts = ("t", "b", "tr", "br", "tl", "bl").filter(k => c.has(k))
    _name-chars(c.base) + 0.6 * scripts.map(k => _name-chars(c.at(k))).sum(default: 0)
  } else if c.has("text") { c.text.clusters().len() } else if c.has("children") {
    c.children.map(_name-chars).sum(default: 0)
  } else if c.has("body") { _name-chars(c.body) } else if c.has("child") { _name-chars(c.child) } else { 1 }
}

// Colours that mean the same in every family: a cell, a base or a word the description
// marks; a graduation's grid
#let _highlight = rgb("#fde68a")
#let _grid = luma(205)
// A vector's name `vec(n)`, a single name: its arrow over it, as school writes it (Typst's own
// vec is a column of coordinates, "(n)" on the figure); several entries kept a column
#let vec(..args) = if args.pos().len() == 1 and args.named().len() == 0 { math.arrow(args.pos().first()) } else { math.vec(..args) }
