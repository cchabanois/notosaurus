# Changelog

All notable changes to Notosaurus. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and versions follow [Semantic Versioning](https://semver.org/).

Each pull request's entries (the `## Changelog` of its description) are put under **Unreleased** once it is merged, by the *Changelog* workflow: see [Pull requests](CONTRIBUTING.md#pull-requests), and [Releasing](CONTRIBUTING.md#releasing) for how a version is published.

## [Unreleased]

### Added

- Android: the eight example lessons are now also in German, Spanish, Italian and Brazilian Portuguese, each with its own dictation and poem.
- Android: the eight example lessons in English, also shown in German, Spanish, Italian and Portuguese.
- Android: in a language without its own example lessons, the English ones are shown.
- Android: an eighth example lesson, the time in Spanish, made without a photo (in French).
- Android: a sixth example lesson, a dictation with its sounds (in French).
- Android: a seventh example lesson, a poem to recite with its sounds (in French).
- Android: a fifth example lesson, a volcano's diagram to label and sentences with gaps (in French).
- Android: a fourth example lesson, a science quiz on the states of water (in French).
- 📐 **A third example lesson** in the Android app: maths, the volumes of four solids, each formula with its figure. In French for now.
- 🔊 **A second example lesson** in the Android app: English vocabulary, the picture on the front, the word read aloud on the back. In French for now.
- 📱 **An example lesson** in the Android app: at the first launch, a lesson already made opens, with its photo, its cards and its maps, to see the result before making your own. It uses no credit and doesn't start the free trial. In French for now.
- Maps: a wall, a closed border or a front line drawn exactly on the border it follows (the Iron Curtain, the Korean demilitarized zone); Berlin divided in two, with its Wall.
- "Automatic" adds a map to the cards about countries sorted into groups: alliances, blocs, empires.
- Charts of measures draw their error bars when the description gives their uncertainties (± on the values, on one axis or both).
- 🎼 Music figures: a melody and its words, a scale and its notes' names, note values and rests, key and time signatures, chords, engraved on a staff.
- Maps of the land's relief in tints of altitude, with its peaks and volcanoes; maps with latitudes and longitudes to place things by; a close-up inset of places close together.
- Under a map, what it couldn't show: the places not in the atlas, a color not available.
- 🖼️ Free pictures under CC BY and CC BY-SA too (Wikimedia Commons, Openverse), many more to choose from: their author, licence and source shown in a small line under the picture, on the card in Anki and AnkiDroid too.
- 📝 Documentation: a Figures page, every kind of figure with drawings the AI made.
- ⚡ Circuits: the transformer, the relay and the loudspeaker drawn with their symbols.
- ⚡ Circuits: the two-way switch (va-et-vient), and the photoresistor, thermistor, solar cell, dynamo, alternator, buzzer, microphone and oscilloscope drawn with their own symbols.
- Maps colored against a reference the lesson gives (above and below the average): red under it, blue over it.
- ⭐ Android: after the second lesson sent into AnkiDroid, Google Play may ask you to rate the app (at most once a month).
- Multiple-choice and true/false cards: the answer is chosen by a click or a tap (in Anki on the computer and in AnkiDroid). A new multiple choice's options are shuffled at each review, so their place isn't learnt instead of the answer; when the instructions ask, they keep one order and are read aloud.
- 🗺️ Maps colour countries or regions by the lesson's numbers (a choropleth), mark places by numbers for an exercise, and draw the equator and the tropics, a scale and a north arrow when the lesson asks.

### Changed

- Android app: the example lessons are in a section of their own in 📚, below yours, and can be hidden (shown again from the settings).
- The cards' list shows a multiple choice's wrong answers, small, under the right one.
- With Gemini, a lesson with several solids costs less: their drawing rules are kept at Google for a few minutes, as the maps' and the geometry's.
- With Gemini, a lesson with several maps or geometry figures costs less: their drawing rules are kept at Google for a few minutes rather than sent whole each time.
- Automatic: a diagram numbered on the page, its names in a list beside it, is now one to complete, with the page's own numbers.
- Automatic: a verb conjugated in the pupil's own language is asked whole, one card per verb and tense, no longer one card per person.
- A dictation to prepare: its long sentences are cut into groups of words, a card each, rather than heard and written at once.
- Typed answers in the pupil's own language (a French conjugation table for a French pupil) are no longer read aloud; dictations, texts to recite and languages being learned still are.
- Graphs of functions are drawn with lilaq 0.7.0.
- 🧪 Molecules are drawn from their SMILES: rings, stereochemistry and developed formulas come out right, and chemical reactions are drawn with their molecules, coefficients and conditions.
- Large maps (the world, Europe, a continent) drawn on equal-area projections, their areas true; places too close to tell apart enlarged in an inset; regional maps on finer coasts and borders.
- Maps drawn about four times as fast.
- 🪶 Maps on the cards are a third to half lighter, drawn the same.
- ⬆️ Diagrams are drawn with fletcher 0.6.0: same drawings.
- Figures are drawn with cetz 0.5.3. Its fixes make the space around math labels more exact.
- Maps know middling towns (Calais, Inverness, Agen), not only capitals and the largest cities.
- ⚡ Electric circuits are drawn with ohmage, the maintained fork of zap (no longer maintained): same drawings.
- Maps take purple and gray when the lesson names them; a map of values takes up to nine classes.
- 🗺️ Maps drawn by notosaurus-atlas 0.25.0: map labels in the figure's language, whatever language or code a place was given in; an island far from its country drawn once; a name that finds no clear room left out, never laid over the others; sea routes found from nearly every port; coasts drawn as finely as a card shows them, maps lighter.
- The past borders' data no longer under GPL-3.0: OpenHistoricalMap's, credited.
- Figures with text lighter, the same drawn (a map's names up to 40 % of its weight): lessons lighter to sync, a continent's map fits a card.
- Maps size cities by proportional circles only when the description gives their numbers.
- 🗺️ The maps' atlas is now two packages under the MIT licence, the maps of a past year credited with their GPL-3.0 data (the licences page).

### Fixed

- Cards asking the same question of different figures, or with different choices, are all kept.
- With the app in Portuguese, the cards are written in Brazil's Portuguese, no longer mixed with Portugal's.
- A card's preview no longer numbers its gaps when they are all hidden together ("1lava and 1ash").
- A lesson in several parts no longer fails, or stops after one card, because the AI lost itself in a part's name; what the instructions ask for in a card's extra info is filled in more reliably.
- 🔊 A poem to recite is always read aloud: it sometimes came out without any sound.
- A lesson that sometimes took minutes and ended in "answer cut off": the AI writing without end is stopped within seconds and asked again.
- The "Prepare for a test…" button changes language with the page, without opening it again.
- Figures: a solid's base given by its area or its name ("a pyramid of base B") has it written on the base, tinted, no longer along an edge or left out.
- Automatic: a printed map with its names (cities, rivers, seas…) is a map to complete again, one card per name, not questions about where each place is.
- Maps of 1939, 1990 and 1991 drawn with their own borders (Poland whole in 1939, Germany one again in 1990); East Prussia the Reich's between the wars.
- Maps: rivers drawn to the sea (the Garonne, the Elbe, the Rhône, the St. Lawrence).
- Maps: the border between two regions or countries is one line again, no longer two slightly apart, and no grey edge shows beside the coasts.
- Automatic: a diagram drawn beside a definition to illustrate it is no longer left out, but redrawn on the back of that definition's card.
- A history lesson about a genocide or a war is no longer refused by mistake.
- Android app: a card with only a picture on its question is now sent to AnkiDroid, and is in the package you share, instead of being left out.
- Android app: your prompts are no longer at risk if the phone switches off just as they are saved, and a damaged prompts file no longer blocks the prompts and the export of the lessons.
- A figure can be checked while the lesson's other pictures are still being drawn, instead of "This card no longer exists"; pictures already made are kept when the drawing stops midway.
- A figure made to take minutes to draw, in an imported or shared lesson, no longer blocks Notosaurus.
- Android app: a deck written with spaces around "::", or in another case than in AnkiDroid, no longer makes sending fail.
- Android app: a lesson whose sending failed is no longer shown as sent.
- Android app: a subscription paid while the network fails is found again when you open the settings or subscribe again, instead of saying "cancelled".
- Android app: a first lesson made offline no longer says this phone can't have the free trial.
- Sending a lesson again while its test is being revised no longer takes its cards out of the session (Anki and AnkiDroid).
- A test changed while Anki is closed, or open on another child's profile, is followed once the right profile opens.
- An imported lesson sent again gets the tag of its tests.
- Opening another lesson while picking a test's cards no longer changes that lesson's place in the test.
- A map is credited with the atlas it is drawn with, not with Typst alone.
- A lesson that came out with only one or two cards, the AI having stopped too early, is made once more and the fuller result kept (Gemini).
- The AI's notes no longer end up as the name of a sub-deck.
- With a Claude key: an answer cut short, refused or incomplete is told as such instead of an internal error, its cost is counted, and a lesson already made is no longer lost when only its figures' descriptions fail.
- Figures in French and the other languages with a decimal comma: a vector's coordinates, a matrix, a fraction or a binomial written without a space after the comma (`vec(3,2)`) are drawn as such, no longer as a decimal number.
- Android app: a lesson, a correction or pictures being made are no longer lost when you open the settings or the page reloads meanwhile; each picture is kept as soon as it is drawn.
- An edit made while cards are being added to Anki or exported is no longer lost, and another lesson opened meanwhile is no longer taken as sent.
- Edits whose save failed are saved again before another lesson is opened, or you are asked before losing them.
- A picture or a card saved while the AI corrects a lesson is no longer lost.
- One damaged lesson no longer stops the import of all the others: it is left out, and the page says so.
- « Schéma ou carte à compléter » on a map: the names written on its countries, cities and seas are hidden as labels, no longer "no card found".
- In a diagram of boxes and arrows, the words on an arrow are no longer cut or hidden under other words when the diagram can make room for them.
- A map or a diagram to complete from a photo no longer ends with "no card found" on the phone: when the quick answer finds no card, the AI looks again more carefully.
- A graph of a curve far from the origin has its axes meeting at the frame's corner, instead of an axis drawn apart from the curve.
- A pyramid's vertex names keep clear of its height's length: the foot's name was sometimes written on it.
- Figures' names keep clear of the lines next to them more surely: an optical ray through F′, a space frame's point name across an axis.
- A Venn diagram's part named by a formula (a root, a fraction) has its name written under the diagram when it doesn't fit in the part, instead of across its circles.
- Maps: rivers no longer split or misspelt ("Rhne"), a country lying in another drawn over it (Lesotho, West Berlin), no dot hiding an icon.
- A map naming a place the atlas lacks is drawn by the atlas without it, no longer roughly by hand.
- 🧩 Scratch scripts: an "if … else" block is drawn without a white gap under its last blocks (blockst 0.4.3).
- ⚡ Circuits: an LED's, a photodiode's or a rheostat's name no longer drawn under its arrows or its slanted line.
- A map with the equator and the tropics is readable on a phone at once, no longer drawn again twice.
- A map whose lesson names its colours ("the Allies in blue") is drawn by the atlas in those colours, no longer roughly by hand.
- A card's picture no longer fails with an internal error when the free picture chosen is too slow to download: it is drawn instead.
- "Brest" on a map of France is Brittany's, not Belarus's; "Georgia" on a map of the United States is the state.
- Maps draw a region's capital (Rennes) and every city of half a million people (Bonn) instead of leaving them out.

## [1.2.1] - 2026-11-29

### Added

- 🖱️ **On a computer**, the open card moves to the next or the previous one with large ‹ › on either side of it, the ← → keys, or two fingers sideways on a touchpad.

### Changed

- 🖥️ **Wide screens**: the lesson's page uses more of the screen, its cards side by side with larger pictures; a card with a picture or a diagram opens in two columns, the picture large at the left and its texts at the right; a diagram opened to move its masks is shown whole.

### Fixed

- 📱 A phone held on its side opens a card full screen again, not as a small dialog.
- 📷 **Scan a lesson** (Android) opens Google's document scanner again: in 1.2.0 the 📷 opened the plain camera instead.

## [1.2.0] - 2026-11-28

### Added

- 📷 **Scan a lesson** (Android): Google's document scanner takes several pages in one go, each straightened and cropped. Share photos, a PDF or a text from any app to Notosaurus to make a lesson of them. A lesson holds 30 pages (10 before), a PDF's pages chosen before they are added.
- 🗺️ **Real maps**, from the app's own atlas: countries, regions, cities, rivers, mountains and seas, overseas lands and small territories; history maps with the borders of any year from 1815 to 1991 (alliances, empires, blocs coloured, with a legend); routes and flows as arrows; maps centred on a pole; places, lines and areas given by their coordinates, symbols with their legend.
- 📐 **Exact figures in maths**, computed by the app rather than drawn by eye: constructions with ruler, compass and protractor, transformations, frames of the plane and of space, solids in perspective with their sections, graphs of functions and curves through measures, number lines, clocks set to the time, Venn diagrams, tilings, Scratch scripts.
- 📊 **Charts and tables**: bars, pies, histograms, box plots, scatter plots with their fitted line, population pyramids, climate charts, logarithmic scales, tables of values with their totals.
- ⚛️ **Science figures**: electric circuits and a house installation, forces and motions (slopes, orbits, throws, ramps), optics (refraction, lenses, the telescope, shadows and eclipses), field lines, molecules and Lewis structures, the periodic table, crystals; DNA and protein sequences aligned, phylogenetic trees with their groups outlined, classifications, a planet's layers; timelines with their periods.
- 🎨 **Colours and additions as asked**: a segment, a force, a ray, a period or a group in the colour the description gives; a solid's diagonals, heights and faces; icons and pictograms (lab glassware, living things, history); a figure of two kinds drawn in panels.
- ✏️ Correcting a card with a figure, the AI sees the drawing ("the bar is at the wrong height") and draws it again.
- 🔊 **Sound and pictures on either side**: any card read aloud on its question, its answer or both, a sentence with gaps read as a dictation; a picture on the question or the answer of any card. New Anki note types (v3): your notes are moved there, their review history kept. A lesson's voice can be chosen after it is made.
- 📄 A card shows the lesson page it comes from ("📄 p. 3", shown in full at a touch) and its Anki deck.
- 📤 **Share cards with another family**: one lesson, several, or a test's, in one file to open with Anki or AnkiDroid, from the computer or from the phone alone, without the child's name or review history.
- ✋ An AI correction can be cancelled while it runs, then kept (« Garder ») or undone; ＋ adds a card right after the open one; pictures zoom with two fingers.

### Changed

- ✏️ **Reviewing redesigned**: a compact list of the cards as Anki shows them, formulas and figures drawn; a card opened full screen to edit, a swipe to the next one, « ✨ Corriger avec l'IA » always at the bottom; a card's sub-deck chosen in a list.
- 🎙️ **Dictation by the phone's own speech recognition**: your words appear as you speak, no credits used, your voice no longer sent to the Notosaurus service.
- 💸 **Faster and cheaper AI**: corrections follow Quick / Careful (quick is about a third faster), correcting a card sends only its own page, the lesson's own drawings are looked for near the card's page and no page is sent twice; world maps drawn twice as fast.
- 📐 A figure drawn again after a correction starts from the one it replaces: only what you ask changes.
- 📸 Photos: all of a lesson's pages in one sheet, chosen and removed together; crop and black out a name from the full-screen photo.
- 🗺️ Past borders come from OpenHistoricalMap, dated to the day.
- ⏳ Buttons waiting for the AI pulse, and waiting times are said as measured.
- 🔒 The AI (Gemini) may process the photos outside the European Union (the privacy policy says so); figures are compiled without access to the server's secrets; their credits come from the service.
- The Android app is about a third smaller.

### Fixed

- 🃏 **Your cards and their history kept**: a correction that rewrites both sides of the cards (sides swapped, rephrased) keeps the same notes in Anki; a card corrected after a doubt, or while its picture was drawn, keeps its correction; a lesson made again keeps its deck, and each lesson has its own deck on Android too; a lesson no longer in AnkiDroid offers "Add to Anki" again.
- 📐 **Figures drawn right**, checked on hundreds of real drawings: names, labels and numbers never on one another nor cut; lengths and angles beside their lines; numbers with the language's decimal comma; curves through every measure; arrows, circuits and diagrams drawn whole; colours kept; a figure on a question never gives the answer away.
- 🗺️ Maps: names no longer stacked or cut; places found by their name in every language; a place missing from the atlas named so that the AI corrects it.
- 🖼️ Pictures: no longer drawn twice, from an old description, or on the wrong side; no longer lost when a correction is undone or a lesson reopened; « 🔍 Vérifier » works on long cards; a figure keeps its look and size while it is drawn again.
- 🔊 Sounds: a Chinese lesson gets a voice; a lesson without a voice says so; a sound that can't be played says why (an ended subscription offers « S'abonner »); no sound lost while pictures are drawn.
- 🧮 A long formula or chemical equation scrolls on a phone instead of being cut; the AI's explanations show their formulas drawn; no "\n" shown on a card.
- 🎙️ Dictation (Android 13 and later): nothing lost after a pause, no sound at each pause, the text kept after an error.
- 📤 Sharing to the app: nothing lost, added twice or in the wrong place, even while Notosaurus is busy.
- 🔒 **Security**: a card's formula or a figure's code can no longer add links or styles to the page, read files or run code; another website can no longer make Notosaurus act; the page runs only its own scripts.
- 💾 A crash never leaves a lesson, photo, picture or sound empty, and a damaged lesson no longer breaks « Mes leçons ».
- 🌐 Gemini unreachable is said as such and its other routes are tried; a dropped connection is no longer paid twice.
- 📱 Many fixes on phones: sheets, buttons and fields that no longer overflow or hide one another, a swipe from anywhere on a card, screen readers announcing every sheet, wording in Brazilian Portuguese and Italian.

## [1.1.1] - 2026-11-04

### Changed

- The Android app's privacy policy says how to have your data deleted, step by step, and what is deleted or kept.
- The Android app's privacy policy says what this version does: the lesson's drawings cut out of its photos, a child's class sent with their lessons (never their first name), backups, the background notification, the QR code read by Google Play services.

### Fixed

- On a narrow phone, a lesson's one page is shown beside the add buttons again, not under them.

## [1.1.0] - 2026-11-03

### Added

**The Android app**

- 📱 Notosaurus on Android: a lesson photographed, its cards made and sent straight to AnkiDroid, no computer needed. The AI is the Notosaurus service's (no key to get), with a subscription through Google Play, by the month or the year, restored by itself on a new phone. Or, for free, the app shows the computer's page (the Anki add-on): scan its QR code.
- 🎁 A free trial without a card, once per phone: it starts with the first lesson.
- The cards in AnkiDroid are the computer's: the same note types, so a lesson sent from the phone or from the computer is the same notes, never added twice. Natural voices (Google Chirp 3 HD), pictures and figures, dictations, typed answers, reversed cards, multiple choice, texts with gaps and diagrams with their labels hidden.
- 🎤 Instructions and corrections by voice, written down as you meant them (hesitations out, "ten, no, twelve" → twelve), then read over.
- 📚 A lesson reviewed in AnkiDroid right after it is sent; **Open AnkiDroid** in the top bar.
- The app follows the phone's dark mode; Android's back button closes the open sheet first.

**Making a lesson**

- ⚡ Quick or 🎯 Careful: quick by default, 2 to 4 times faster and cheaper; careful for a rich lesson (a diagram, maths). After a quick lesson, **Make again, carefully**.
- The cards show as the AI writes them, the waiting card says what the AI is at, and **Cancel** stops it.
- ➕ A page added to a lesson days later: the AI reads only the new pages; the cards made already, and their notes in Anki, stay as they are.
- 🖍️ On a photo not sent yet, black out with a finger what the AI shouldn't see (a name, a school).
- ✨ **Tidy up** rewrites the instructions clear and short, nothing added; ↩ Undo brings them back.
- The lesson in progress is never lost by leaving the page: its photos and prompt are found again.
- On a computer, photos and PDFs dragged from a folder onto the page.

**Notosaurus's prompts**

- New: **Dictation**, **Gap dictation**, **By heart** (a poem, a recitation, line by line), **Recognise from an example**, **Dates and landmarks** (learned both ways), **Table to learn**, **Definitions and properties** (a theorem's name → its full statement, and its converse when the lesson gives it), **Language: conjugation**, **Methods (steps)**. **Automatic** recognises each of these kinds of page.
- Any prompt can ask for the reverse card, the backs read aloud, slow or normal speed, no pictures, no helps.

**Cards**

- ✨ **Correct this card** (a card's ⋯): say what's wrong ("the answer is 1789", "shorter"), typed or dictated, and the AI rewrites that card alone; ↩ Undo. A card just added, still empty: **Write with the AI**.
- ⚠️ A lesson that looks wrong (a pupil's notes, a copy mistake: a wrong date, name or number) is said on its card, with the correction to take or not; never sent to Anki.

**Pictures and figures**

- One **✨ Image** button, the cheapest first: a drawing from the lesson's own page cut out of the photo (35 right out of 36 on 11 lessons); else a free picture (Wikimedia Commons, Openverse; Pixabay in the app), with no credit to give and filtered for pupils, the best ones first; drawn by the AI only once you say yes.
- Figures drawn in Typst with the package made for each kind: geometry (marks and angles computed), graphs computed from their function, sets, diagrams, circuits, chemistry, timelines. 🔍 under a figure has the AI check it and redraw it when it's wrong.
- Each picture says where it comes from (its source, licence and page), and each figure what drew it, crediting the open-source projects behind it.

**Into Anki**

- ✎ **Notosaurus** under every answer in Anki: the card opened in Notosaurus to correct it, in the app on Android or in the page on the computer.
- 🔊 **Add to Anki** is quicker (the sounds made in the background beforehand) and says how far it is. A lesson not changed since its send says **✓ Up to date in Anki**.
- After a send, the cards in Anki that no longer match the lesson are listed, deleted only on **Delete from Anki**.

**Tests to prepare**

- 📌 A lesson, whole or some of its cards, added to a test (a name, a date): its cards tagged in Anki, and its sheet says how to review them all (custom study, a filtered deck). On the computer, **Revise now in Anki** makes the filtered deck; on Android, **Open in AnkiDroid**. The lessons not in Anki yet are sent from the test's sheet.

**Children and settings**

- 🧒 **Children**: a card each, with a first name, a class typed freely (another country's, Prépa, university…), its decks and instructions for the AI. The AI is told the class and the instructions, never the first name. The next lesson is for the child chosen.
- 💾 **Back up or move my lessons**: every lesson in one file (photos, cards, pictures, sounds), with the children, the tests and your prompts, no key or password; imported on another computer or in the Android app. A lesson's cards already in Anki are found again, never added twice.
- **About**: Notosaurus is free software (AGPL-3.0), with the privacy policy and the libraries' licences.

**For developers**

- `notosaurus-core` (in `core/`): the AI and card logic as a package of its own. The Notosaurus relay's API, `core/relay-api-v1.json`, is frozen for each released app (`core/relay-api-releases/`), and a test refuses a change that would break one.
- The Android app in `android/`, built and tested with the same page; device tests with real AnkiDroid (on Mondays, several of its versions side by side).
- Notosaurus's prompts and the AI's fixed rules in files of their own: `static/prompts/<lang>/`, `core/notosaurus_core/rules/`, `core/notosaurus_core/typst_rules/`.
- `NOTOSAURUS_PICTURE_SERVICE` and `NOTOSAURUS_PICTURE_MODEL` (`.env`) give the pictures' service and model by default (Docker).

### Changed

- The Anki note types and their cards are named in English, the same whatever the app's language: "Notosaurus front/back (audio) v2", "Front → Back"… (they were French everywhere). On the computer, a 1.0.0 lesson's notes move to them at the next send, their review history kept.
- A card's note in Anki is found by the card itself, never by its front: a corrected front, two cards with the same front, or dictations without a sentence each keep their own note, and a package imported again after a correction updates the card instead of duplicating it. A lesson made again keeps the notes of the cards that stay the same. Lessons sent with 1.0.0 come into Anki anew, once, the next time they are sent.
- The button under the prompt says what it does: "See the instructions" for Notosaurus's own, "Save the changes" for one of yours once its text is changed (saved into it at once), "Edit instructions" otherwise.
- Once a lesson's cards are made, step 2 (the prompt) folds to one line, its prompt and speed, so the cards come first; **✏️ Change** opens it. Its buttons stay in view, and a prompt changed since the cards were made says it isn't applied until they are made again. Step 3's "Prompt used for this lesson" is gone: the folded line says it.
- A picture can be on any card in Anki, no longer on a card of its own: a dictation, a reversed or typed card keeps its picture. **Anki asks for a full sync once.** The picture cards sent by 1.0.0 are sent again as new notes; the old ones are offered for deletion (their review history isn't kept).
- A photo is kept as taken, no longer turned upright by guess (sometimes upside down): **↻** turns it.
- Pictures where they truly help (a work of art, a person, a place, an animal), never on every card; a picture that would give the answer away goes on the back. **Settings → Instructions for the AI → 🖼️ Pictures on the cards** turns them off.
- Every card says its deck above its question, small (the subject and the lesson). A front that allows another right answer says what tells it apart.
- Only short answers are typed (a word or two); a definition or a sentence is said in one's own words.
- **Did you know?** and the helps on the back are settings (on by default), no longer switches under the prompt. The **Add the reverse card** switch is gone: how the cards are asked comes from the prompt, and can be changed in the correction ("one way only").
- The voices are slowed only for a language being learned and for dictations.
- The review's cards are a third shorter: their buttons on the front's line, Report and Delete behind **⋯**.
- The page speaks of children, not of Anki profiles.
- The big button at the bottom is always the next action: photograph the lesson, generate the cards, or generate from the prompt alone once it says what to learn.
- Notosaurus's prompts reviewed: none imposes French or English any more, and each lesson gets a deck of its own.
- The AI only makes learning material suited to pupils; anything else is refused with a clear message. Lessons on hard topics (history, biology, health) still work.
- The pages load nothing from elsewhere (no CDN, no Google Fonts): they work offline, and no third party sees their visits.
- Gemini not answering is given up on after 45 s for the next model, instead of waiting forever.

### Fixed

- In the Android app, a lesson whose cards were sent to AnkiDroid with an older Notosaurus note type updates those notes, their review history kept, instead of adding each card again and offering the old ones for deletion. AnkiDroid can't change a note's type, so they keep theirs.
- A lesson made again keeps the notes and review history of its cards in Anki when the AI writes a card's question otherwise but its answer is the same and the lesson's only one, a dictation's word for instance: they became new cards, the old ones offered for deletion.
- An Anki package (.apkg) made by 1.1.0 imports beside 1.0.0's note types, where Anki 2.1.4x refused its notes ("the note type changed").
- A card the AI corrects no longer takes another card's history in Anki because they share an answer ("True", "False", a multiple choice's option): it is matched by its answer alone only when that answer belongs to one card of the lesson.
- In the Android app, a lesson's pictures reach AnkiDroid even where an older Notosaurus made the note types (synced from the computer's 1.0.0), and the cards just sent are never offered for deletion as leftovers. The note types now carry a version ("Notosaurus QCM v2"); on the computer, the notes of an older one move to it with their review history.
- A lesson made again, or corrected by the AI, keeps the review history of its cards in Anki when the AI only changes a capital, a final full stop or a quote mark ("la mère" / "La mère."): such a card was taken for a new one. An accent or a digit changed still makes another card.
- In the Android app, a lesson's pictures and sounds are made too when the app is left (home, the screen off), and its send to AnkiDroid goes on: turning the screen off during "In Anki: sounds…" left the cards without sound.
- A topic of one word written in one of Notosaurus's prompts ("Automatic" and "The capitals") makes the cards without a photo again: the button below stayed on "Take a photo of the lesson" until three words were written. The hint under the prompt says what to write for the button to make the cards.
- A lesson made with a prompt of several lines ("⭐ Automatic"…) no longer says "Changed since the cards were made" at once, and opened again it shows its prompt, no longer "✏️ Free".
- With pages taken, the "Next page", "Gallery" and "PDF" buttons come first, always in the same place, two pages high: no longer a column taller than the pages, alone under them. A lesson of one page shows it large beside them.
- Once a lesson has its 10 pages, the add buttons are greyed out and say so ("10 pages at most"), instead of refusing the next photo.
- In a lesson already made, a photo put in place of another (removed, then chosen from the gallery) turns itself when turned: the lesson's old photo came back, turned, in its place.
- A card corrected after a send updates its own note in Anki (its review history kept) instead of adding a second one; a lesson whose deck changed moves its cards there. A part named like the deck's last level no longer makes a second deck inside it.
- A formula shows as meant when the AI wrote it with a single backslash or with brackets for an interval; formulas in the info and "Did you know?" are drawn, no longer shown as LaTeX.
- Accents written as HTML entities ("trach&eacute;e"), tags or Markdown the AI wrote in a card: made plain text.
- 🔊 reads a back in Russian, Greek, Chinese, Japanese, Arabic…; a phonetic transcription is no longer read aloud; a dictation's sound no longer makes words up; listening again no longer plays two voices at once.
- A dictation in the pupil's own language gets its voice with **Automatic**.
- Without a photo, an unchanged prompt no longer makes cards on a made-up subject: the page says to write what to learn.
- A picture an image service refused or didn't give leaves that card without one, no longer failing the lesson's other pictures. A picture drawn by Gemini is counted at the image's price (it counted a twentieth of it).
- Claude makes lessons again with the helps or the fun facts on.
- A lesson keeps to its 10 pages, from the gallery and the camera too.
- Instructions typed while the page was starting are no longer replaced; a long back is seen whole in the review; scrolling the lessons no longer moves the page behind.
- Notosaurus's prompts as each language writes them (Brazilian Portuguese throughout).

### Security

- Notosaurus answers only when opened by an IP address, `localhost` or `NOTOSAURUS_PUBLIC_URL`: a website open on the computer can no longer reach it (DNS rebinding) to read the lessons or change the settings. A `Host` with a line break or an impossible port is refused.
- A new settings password needs 8 characters; after 5 wrong ones the device must wait, longer at each try. Those typed on the computer itself never lock it out.
- A card's id is checked (it names its picture's file); a photo over 4 MB, or claiming an enormous size in a few kilobytes, is refused.
- Nothing of a lesson in the logs any more, on the computer and on the relay.
- The Docker image runs Notosaurus as its own user, not root. A `notosaurus-data` volume made by an older image is handed over once with `docker run --rm -u 0 -v notosaurus-data:/data notosaurus chown -R notosaurus: /data`.

## [1.0.0] - 2026-10-04

The first version.

### Added

**From a lesson to cards**

- Photos of a lesson (handwriting included, pages taken sideways straightened), a PDF (its text read exactly) or the instructions alone: a vision AI drafts the cards. Gemini, Claude, GPT, OpenRouter or a local model.
- Instructions for each kind of lesson, ⭐ "Automatic" choosing the cards from the page; your own saved instructions, or written for one lesson; standing instructions per child ("in year 8").
- Card types: questions and answers, fill in the blanks, multiple choice, true or false, vocabulary and sentences of a language, formulas, geometry with exact figures, diagrams with their labels hidden, pictures drawn by an image model, typed answers and dictations.
- Helps on the back where they help (why the answer is right, a genuine way to remember it), optional "Did you know?" facts, and 💬 an explanation of any card while reviewing.
- Review: edit, add or delete cards, fix them in plain words with the AI, generate again, undo.
- Natural audio of the backs, in the deck: it plays everywhere, even offline.

**Into Anki**

- An Anki add-on: Notosaurus starts with Anki, installs its components after asking (about 300 MB, once), and a setup assistant guides the first steps (the AI and its key, then the phone).
- Sent straight to Anki and synced, updated without duplicates; or an `.apkg` file. Each lesson has its own deck, under the subjects already there.

**For families**

- One Anki profile per child, each with their own lessons, shared or not; the lessons grouped by subject, with a search.
- Only the phones that scanned the QR code use Notosaurus; the settings open on the computer only.
- What each lesson cost, call by call.

**Settings, languages, help**

- Recommended models for each service, from our tests on real notebook pages, with what a lesson or a picture costs; a test for the AI and for the pictures. A free Gemini key works, with an older model.
- The app, its instructions and the add-on in English, French, Spanish, German, Italian and Portuguese (Brazil); the documentation in English and French (https://cchabanois.github.io/notosaurus/).

[Unreleased]: https://github.com/cchabanois/notosaurus/compare/v1.2.1...HEAD
[1.2.1]: https://github.com/cchabanois/notosaurus/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/cchabanois/notosaurus/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/cchabanois/notosaurus/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/cchabanois/notosaurus/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/cchabanois/notosaurus/releases/tag/v1.0.0
