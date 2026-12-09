# AGENTS — viapatrum.org

## Active quality incident — 2026-09-13
Do not restore build_site.py from old commits to add corpus globs. That removed the publication gate and restored 568 held works, including generated scaffolds and false complete translations. Preserve catalogue_quality.py integration and use scripts/ship.sh with mandatory catalogue/browser checks. A larger catalogue is not proof of quality. The specific conflicting upload from Cursor process group 35630 was stopped before completion; source data and other work are preserved. Coordinate through SESSION_HANDOFF.md before changing this builder.

## Maintainer notes

Maintainers: read `AGENTS.local.md` beside this file if it exists. It holds machine rules and is not in the public repo.

## Standing UX rules (read first — every session)

Any agent (Cursor, OpenCode/Nemotron, or human) starting Fathers work must read this section and note/acknowledge these rules in working notes before editing.

1. **Plain English titles.** The public title is the line a reader would type: the H1, the breadcrumb, the Works card, the author-hub row, and the search title. Write that line in English. Do not put a Latin or Greek name in it, and do not tuck the foreign name into an English phrase. Forbidden there: Anaphora, Apophthegmata, Hexaemeron, Praktikos, Cesti, Scholia, Enarration, Octateuch, Recension, and any title that is still De, In, Homilia, or Fragmenta. The traditional name belongs on the Latin or Greek subtitle only. Keep personal names and Bible book names (Zacchaeus, Genesis, Job). Fragments, Homily, Sermon, Commentary, Notes, and Sayings are ordinary English and are fine. Work titles use title case. Name a fragment work Fragments of … or Fragments to …, not a lowercase (fragments) tag and not an em dash. Map both lines in `PUBLIC_ENGLISH_TITLES` and `PUBLIC_LATIN_SUBTITLES` in `scripts/build_site.py`. Check this before every ship.
1b. **Author dates required.** Every public author name used as a heading or list label shows lifespan/floruit next to the name — Authors index, author hubs, and Works catalogue chronology/author-sort group headings (`data/author-dates.json` + `authors.json`). Format: `1572–1641 AD` when known; else `fl. c. … AD` / `c. …–c. … AD`. Use **BC** and **AD**, never CE or BCE. Example: Nemesius of Emesa, fl. c. 390 AD. Authors lists are chronological (earliest first), not A–Z. Do not hide dates on Works and show them only on Authors.
2. **Semiotics.** Nothing that looks clickable/interactive unless it is. No decorative underlines or border-bottom rules under titles that read as hyperlinks. Current-passage cues must not use `text-decoration: underline` on non-links.
3. **Author rail expands like About this text.** Short, high-value researched bios (who / contribution / distinctive belief) — not dumps. Data: `data/author-bios.json`; render via `author_panel()` matching the About accordion. Extend for Reformed tips (Saumur/Frankfurt) as authors ship.
4. **Phone header: one row with a Menu button** (owner 2026-10-18, shipped). On screens 800px and narrower the header shows the brand, a labelled `Menu` button (the word, not a bare icon), search (not on Home, where the Ask box is the search) and the theme toggle; the primary links open under Menu. Menu closes on Escape (focus returns to the button) and on a tap outside. Desktop keeps every primary link visible in the header. Do not swap the `Menu` label for an unlabelled hamburger icon.
5. **Tip→ship quality bar.** Spot-check + visual QA before `scripts/ship.sh`. When only a tip ships, label closeout as tip/partial — never imply whole-work completion.

Do not regress: tip-suffix strip, ESTC/identifiers in About, publication gate + `scripts/ship.sh`.


