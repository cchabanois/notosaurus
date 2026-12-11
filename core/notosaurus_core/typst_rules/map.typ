#set page(width: auto, height: auto, margin: 6pt)
#import "common.typ": *
#import "@preview/notosaurus-atlas-history:0.26.0": map as atlas-map
// The atlas's map (notosaurus-atlas-history's: notosaurus-atlas's with the borders of past years,
// its year), drawing its icons with icon() (common.typ)
// (detail: the least distance between two points of an outline, 2pt: a figure light enough for
// a phone and a lesson's sync, a large country's coasts too, Canada's; finer, never seen there)
#let map = atlas-map.with(icon-set: icon, detail: 2pt)
// ---- What the AI writes, from here (the rule's example: everything above is given)
#map(countries: "France", cities: ("Paris", "Lyon", "Marseille", "Bordeaux"))
