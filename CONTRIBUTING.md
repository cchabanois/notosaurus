# Contributing to Notosaurus

How to work on Notosaurus: set up a development environment, run the tests, find
your way in the code, add a language and publish a release. For installing and using
Notosaurus, see the [README](README.md).

## Setting up

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --reload
```

Set `NOTOSAURUS_LLM=fake` in `.env` to work on the interface without an API key: the
demo provider returns canned cards whatever the photo, at no cost.

### Developing the add-on

To develop the add-on against this checkout, link it into Anki's add-ons folder and
restart Anki:

```sh
ln -s "$PWD/anki_addon" ~/.local/share/Anki2/addons21/notosaurus
```

The add-on then runs the server from this repository, with its `.venv` and its
`data/` folder.

To build the add-on file: `python3 tools/build_addon.py` → `dist/notosaurus-<version>.ankiaddon`.

## Tests and checks

```sh
.venv/bin/pytest -n auto                                    # on every core (pytest-xdist): about 2 minutes
node --test tests/frontend/*.test.mjs                       # the page scripts' unit tests (no dependency)
.venv/bin/ruff check . && .venv/bin/ruff format --check .   # lint and formatting (pyproject.toml)
```

`tests/frontend/` unit-tests `static/i18n.js`, `app*.js` and `admin.js` as they
ship: the scripts run in a Node `vm` context with the browser globals stubbed and
the real translation files, so the fallback chain, the card preview's escaping,
the settings page's diffing and the like are checked without a browser.

`tests/page/` drives the pages in a real browser (Playwright, headless
Chromium): the page saving as it goes, generating again and undoing, deleting a
lesson, the settings. It is skipped unless Playwright is installed:
`.venv/bin/pip install -r requirements-page.txt`, then
`.venv/bin/python -m playwright install chromium` (or set
`NOTOSAURUS_TEST_CHROMIUM=/usr/bin/chromium` to use the system's Chromium).

`tests/test_real_anki.py` runs the add-on's bridge and the `.apkg` import against
Anki's real engine (the `anki` package, no Anki window). It is skipped unless that
package is installed: `.venv/bin/pip install -r requirements-anki.txt`.

## Dependencies

`requirements.txt` pins every package to an exact version, for every system, with the
SHA-256 of its files: a new release of a library can't break an install (the add-on
installs it on the user's computer), and a file that isn't the one locked is refused. The
direct dependencies are in `requirements.in`; the tests' and the checks' in
`requirements-dev.in`, `-page.in` and `-anki.in`, compiled with the app's own versions. To
change them or update the pins (Dependabot proposes updates every week), with
[uv](https://docs.astral.sh/uv/):

```sh
python tools/lock_requirements.py --upgrade
```

A version is taken only once it is a week old, by this tool and by Dependabot: a package
taken over is usually found out and withdrawn within days. Dependabot's security updates
don't wait; the top of `tools/lock_requirements.py` says how to take such a fix alone.

The figures' Typst packages are pinned in `tools/typst_packages.py` (`PACKAGES`), their
archives in `core/notosaurus_core/typst/`. Dependabot knows no Typst: the "Typst packages"
workflow compares them with Typst Universe every Monday and keeps an issue open while newer
versions exist (`.venv/bin/python tools/typst_packages.py --check` lists them). Each upgrade
is a pull request of its own, judged with the figure bench.

## Architecture

Stack:

- back end: FastAPI + Pydantic;
- front end: Alpine.js, with no build step;
- decks: [genanki](https://github.com/kerrickstaley/genanki), with stable GUIDs so re-importing updates cards;
- QR codes: [segno](https://github.com/heuer/segno).

Each folder has a README with its files: [`app/`](app/README.md), [`core/`](core/README.md),
[`static/`](static/README.md), [`anki_addon/`](anki_addon/README.md), [`android/`](android/README.md),
[`tests/`](tests/README.md), [`tools/`](tools/README.md), [`docs/`](docs/README.md).

The AI and card logic is a package of its own, `core/notosaurus_core`: it never reads
the app's settings, lessons or data folder (the AI configuration and everything else
come in as parameters), so that other programs can use it. A test keeps it that way.

| Path | Content |
|---|---|
| `core/notosaurus_core/llm.py` | card extraction, AI correction and explanations: one interface over the providers |
| `core/notosaurus_core/providers/` | one module per AI service (Gemini, Claude, OpenAI-compatible), and the demo AI |
| `core/notosaurus_core/prompts.py`, `calls.py` | what the AI is told; what every call shares (photos, errors, costs recorded, cards streamed) |
| `core/notosaurus_core/config.py` | the AI configuration: service, model, keys, picture service |
| `core/notosaurus_core/models.py` | cards, decks, diagram masks and frames, AI calls |
| `core/notosaurus_core/tts.py` | edge-tts audio |
| `core/notosaurus_core/pictures.py` | pictures on cards, drawn by an image model |
| `core/notosaurus_core/figure_making.py`, `figures_typst.py` (and its `typst_*.py`), `figure_svg.py`, `figure_labels.py`, `figures.py` | figures: drawn in Typst, one package per family, else as SVG by the AI (its labels and arrows set by the app); cleaned |
| `core/notosaurus_core/diagrams.py` | diagram labels: boxes from the AI, card images with the labels hidden |
| `core/notosaurus_core/recommended.py`, `prices.py` | recommended models, estimated costs |
| `core/notosaurus_core/errors.py` | errors as translatable codes |
| `core/notosaurus_core/files.py` | where the caches go, small file helpers |
| `core/notosaurus_core/relay_api.py`, `core/relay-api-v1.json` | the Notosaurus relay's API (version 1): requests, answers, errors, and its OpenAPI description |
| `app/main.py` | the FastAPI app: paired devices, errors, routers, static files |
| `app/routes/` | the API's routes, one module per topic (prompts, generation, lessons, pictures, Anki, voices, admin, pages); `common.py` their shared helpers, `devices.py` the pairing check |
| `app/lessons.py` | saved lessons, one folder each |
| `app/anki.py` | the notes a lesson gives and the `.apkg` builder (genanki) |
| `app/note_types/` | the Anki note types, one module per family (text with its reverse, typed and dictation variants, diagram, picture, cloze, choice); `common.py` what they share. A note type's fields never change under its name (AnkiDroid can't add a field): changing a family's fields, raise its version in `common.VERSIONS` (its names get " v2", " v3"…) and give its fields in `tests/test_note_types.py`. Their names are in English, the same on every device (`FAMILIES` still knows 1.0.0's French ones, `FORMER_TEMPLATES` their cards) |
| `app/ankiconnect.py` | direct send through AnkiConnect or the add-on's bridge |
| `app/prompts.py` | saved prompts |
| `app/settings.py` | settings (the AI configuration and the app's own), API keys, admin password |
| `app/i18n.py`, `static/i18n.js`, `static/i18n/` | languages |
| `app/storage.py` | data folder, atomic JSON writes |
| `static/` | the phone page and the settings page |
| `static/app.js`, `static/app-*.js` | the phone page: its state and start in `app.js`, its methods by topic (photos, prompts, lessons, cards, the AI correction, diagram labels, pictures, Anki, dictation, children, reports) |
| `static/admin.js`, `static/admin-*.js` | the settings page (and the setup assistant): its state and start in `admin.js`, its methods by section (AI service, pictures, saving, Anki, lessons, phones, password) |
| `android/` | the Android app (Kotlin): the same page in a WebView, its `/api` answered on the phone (lessons, AnkiDroid, the Notosaurus relay); see [android/README.md](android/README.md) |
| `anki_addon/` | the Anki add-on: server launcher and an AnkiConnect-compatible bridge |
| `tools/build_addon.py` | builds `dist/notosaurus-<version>.ankiaddon` |
| `tools/relay_openapi.py` | writes `core/relay-api-v1.json` from `relay_api.py` (run it after changing them; a test checks) |
| `tools/bench.py` | the bench of real lessons: each made again by the test relay's AI (`--local`: by the AI of the app's settings, with this checkout's rules, before they are deployed), its Anki package built and checked (note types, voice and its side, masks, the lesson's `expect.json`); the lessons are private (`notes/bench/lessons`, never committed). Run it before changing a prompt, a rule or a model (~0.50 $ for 22 lessons; `--reuse` checks again for free) |
| `tools/changelog_section.py` | release notes of a version, from `CHANGELOG.md` |
| `tools/play_release.py` | puts a version of the Android app in Google Play, as a draft (run by `google-play.yml` once the version is published) |
| `tools/atlas_fetch.py` | the maps' atlas: pins a release of [notosaurus-atlas](https://github.com/cchabanois/notosaurus-atlas) (its own repository: the packages `notosaurus-atlas` and `notosaurus-atlas-history`) in `core/notosaurus_core/typst/atlas.lock.json`, checked, its version where it is said; the archives themselves are fetched once, never committed (`python -m notosaurus_core.atlas_lock` puts them beside the other packages); `NOTOSAURUS_ATLAS_DIR=<its checkout>` draws with an atlas not released yet |
| `tools/make_icons.py` | the logo images and the icons (home screen, browser), from `assets/notosaurus-logo.png` |

There is no database: everything is plain files under `data/` (see
[Data](README.md#data)). JSON files are written to a temporary file and then renamed,
so a crash never leaves a half-written file.

The AI's output format is always forced with a JSON schema; the user's prompt only says
*what* to extract. Instructions sent to the AI are in English, and the user's prompt
decides the language of the cards.

## Adding a language

Copy `static/i18n/en.json` to `static/i18n/<code>.json` (e.g. `es.json`, `pt-br.json`)
and translate the values. That single file covers:

- the interface;
- error messages;
- the default prompts;
- the add-on's menu.

A test checks that every language has exactly the same keys as English, and another
that every language fits a narrow phone (360 px): no page wider than the screen, no
button or title cut, no placeholder longer than its field. Translations use Anki's own
words (its official translations: deck = *mazo*, *Stapel*, *mazzo*, *baralho*…) and the
school words of the country.

The server never builds sentences: its errors are codes (`llm.overloaded`,
`lesson.not_owner`…) that the page translates.

## User documentation

The user documentation is a website in `docs/`, built with
[Astro Starlight](https://starlight.astro.build) and published on GitHub Pages
(https://cchabanois.github.io/notosaurus/) by the *Documentation site* workflow when a
release is published, from that release's tag: the site describes the version users have, so
a pull request documents its feature with its code, and the page goes online with the release.
A pull request only builds the site, to check it. Two exceptions: `docs/public/relay.json`
(where the relays are, read by every installed app) is always `main`'s, published as soon as
it changes there; and a fix that can't wait for the next release is published by running the
workflow by hand (from `main`, the tag or branch to build as its input). It needs Node.js
only to build the site; Notosaurus itself doesn't use it.

```sh
cd docs
npm install
npm run dev      # http://localhost:4321/notosaurus/, reloads on every change
npm run build    # what the workflow publishes, in docs/dist
```

- Pages are Markdown files in `docs/src/content/docs/`: English at the root, the other
  languages in a folder named after their code (`fr/`, `es/`, `de/`, `it/`, `pt-br/`), with
  the same file names. A page not translated yet shows the English one, with a notice. A
  change to a page goes into every language that has it.
- A language without screenshots of its own uses the English ones
  (`../../../assets/screenshots/en/…`), its alt texts translated.
- The sidebar, the languages and the site's settings are in `docs/astro.config.mjs`.
- Use the interface's own words, in each language (`static/i18n/<lang>.json`), and Anki's.
- The app links to pages of the site with `$docs('page')` (the "?" at the end of some section
  titles), in the page's language: keep those page names when renaming a page.
- The image shown when the site's address is shared, `docs/public/og.jpg`, is made from
  `docs/demo/og-image.html`.

### Screenshots

The screenshots in `docs/src/assets/screenshots/<lang>/` are taken by
`tools/docs_screenshots.py`, from demo lessons stored in `docs/demo/<lang>/lessons/`
(made from the pages in `docs/demo/inputs/`, no personal data). Retake them whenever the
interface changes; it needs Playwright (`requirements-page.txt`) and makes no AI call:

```sh
.venv/bin/python tools/docs_screenshots.py shoot                # every language
.venv/bin/python tools/docs_screenshots.py shoot --lang fr
```

For a new language, make its demo lessons once with a real AI (a few cents; the API keys
are read from `--settings` and never written to the repository), then take its screenshots:

```sh
.venv/bin/python tools/docs_screenshots.py generate --lang es --settings data/settings.json
```

The script runs Notosaurus as in the add-on, with a fake Anki (profiles Léa and Paul) and a
fake API key, so no real key or name appears in the screenshots. A new language also needs
its entries in `LESSONS`, `INSTRUCTIONS` and `CORRECTION_TYPED` in the script, and its
`docs/demo/inputs/*.<lang>.html` pages.

## Pull requests

`main` is protected: every change goes through a pull request. Each pull request says what
it changes under a `## Changelog` heading of its description, in
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/)'s subsections, one bullet per
entry:

```markdown
## Changelog
### Added
- 💾 **Back up or move my lessons** (the settings): every lesson in one file…
### Fixed
- A licence key refused is no longer kept.
```

Once the pull request is merged, the *Changelog* workflow puts these entries under
**Unreleased** in [CHANGELOG.md](CHANGELOG.md) (`tools/changelog_add.py`, from the squash
commit's message) and pushes them, on `main` as it is then (`tools/changelog_push.sh`: another
merge landed meanwhile, it adds them again on top). Should a run fail all the same, run the
workflow by hand (*Actions → Changelog → Run workflow*) with the merged pull request's squash
commit. No pull request edits `CHANGELOG.md` itself: two of them
never conflict on it, and none is rebased, nor tested again, for a line of changelog. A pull
request that changes nothing worth telling (a dependency update, a typo) is labelled
`no changelog`; the *Changelog check* workflow asks for one or the other, and refuses entries
edited by hand under **Unreleased**. To rework them anyway (too long, two to merge, a wording),
a pull request labelled `changelog` may: it is the one case where two pull requests can meet
on the file, so keep it short-lived. The release pull request, labelled `release`, renames
**Unreleased** and is the natural moment to tidy a version's entries as a whole.

The workflow pushes to `main` with a deploy key: a key pair whose public key is a deploy key
of the repository with write access, whose private key is the secret `CHANGELOG_DEPLOY_KEY`,
and with *Deploy keys* among the bypass actors of `main`'s ruleset.

## Contributor License Agreement

Before your first pull request can be merged, you sign the
[Contributor License Agreement](CLA.md) once, by posting this comment on the pull
request:

> I have read the Notosaurus CLA (version 1.0) and I agree to it.

The pull request template reminds you. The maintainer checks the comment before
merging; it covers all your later contributions too.

Why: Notosaurus is open source under the [AGPL-3.0](LICENSE), and it will stay so. The
agreement also lets the maintainer offer Notosaurus under other terms where the AGPL
doesn't fit, for instance in an app store or as a hosted service, which helps fund its
development. In exchange, the agreement promises that every contribution stays
available as open source in this repository. You keep the copyright of your work and
remain free to use it however you like.

## Releasing

The version lives in one place, `pyproject.toml` ([semantic versioning](https://semver.org/)).
The server reads it (shown at the bottom of ⚙️), the add-on build writes it into
Anki's add-on list, and the Android app takes it as its own (`versionName`, and a
`versionCode` made from it).

`pyproject.toml` holds the version being prepared. After every merge on `main`, the
*Draft release* workflow keeps a draft GitHub release `vX.Y.Z` up to date: the add-on
built from `main`, and the **Unreleased** section of [CHANGELOG.md](CHANGELOG.md) as notes.

1. Every pull request's entries land under **Unreleased** once merged (see
   [Pull requests](#pull-requests)).
2. To release, open a pull request that renames **Unreleased** to `[X.Y.Z] - yyyy-mm-dd`
   (keep an empty **Unreleased** above it, and update the links at the bottom), and
   freezes the relay's API this version's Android app speaks:
   `cp core/relay-api-v1.json core/relay-api-releases/X.Y.Z.json`. From then on, a test
   (`tools/relay_compat.py`) refuses any change to the relay's API that would break it:
   within `/v1` the API only grows (new routes, optional fields); a change that can't be
   one goes in a `/v2` beside it. It also writes what's new
   for Google Play, `android/play/whatsnew/X.Y.Z/<locale>.txt`: one short text (500 characters
   at most) per language of the listing. Once merged, the draft shows the changelog's notes.
3. Review the draft on GitHub (*Releases*) and click *Publish release*: GitHub creates
   the tag `vX.Y.Z` on that commit. The *Google Play* workflow then waits for the maintainer's
   approval, and puts the app (`notosaurus-X.Y.Z.aab`) in the production track as a **draft**:
   send it for review from Play Console. *Run workflow* only checks its access to Google Play.
4. Upload the add-on to AnkiWeb, with the description kept in [docs/ankiweb.md](docs/ankiweb.md)
   (check that it still matches what Notosaurus does).
5. In the next pull request, set the next version in `pyproject.toml` (until then, the
   draft isn't updated).