- Dual product: **Topics** + **Works** + **Explore** timeline. Do not collapse into a topics-only site.
- Canonical data: `~/SaneApps/clients/translations/books/*` — extend books, then rebuild.
- Explore editorial layer: `data/explore/` (claims, stances, contrast, ruptures). Schema in `clients/translations/docs/SCHEMAS.md`.
- Cross-refs: keep `WORK_TOPICS` in `scripts/build_site.py` in sync with `docs/IA.md` and `topics.yml`. Every new work needs topic links + author hub.
- No “Verified only” filter or confidence badges on Topics. Put a short translation-confidence note on each **work** intro.
- Julian (and any post-Nicene corpus) must show an era banner — do not silently call the whole site ante-Nicene only.
- Donate: GitHub Sponsors `MrSaneApps`. Reading and listening on the site stay free, and so does the app. Downloads (Logos Word files, EPUB, PDF, audiobook files) are free too (owner 2026-10-22; the $50 Lemon Squeezy unlock of 2026-10-05 is retired so the Scripture reader can use YouVersion's licences, which forbid paywalls). No donation asks on Scripture pages. Beliefs live inside the Timeline (`/explore/`), never as their own tab.
- Deploy to Cloudflare Pages `fathers-site`; hostname `viapatrum.org` (fathers.saneapps.com 301s there and must keep doing so).
- Withdrawn works: never rely on missing assets alone. `ship.sh` regenerates a `/works/*` Pages Function allowlist (`scripts/generate_works_gate.py`) so custom-domain preservation cache cannot resurrect held URLs.
- Prefer `./scripts/ship.sh` (build → smoke → deploy → print CSS `?v=`).
- **Original English Translation** = no previous complete English translation. Only a documented bibliographic review may enable it in FIRST_ENGLISH_NOTES; inherited metadata flags and absence from ANF are insufficient. No repeated provenance badges on catalogue rows. Details: `/methodology/`.
- Public catalogue gate: merge duplicate work batches, then run `partition_catalogue`. Hold scaffold/contaminated/scope-review entries before generating readers, search, author hubs, or related links. Preserve source files; release named holds only after edition comparison. Passing this gate does not certify fidelity or completeness.
- Works hierarchy: author headings group chronology/author views; title view shows the work first, then author. Dates and section counts remain secondary. Show status only for unfinished translations.
- Never hand-edit `dist/`; only `scripts/build_site.py` + `assets/` (+ data/books), then rebuild. See `docs/DIST.md`.
- Check live visuals after each deploy.
- Read `docs/IA.md` before changing URL structure.
- Build with the translations venv (PyYAML). Agents and test runs build only through `scripts/pkg_build.sh <ROOT>/outputs/pkg-<name>/dist <log>` (absolute dist): one build at a time on the 8 GB Mini, waits for `outputs/build.lock`, refuses under 15 GB free. Delete that dist when done. `build_site.py` and `scripts/ship.sh` take the same lock and floor themselves, so a second build or ship exits BLOCKED instead of filling the disk (2026-10-06: six parallel builds filled it and killed every job).
- Keep the game entry points (nav `Games` → /games/, which lists every game, + the home Games section; owner 2026-10-06) through any redesign. See `docs/GAME_LINKS.md`.

## Every writer is treated the same (owner, 9 Nov 2026)

Via Patrum provides the early church writers; it does not edit them by what later people said about them. Never label a writer by his party or by what a church or council later said of him (heretic, Pelagian, Arian and the like) in commentary capsules, brackets, notes, cards or page copy, and never drop or down-rank a comment or a work for the writer's views. Author bios may state history plainly. Checks: `check_commentary.py` rule 8 and `check_mybible.py` in `~/SaneApps/outputs/viapatrum/commentary-gospels-20261109/`.

## Works reader SOP (permanent)

How every whole work is presented on the site. Do not invent a second reading pattern.

1. **Continuous page.** `/works/<slug>/` is a reader, not a TOC that forces a click per section. Multi-book works get one reader per book (`/works/<slug>/book-N/`) plus a short overview hub.
2. **Thought-chunks, not slices.** Consecutive sections that share a real title merge into one passage (heading + range). Locus-only heads (`Against Julian 1.5.16`, `To Florus 1.3`, `Marriage 2.2.3`, etc.) count as untitled and size-group — reader H2 uses a first-line English snip, not the bare § range as the title. Edition §numbers stay as small gold inline marks and deep-link targets (`#s…`). Biblical locus titles on gospel fragments (`Matthew 1:16`) stay visible in Contents but do **not** merge distinct fragments that share a verse.
3. **Contents = plain English, logical order.** One line per thought. Never list the same title once per micro-section. Summary meta is `N passages · M sections` when they differ. Jump links land on the first § of the chunk. Labels are reader-facing only (e.g. `Matthew 1:16`) — never lead with `CPG … fr.N`. Gospel-fragment Contents (and default reading order) follow chapter then verse, then fragment id as tiebreaker — not raw edition fragment-number order.
4. **Reading headings stay clean.** Section H1/H2 text names the thought or biblical locus. No technical bibliography in titles (`CPG 5206 fr.N …`, witness sigla, edition sigla). Put CPG / fragment / edition / witness detail in **About this text** and/or bottom scholar metadata under the passage.
5. **Text first.** Slim mast (title + one meta line). Sticky left rail holds Contents, Author, Related topics, and a collapsed “About this text” (banners, blurb, confidence, witnesses, and joins). The reading column starts at the first passage with no scroll-past intro stack. On narrow screens the text column comes first; rail follows.
6. **Cite pages remain.** `/works/<slug>/<section>/` stays for citations; its middle nav is “Read continuously” into the reader at that §anchor.
7. **Source panels.** One Greek/Latin `<details>` per thought-chunk (not per slice), labeled with the § range.
8. **New works** must ship through this builder path (`chunk_sections` / `reader_page` in `scripts/build_site.py`). Do not add a one-section-per-page browsing UX.
9. **Witnesses.** “About this text” names the copy-text, other prints checked, and every stretch supplied from another witness. The reading column has no apparatus. A one-line italic cue is used only when a whole stretch is supplied from another witness. Do not call the reading text a manuscript. Do not claim a combination that was not actually done.

## Release evidence

`data/publication-review.json` contains a provisional legacy freeze, never semantic certification. The catalogue tests still hold a work with no loaded scope packet, a provisional legacy hash, and a hand-stamped receipt that is not two model families or does not quote the passage. The live build records that older review shape and leaves a content-clean work or excerpt up, including an unreviewed tail, so the public library stays online. An empty work, reader content errors (printer debris, a repeated phrase, scaffold text), and a review file outside the corpus still hold. Named `FORCED_WITHHOLD` slugs and a work receipt whose hashes do not match stay down. A claim-board `done`, nonempty English, or inherited confidence flag is not publication approval. Do not update legacy hashes to clear a failure.
Use `scripts/ship.sh` only. Inspect every saved view/state image and record its actual verdict before release. The script locks publishing and binds the uploaded copy to the reviewed artifact. Never restore an old builder to add a loader glob.

## Multi-agent coordination (2026-09-23)

Lane/book/area owners: translations docs/OWNERSHIP.md. Before regenerating
data/publication-review.json, hold scripts/manifest_lock.py (acquire with
agent+task, release after). Never hand-merge manifest conflicts: take one
side and regenerate from the current tree. Commit only your own files.

<!-- BEGIN mac-only-mini rule (Grok, Watchdog, 8 Dec 2026) -->
## RULE (Stephan, 8 Dec 2026): the Mini runs Mac-only work
Owner's words: "site build needs to happen on the linux box. only mac related things on mini." and "the mac is old and slow and limited. We need it for mac apps to test them etc but outside of that the new linux box is the workhorse. Run all agents there etc."
- **Mini (8 GB M1):** Xcode builds and tests, iOS/macOS simulators, code signing, notarization, App Store Connect and Setapp uploads, and things that truly need macOS (Keychain-only, TCC, iMessage). Nothing else.
- **sane-local (Beelink, Ubuntu 24.04, 32 GB):** site builds and deploys, recert/translation lanes, agent runtimes and loops (Claude, Codex, agy/Gemini, Spark/Muse, Grok, Cursor), scrapers, watchers, local LLM and audio work. Trigger Mac steps on the Mini from there.
- **Heavy Mac work runs one at a time:** wrap simulator boots, xcodebuild, UI gates and release steps in `ruby scripts/SaneMaster.rb heavy_run --name <label> -- <cmd>` (the Mini heavy lock is a single flock, so only one runs). Never boot a simulator outside heavy_run.
- **Enforced:** `~/.sanemaster/bin/job-run.sh` refuses (exit 0, with a message) any label listed in `~/.sanemaster/linux-only-labels` when it runs on macOS. `SANE_ALLOW_ON_MINI=1` overrides one run.
- Why: on 8 Dec 2026 at 12:55 PM ET the Mini kernel-panicked (launchd assertion) after hours at load 200+, with 7 recert lanes, a site ship and a simulator boot stacked at once (595 processes, about 70 MB free memory).
<!-- END mac-only-mini rule -->
