#set page(width: auto, height: auto, margin: 6pt)
#import "@preview/ohmage:26.12.6": *
#import "common.typ": *
#let switch(name, ..args) = {
  let params = args.named()
  let closed = params.remove("closed", default: false)
  symbol("switch", name, ..args.pos(), ..params, draw: (ctx, position, style) => {
    interface((-style.width / 2, -0.2), (style.width / 2, 0.2), io: position.len() < 2)
    let w = style.width / 2
    cetz.draw.set-style(stroke: style.stroke)
    let blade = if closed { (w, 0) } else { (-w + 2 * w * calc.cos(style.angle), 2 * w * calc.sin(style.angle)) }
    cetz.draw.line((-w, 0), blade)
    cetz.draw.circle((-w, 0), radius: 0.06, fill: black)
    cetz.draw.circle((w, 0), radius: 0.06, fill: black)
  })
}
// a current's or a voltage's colour, the description's: checked, its arrow and its name in it
#let _paint(c, what) = {
  assert(type(c) == color, message: what + " is a colour: red, not " + repr(c))
  c
}
// An arrow head halfway from a to b, pointing to b, its name beside it on the side `side`
// (1: left of the way from a to b, -1: right), with the wire from a to b; `paint` the arrow's
// and its name's colour
#let arrow-on-wire(a, b, label, side, paint: black) = {
  wire(a, b)
  let m = ((a.at(0) + b.at(0)) / 2, (a.at(1) + b.at(1)) / 2)
  cetz.draw.mark(m, b, symbol: ">", fill: paint, stroke: paint, anchor: "center", scale: 0.9)
  let label = text(fill: paint, label)
  let (dx, dy) = (b.at(0) - a.at(0), b.at(1) - a.at(1))
  let d = calc.sqrt(dx * dx + dy * dy)
  let (nx, ny) = (-dy / d * side, dx / d * side)
  let anchor = if calc.abs(nx) > calc.abs(ny) { if nx > 0 { "west" } else { "east" } } else { if ny > 0 { "south" } else { "north" } }
  cetz.draw.content((m.at(0) + 0.2 * nx, m.at(1) + 0.2 * ny), label, anchor: anchor)
}
// The current's direction on a wire, said by where it goes: an arrow head halfway from a to
// b, pointing to b, its name beside it (whatever way the components were drawn). The wire
// from a to b drawn too: an arrow written between two wires, as one more stretch of the
// circuit, never leaves it open
#let current-arrow(a, b, label, colour: black) = {
  let paint = _paint(colour, "colour, the current's arrow's,")
  let label = text(fill: paint, label)
  wire(a, b)
  let m = ((a.at(0) + b.at(0)) / 2, (a.at(1) + b.at(1)) / 2)
  cetz.draw.mark(m, b, symbol: ">", fill: paint, stroke: paint, anchor: "center", scale: 0.9)
  let vertical = calc.abs(b.at(0) - a.at(0)) < calc.abs(b.at(1) - a.at(1))
  if vertical {
    cetz.draw.content((m.at(0) + 0.2, m.at(1)), label, anchor: "west")
  } else {
    cetz.draw.content((m.at(0), m.at(1) + 0.2), label, anchor: "south")
  }
}
// A house installation's parts, drawn as a French school book draws them. The socket (prise de
// courant 2P+T, seen from the front: a circle, its two holes, its earth pin) between two
// points like a lamp: the wire from its first point goes into one hole (anchor "phase"), the
// one to its second point into the other ("neutral"); its earth pin's terminal is apart, on its
// side ("earth"), so that the earth is never wired to either ("neutre" and "terre", the names
// they once had, still found). Its name on that side too, by
// the first point: clear of the earth wire, of the branch's wires and of its neighbours' names
#let socket(name, a, b, label: none, ..args) = {
  let named = if label == none { none } else if type(label) == dictionary { label } else { (content: label, anchor: "name", distance: 0pt) }
  symbol("socket", name, a, b, label: named, ..args, draw: (ctx, position, style) => {
    let (r, hole, gap) = (0.42, 0.07, 0.2)
    interface((-gap - hole, -r), (gap + hole, r))
    cetz.draw.set-style(stroke: style.stroke)
    cetz.draw.circle((0, 0), radius: r)
    cetz.draw.circle((-gap, 0), radius: hole, fill: white)
    cetz.draw.circle((gap, 0), radius: hole, fill: white)
    cetz.draw.circle((0, gap), radius: 0.05, fill: black)
    cetz.draw.line((0, gap), (0, r))
    cetz.draw.anchor("phase", (-gap - hole, 0))
    cetz.draw.anchor("neutral", (gap + hole, 0))
    cetz.draw.anchor("earth", (0, r))
    cetz.draw.anchor("neutre", (gap + hole, 0))
    cetz.draw.anchor("terre", (0, r))
    cetz.draw.anchor("name", (-0.75 * r, r + 0.18))
  })
}
// One pole of a circuit breaker: an open contact, the breaker's cross at its fixed end
#let breaker-pole(name, a, b, ..args) = {
  symbol("breaker", name, a, b, ..args, draw: (ctx, position, style) => {
    let w = 0.4
    interface((-w, -0.2), (w, 0.2))
    cetz.draw.set-style(stroke: style.stroke)
    cetz.draw.line((-w, 0), (-w + 2 * w * calc.cos(30deg), 2 * w * calc.sin(30deg)))
    let c = 0.08
    cetz.draw.line((w - c, -c), (w + c, c))
    cetz.draw.line((w - c, c), (w + c, -c))
  })
}
// The general circuit breaker, two-pole: a pole on the phase (from a to b), one on the neutral
// (from c to d), their contacts joined by a dashed line (they open together); its name by the
// phase's pole
#let breaker(name, a, b, c, d, label: none) = {
  cetz.draw.group(name: name, {
    // its name clear of the open blade, which rises above the contact's bounds
    breaker-pole("phase", a, b, label: if label == none { none } else { (content: label, distance: 12pt) })
    breaker-pole("neutral", c, d)
    // the blades' middles, where the dashed link joins them
    let blade(p, q) = {
      let t = calc.atan2(q.at(0) - p.at(0), q.at(1) - p.at(1))
      let (x, y) = (-0.4 + 0.4 * calc.cos(30deg), 0.4 * calc.sin(30deg))
      let m = ((p.at(0) + q.at(0)) / 2, (p.at(1) + q.at(1)) / 2)
      (m.at(0) + x * calc.cos(t) - y * calc.sin(t), m.at(1) + x * calc.sin(t) + y * calc.cos(t))
    }
    cetz.draw.line(blade(a, b), blade(c, d), stroke: (thickness: 0.6pt, dash: "dashed"))
  })
}
// A transformer: its primary coil between `a` and `b` (on the left), its secondary between `c`
// and `d` (on the right), each pair one above the other, their coils facing each other across
// the iron core (two lines) in the middle; `turns` the coils' turns as drawn (the primary's,
// the secondary's), a step-down transformer's secondary drawn with fewer. Each terminal joined
// to its coil by a wire. Its name above the core
#let transformer(name, a, b, c, d, turns: (4, 4), label: none) = {
  let p(q) = (float(q.at(0)), float(q.at(1)))
  let ((ax, ay), (bx, by), (cx, cy), (dx, dy)) = (p(a), p(b), p(c), p(d))
  assert(calc.abs(ax - bx) < 0.01 and calc.abs(cx - dx) < 0.01 and ay > by and cy > dy, message: "transformer: "
    + "its primary's two terminals one above the other (a above b), its secondary's too (c above d)")
  assert(cx - ax >= 1.2, message: "transformer: its secondary 1.2 at least to the right of its primary")
  let mid = (ax + cx) / 2
  let gap = 0.08 // half the space between the core's two lines
  cetz.draw.group(name: name, {
    // a coil of `n` turns (half-circles, 0.15 across at most) centred between its terminals
    // `t1` and `t2` (0.1 inside them): its radius, its top and its bottom
    let span(t1, t2, n) = {
      let (top, bottom) = (t1.at(1) - 0.1, t2.at(1) + 0.1)
      let r = calc.min(0.15, (top - bottom) / (2 * n))
      let middle = (top + bottom) / 2
      (r, middle + n * r, middle - n * r)
    }
    // the coil drawn, bulging towards the core (`toward`: 1 rightwards), its leads to its terminals
    let coil(t1, t2, n, toward) = {
      let (r, ctop, cbottom) = span(t1, t2, n)
      let x = mid - toward * (gap + 0.06 + r) // where the half-circles start: their bulge clear of the core
      let (start, stop) = if toward > 0 { (90deg, -90deg) } else { (90deg, 270deg) }
      for i in range(n) {
        cetz.draw.arc((x, ctop - 2 * i * r), radius: r, start: start, stop: stop, stroke: 0.8pt)
      }
      cetz.draw.line(t1, (x, t1.at(1)), (x, ctop), stroke: 0.6pt)
      cetz.draw.line(t2, (x, t2.at(1)), (x, cbottom), stroke: 0.6pt)
    }
    let (n1, n2) = turns
    coil((ax, ay), (bx, by), n1, 1)
    coil((cx, cy), (dx, dy), n2, -1)
    let (_, l1, l2) = span((ax, ay), (bx, by), n1)
    let (_, r1, r2) = span((cx, cy), (dx, dy), n2)
    let (top, bottom) = (calc.max(l1, r1) + 0.1, calc.min(l2, r2) - 0.1)
    for x in (mid - gap / 2, mid + gap / 2) { cetz.draw.line((x, top), (x, bottom), stroke: 0.8pt) }
    for (k, q) in (("a", a), ("b", b), ("c", c), ("d", d)) { cetz.draw.anchor(k, q) }
    if label != none { cetz.draw.content((mid, top + 0.15), label, anchor: "south") }
  })
}
// A relay: its coil between `a` and `b` (the command circuit), its contact between `c` and `d`
// (the circuit it switches), open unless `closed: true`, a dashed line from the coil to the
// contact's blade (the coil moves it). Its name by its coil
#let relay(name, a, b, c, d, closed: false, label: none) = {
  let p(q) = (float(q.at(0)), float(q.at(1)))
  let ((ax, ay), (bx, by), (cx, cy), (dx, dy)) = (p(a), p(b), p(c), p(d))
  assert(calc.sqrt(calc.pow(bx - ax, 2) + calc.pow(by - ay, 2)) >= 0.8 and calc.sqrt(calc.pow(dx - cx, 2)
    + calc.pow(dy - cy, 2)) >= 0.8, message: "relay: its coil's two terminals 0.8 apart at least, its contact's too")
  cetz.draw.group(name: name, {
    // drawn the way that puts its name (on its left) away from the contact
    let (mx, my) = ((ax + bx) / 2, (ay + by) / 2)
    let towards = -(by - ay) * ((cx + dx) / 2 - mx) + (bx - ax) * ((cy + dy) / 2 - my)
    let (from, to) = if towards > 0 { (b, a) } else { (a, b) }
    symbol("coil", "coil", from, to, label: label, draw: (ctx, position, style) => {
      interface((-0.3, -0.17), (0.3, 0.17))
      cetz.draw.rect((-0.3, -0.17), (0.3, 0.17), stroke: 0.8pt, fill: white)
    })
    symbol("switch", "contact", c, d, draw: (ctx, position, style) => {
      let w = 0.4
      interface((-w, -0.2), (w, 0.2))
      let tip = if closed { (w, 0) } else { (-w + 2 * w * calc.cos(25deg), 2 * w * calc.sin(25deg)) }
      cetz.draw.line((-w, 0), tip, stroke: 0.8pt)
      cetz.draw.anchor("blade", ((-w + tip.at(0)) / 2, tip.at(1) / 2))
    })
    // from the coil's middle, out of its box, to the blade's middle
    cetz.draw.get-ctx(ctx => {
      let (_, blade) = cetz.coordinate.resolve(ctx, "contact.blade")
      let (ux, uy) = (blade.at(0) - mx, blade.at(1) - my)
      let u = calc.max(calc.sqrt(ux * ux + uy * uy), 0.001)
      cetz.draw.line((mx + ux / u * 0.3, my + uy / u * 0.3), (blade.at(0), blade.at(1)), stroke: (thickness: 0.6pt, dash: "dashed"))
    })
    for (k, q) in (("a", a), ("b", b), ("c", c), ("d", d)) { cetz.draw.anchor(k, q) }
  })
}
// A loudspeaker as a dipole between two points: its magnet's box on the wire, its cone opening
// on the side away from its name
#let speaker(name, ..args) = symbol("speaker", name, ..args, draw: (ctx, position, style) => {
  interface((-0.2, -0.12), (0.2, 0.12))
  cetz.draw.rect((-0.2, -0.12), (0.2, 0.12), stroke: 0.8pt, fill: white)
  cetz.draw.line((-0.2, -0.12), (-0.42, -0.5), (0.42, -0.5), (0.2, -0.12), stroke: 0.8pt)
})
// The earth conductor, green-and-yellow striped, along its points (from a socket's "earth"),
// ohmage's earth symbol at its last point
#let earth-wire(..points) = {
  let pts = points.pos()
  cetz.draw.line(..pts, stroke: (paint: rgb("#169c3c"), thickness: 2.2pt, join: "round"))
  cetz.draw.line(..pts, stroke: (paint: rgb("#f5d000"), thickness: 2.2pt, dash: (4pt, 4pt), join: "round"))
  earth("", pts.last())
}
// A two-way switch (va-et-vient): its common terminal at `com`, its two contacts at `a` and `b`,
// a dot each; its blade from the common terminal to the contact `to` says ("a" or "b"), stopping
// short of it when `open`. Its name by the common terminal, on the side away from its contacts.
// Wired by its three points (or "k.com", "k.a", "k.b")
#let two-way(name, com, a, b, to: "a", open: false, label: none) = {
  assert(to in ("a", "b"), message: "two-way: to is \"a\" or \"b\", the contact its blade goes to")
  let (cx, cy) = (float(com.at(0)), float(com.at(1)))
  let target = if to == "a" { a } else { b }
  let (tx, ty) = (float(target.at(0)), float(target.at(1)))
  let d = calc.sqrt(calc.pow(tx - cx, 2) + calc.pow(ty - cy, 2))
  assert(d > 0, message: "two-way: its common terminal and its contacts are three different points")
  let reach = if open { calc.max(d - 0.3, d * 0.6) } else { d }
  let blade = (cx + (tx - cx) * reach / d, cy + (ty - cy) * reach / d)
  let tip = if open {
    // turned a little away from the contact, as an open switch's blade
    let (ux, uy) = ((tx - cx) / d, (ty - cy) / d)
    (cx + ux * reach - uy * 0.25, cy + uy * reach + ux * 0.25)
  } else { blade }
  cetz.draw.group(name: name, {
    cetz.draw.line(com, tip, stroke: 0.8pt)
    for p in (com, a, b) { cetz.draw.circle(p, radius: 0.06, fill: black, stroke: 0.65pt) }
    cetz.draw.anchor("com", com)
    cetz.draw.anchor("a", a)
    cetz.draw.anchor("b", b)
    if label != none {
      // beside the common terminal, across the way to its contacts (the wire coming in is on
      // that way, behind it): above it, or on its left when the contacts are above or below
      let (mx, my) = ((float(a.at(0)) + float(b.at(0))) / 2 - cx, (float(a.at(1)) + float(b.at(1))) / 2 - cy)
      let m = calc.max(calc.sqrt(mx * mx + my * my), 0.001)
      let (nx, ny) = (-my / m, mx / m)
      if ny < 0 or (ny == 0 and nx > 0) { (nx, ny) = (-nx, -ny) }
      let anchor = if calc.abs(nx) > calc.abs(ny) { if nx > 0 { "west" } else { "east" } } else { if ny > 0 { "south" } else { "north" } }
      cetz.draw.content((cx + 0.25 * nx, cy + 0.25 * ny), label, anchor: anchor)
    }
  })
}
// The voltage across a component from a to b (its `voltage:`): an arrow alongside it, on the
// side away from its name (ohmage writes that on the left of the way from a to b), clear of its
// symbol (`across`: half the symbol's size across the wire), as long as the component
// (`size`, 0.8 at least), its name beside it. It points to the component's + : a generator's
// second point; a receiver's first, where the current comes in (the receiver convention: the
// component written the way its current goes)
#let voltage-arrow(a, b, label, generator, size, across, paint: black) = {
  let (ax, ay) = (float(a.at(0)), float(a.at(1)))
  let (bx, by) = (float(b.at(0)), float(b.at(1)))
  let (dx, dy) = (bx - ax, by - ay)
  let d = calc.sqrt(dx * dx + dy * dy)
  let (ux, uy) = (dx / d, dy / d)
  let (nx, ny) = (uy, -ux)  // the right of the way from a to b
  let off = across + 0.22
  let half = calc.max(size, 0.8) / 2 + 0.1
  let p(s) = (ax + ux * (d / 2 + s) + nx * off, ay + uy * (d / 2 + s) + ny * off)
  let (tail, head) = if generator { (p(-half), p(half)) } else { (p(half), p(-half)) }
  cetz.draw.line(tail, head, stroke: 0.7pt + paint, mark: (end: ">", fill: paint, scale: 0.8))
  let anchor = if calc.abs(nx) > calc.abs(ny) { if nx > 0 { "west" } else { "east" } } else { if ny > 0 { "south" } else { "north" } }
  let m = p(0)
  cetz.draw.content((m.at(0) + 0.12 * nx, m.at(1) + 0.12 * ny), text(fill: paint, label), anchor: anchor)
}
// A component drawn as ohmage draws it, its voltage's arrow too when `voltage:` is given
#let with-voltage(draw, generator, size, across) = (name, ..args) => {
  let params = args.named()
  let voltage = params.remove("voltage", default: none)
  let paint = _paint(params.remove("voltage-colour", default: black), "voltage-colour, the voltage's arrow's,")
  draw(name, ..args.pos(), ..params)
  if voltage != none {
    let (a, b) = args.pos()
    let scale = params.at("scale", default: 1)
    voltage-arrow(a, b, voltage, generator, size * scale, across * scale, paint: paint)
  }
}
// A component given without its points, for `branch` to place: its drawing, its length along
// the wire (ohmage's sizes), half its size across the wire, whether it is a generator; its name and
// named arguments as the AI writes them. Given its points, the component drawn as ohmage draws it
// A component's name kept clear of what its symbol draws outside its box on its side (`aside`,
// how far: an LED's, a photodiode's, a photoresistor's, a solar cell's light arrows; a
// rheostat's, a thermistor's slanted line), which ohmage leaves out when it places the name
#let clear-label(draw, aside) = (name, ..args) => {
  let params = args.named()
  if aside != none and params.at("label", default: none) != none and type(params.label) != dictionary {
    params.label = (content: params.label, distance: aside)
  }
  draw(name, ..args.pos(), ..params)
}
#let placeable(draw, length, across: 0.3, generator: false, aside: none) = (name, ..args) => {
  let draw = with-voltage(clear-label(draw, aside), generator, length, across)
  if args.pos().len() == 0 {
    (placeable: draw, length: length, generator: generator, name: name, args: args.named())
  } else {
    draw(name, ..args)
  }
}
#let battery = placeable(battery, 0.54, across: 0.5, generator: true)
#let cell = placeable(cell, 0.18, across: 0.5, generator: true)
#let vsource = placeable(vsource, 1.06, across: 0.53, generator: true)
#let acvsource = placeable(acvsource, 1.06, across: 0.53, generator: true)
#let isource = placeable(isource, 1.06, across: 0.53, generator: true)
#let lamp = placeable(lamp, 0.57, across: 0.29)
#let resistor = placeable(resistor, 1.41, across: 0.2)
#let rheostat = placeable(rheostat, 1.41, across: 0.35, aside: 14pt)
#let heater = placeable(heater, 1.41, across: 0.2)
#let switch = placeable(switch, 0.8, across: 0.3)
#let button = placeable(button, 0.8, across: 0.3)
#let ammeter = placeable(ammeter, 0.94, across: 0.47)
#let voltmeter = placeable(voltmeter, 0.94, across: 0.47)
#let ohmmeter = placeable(ohmmeter, 0.94, across: 0.47)
#let wattmeter = placeable(wattmeter, 0.94, across: 0.47)
#let diode = placeable(diode, 0.6, across: 0.3)
#let led = placeable(led, 0.6, across: 0.4, aside: 20pt)
#let zener = placeable(zener, 0.6, across: 0.3)
#let photodiode = placeable(photodiode, 0.6, across: 0.4, aside: 20pt)
#let capacitor = placeable(capacitor, 0.25, across: 0.4)
#let inductor = placeable(inductor, 1.65, across: 0.2)
#let fuse = placeable(fuse, 0.88, across: 0.15)
#let dcmotor = placeable(dcmotor, 1.16, across: 0.58)
#let acmotor = placeable(acmotor, 1.16, across: 0.58)
#let socket = placeable(socket, 0.54, across: 0.3)
#let ldr = placeable(ldr, 1.41, across: 0.6, aside: 20pt)
#let thermistor = placeable(thermistor, 1.41, across: 0.35, aside: 14pt)
#let pvcell = placeable(pvcell, 0.18, across: 0.9, generator: true, aside: 20pt)
#let dcgenerator = placeable(dcgenerator, 1.16, across: 0.58, generator: true)
#let acgenerator = placeable(acgenerator, 1.16, across: 0.58, generator: true)
#let buzzer = placeable(buzzer, 0.64, across: 0.32)
#let microphone = placeable(microphone, 0.6, across: 0.3)
#let oscilloscope = placeable(oscilloscope, 1.2, across: 0.45)
#let speaker = placeable(speaker, 0.4, across: 0.5)
// the components `branch` places, by their names
#let _placeables = ("battery", "cell", "vsource", "acvsource", "isource", "lamp", "resistor", "rheostat",
  "heater", "switch", "button", "ammeter", "voltmeter", "ohmmeter", "wattmeter", "diode", "led", "zener",
  "photodiode", "capacitor", "inductor", "fuse", "dcmotor", "acmotor", "socket", "ldr", "thermistor", "pvcell",
  "dcgenerator", "acgenerator", "buzzer", "microphone", "oscilloscope", "speaker")
