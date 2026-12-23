#set page(width: auto, height: auto, margin: 6pt)
// Music with typed-scores: a staff, its clef, key and time signatures, its notes, rests and
// chords engraved from their text (each note's place on the staff, its stem, its beams and
// its ledger lines computed, never placed by hand); a note's name written under it as a
// lyric, set below the staff by the package. Eighths beamed as a school book shows them;
// the names large enough to read on a card; a staff of a phone's width, wrapped onto a new
// line beyond it (a melody of four bars on two lines)
#import "@preview/typed-scores:0.7.0": score
#let score = score.with(beams: true, lyric-size: 1.4, verse-gap: 2, width: 40)
#import "common.typ": *
// Symbols shown apart, each named under it (the rests, the notes' values): each on a staff
// of its own, without a time signature (a symbol alone fills no measure), its name set under
// it by the grid, centred; typed-scores names notes only (a rest's word is dropped)
#let symbols(..items, clef: "treble") = grid(
  columns: items.pos().len(),
  column-gutter: 0.6em,
  align: center + bottom,
  ..items.pos().map(((notes, name)) => stack(
    spacing: 0.5em,
    score(clef: clef, time: none, width: none, bars: ((notes: notes),)),
    text(size: 12pt, name),
  )),
)
// ---- What the AI writes, from here (the rule's example: everything above is given)
#score(
  clef: "treble",
  time: "4/4",
  bars: (
    (notes: "c4:q d4 e4 f4", lyrics: "do ré mi fa"),
    (notes: "g4:h r:h", lyrics: "sol"),
  ),
)