// Where a branch `length` long puts its parts (placeable components, in their order), as
// distances from its start: each component's span (`parts`), the current's arrow's (`arrow`,
// none without a current) and the components' scale. They are spaced evenly (at least 0.4 of
// wire between two: the components drawn smaller when the branch is too short for them); the
// arrow, 0.6 long, in the middle of the stretch of wire after the generator (the current
// leaving its +), else of the first stretch, that stretch 1.2 long at least
#let branch-layout(length, parts, current: false) = {
  let n = parts.len()
  let (gap-min, arrow-room) = (0.4, 1.2)
  let arrow-gap = if not current { none } else {
    let g = range(n).find(i => parts.at(i).at("generator", default: false))
    if g == none { 0 } else { g + 1 }
  }
  let needed = gap-min * (n + 1) + if current { arrow-room - gap-min } else { 0 }
  // a hair of wire at both ends of each: ohmage draws none of zero length
  let sizes = parts.map(p => p.at("length", default: 0.6) + 0.1)
  let total = sizes.sum(default: 0)
  let scale = if total > 0 and total > length - needed { calc.max((length - needed) / total, 0.3) } else { 1 }
  let sizes = sizes.map(size => size * scale)
  let free = length - sizes.sum(default: 0)
  // even drawn at their smallest, a little wire between two: else they overlap
  let advised = 1.5 * (n + if current { 1 } else { 0 })
  assert(free >= 0.1 * (n + 1), message: "branch: " + str(calc.round(length, digits: 2)) + " long, too short for its "
    + str(n) + " components: make it about 1.5 long per component, 1.5 more with a current (" + str(advised) + " here)")
  let even = free / (n + 1)
  let gaps = if not current or even >= arrow-room { range(n + 1).map(_ => even) } else {
    let room = calc.min(arrow-room, free)
    let rest = if n == 0 { 0 } else { (free - room) / n }
    range(n + 1).map(i => if i == arrow-gap { room } else { rest })
  }
  let (spans, arrow, at) = ((), none, 0)
  for i in range(n + 1) {
    if i == arrow-gap {
      let half = calc.min(0.3, gaps.at(i) / 2 - 0.15)
      let mid = at + gaps.at(i) / 2
      if half > 0.05 { arrow = (mid - half, mid + half) }
    }
    at += gaps.at(i)
    if i < n {
      spans.push((at, at + sizes.at(i)))
      at += sizes.at(i)
    }
  }
  (parts: spans, arrow: arrow, scale: scale)
}
// A branch of the circuit, straight from `from` to `to`, its components in their order, laid
// out by `branch-layout`: joined by wires to each other and to both ends, so the branch is
// never open. The branch is written the way its current goes: each component from `from`
// towards `to` (a generator's + towards `to`), the current's arrow pointing to `to`. The
// components' names on one side of the branch (ohmage's: left of the way it goes), the
// current's on the other
#let branch(from, to, ..items, current: none, current-colour: black) = {
  let paint = _paint(current-colour, "current-colour, the current's arrow's,")
  let parts = items.pos()
  assert(parts.all(p => type(p) == dictionary and "placeable" in p), message: "branch: its components are given "
    + "without points, each one of " + _placeables.join(", ") + " (lamp(\"l\", label: $L$)); a wire or a "
    + "component with its points is drawn outside the branch")
  let (ax, ay) = (float(from.at(0)), float(from.at(1)))
  let (bx, by) = (float(to.at(0)), float(to.at(1)))
  let length = calc.sqrt(calc.pow(bx - ax, 2) + calc.pow(by - ay, 2))
  assert(length > 0, message: "branch: its two ends are two different points, from where the current comes in to where it leaves")
  let at(s) = (ax + (bx - ax) * s / length, ay + (by - ay) * s / length)
  let layout = branch-layout(length, parts, current: current != none)
  // the wire's stretches: between the components, cut where the arrow is
  let ends = (0,) + layout.parts.flatten() + (length,)
  for i in range(0, ends.len(), step: 2) {
    let (s, e) = (ends.at(i), ends.at(i + 1))
    let arrow = layout.arrow
    if arrow != none and s <= arrow.at(0) and arrow.at(1) <= e {
      wire(at(s), at(arrow.at(0)))
      arrow-on-wire(at(arrow.at(0)), at(arrow.at(1)), current, -1, paint: paint)
      wire(at(arrow.at(1)), at(e))
    } else if e - s > 0.001 {
      wire(at(s), at(e))
    }
  }
  for (p, (s, e)) in parts.zip(layout.parts) {
    let args = p.at("args", default: (:))
    if layout.scale < 1 { args.insert("scale", layout.scale) }
    (p.placeable)(p.name, at(s), at(e), ..args)
  }
}
// ---- What the AI writes, from here (the rule's example: everything above is given)
#circuit({
  branch((0, 3), (4.5, 3), switch("k", label: $K$, closed: true), lamp("l", label: $L$), current: $I$)
  wire((4.5, 3), (4.5, 0))
  battery("g", (4.5, 0), (0, 0), label: $G$)
  wire((0, 0), (0, 3))
})
