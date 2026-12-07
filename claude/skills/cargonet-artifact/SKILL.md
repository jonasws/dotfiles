---
name: cargonet-artifact
description: Build and publish CargoNet-branded pages (HTML artifacts, Atlassian Artifacts, Confluence pages, research write-ups) that follow CargoNet_Designmanual_2023 and answer readers' questions up front. Use whenever a page, report, artifact, dashboard or findings write-up is made for CargoNet colleagues or partners (Bane NOR, Vy), from any repo under ~/CNOPS, ~/CX or ~/CN-TERMINAL, or when asked to "make it look like CargoNet". Not for Vy-branded material.
---

# CargoNet artifact

Pages for CargoNet should look like CargoNet (not Vy teal, not a generic AI look) and be thorough
enough that readers do not come back with questions. This skill owns both: the brand rules and the
page structure. It adds to the artifact-design skill; where they conflict, this skill's brand
rules win, except on where to publish: a CargoNet page goes to Atlassian with `twg`
(see "Where to publish"), never to claude.ai through the `Artifact` tool, even though
artifact-design is written for that tool.

## Brand rules (CargoNet_Designmanual_2023.pdf, in this folder)

CargoNet is a Vygruppen company and uses Vy's fonts and colours, with a reduced palette.

| Colour | Hex | Use |
|---|---|---|
| Vy oransje (Pantone 151) | `#DF8200` | Main accent, "Net" in the logo |
| Vy sort / mørkegrå | `#383E42` | Text; dark backgrounds |
| Vy gul (Pantone 113) | `#FAE053` | Accent on dark backgrounds (logo on dark) |
| Vy lyseblå (Pantone 651) | `#A7B7CD` | Secondary |

Tints are allowed. Contrast rules (manual p. 11):
- White text on orange or lyseblå only at large sizes. Small orange-ish text uses russet `#84441F`.
- Gul always takes dark grey or black text, never white.
- Mørkegrå always takes white text.

Type: Vy Sans Regular and Bold only; no Vy Display. Shared and Office documents use **Arial**, so
artifacts use Arial (Bold for headings). Vy Sans is licensed; inline it (font files in
`cnops-connect-webapp/node_modules/@vygruppen/spor-design-tokens/assets/fonts`) only for
internal pages.

Logo: use `assets/cargonet-logo.svg` inline (Spor's `CargonetLogo`, the one Connect uses), or
`assets/cargonet-pictogram.svg` for the checker-square mark alone. "Net" and the mark are orange;
"Cargo" takes `currentColor`, which `.cn-logo` sets to `--logo-text` (mørkegrå on light, white on
dark). Never redraw or recolour it. The manual's yellow-"Net" variant is for photos; there is no
file for it here.

Layout signature: a thin strip of four small labels in columns (CargoNet logo · context · topic · date
or page), generous white space, left-aligned text. Plain and factual: no gradients, no shadowed
cards, no display headline, no emoji markers.

Colours on the page: Connect Webapp's, not a palette of our own. `assets/cargonet.css` holds
Spor's CargoNet theme (`@vygruppen/spor-design-tokens` `tokens/color/cargonet.json`, aliases in
`alias.json`, hex in `palette.json`; Connect: `app/theme.ts` → `themes.CargoNet`), resolved to hex.
Dark mode follows the OS through `color-scheme: light dark` and `light-dark()` per token;
`data-theme="light"|"dark"` on `<html>` pins one. Dark mode uses Spor's orange tints
(champagne, rajah), not yellow. Status tags are Spor badge pairs (`text.X` on `surface.X`).
When adding a colour, take the Spor token for it and note its name in a comment.

Start every page from `assets/page-template.html` (logo strip included) with `assets/cargonet.css`
pasted into its `<style>`.

## Page structure (findings and research)

Answer first; everything after it is for readers who want to check.

1. **Kort fortalt**: the answer and the decision needed, with an owner.
2. **The questions as asked**, each with a direct answer and a tag: verified in data, inferred,
   or not checked.
3. **Glossary** before first use, with a "who owns it" column.
4. **Data source**: file names, export times, ranges, filters; say what is broken or missing.
5. **Findings**: tables, one row per subject, the subject named in every row; link Jira keys and
   journey ids.
6. **Examples**: XML or code in collapsed `<details>`, one line on what to look at.
7. **Caveats**, **open questions** (numbered, each standalone), **next steps** (owner, Jira link).
8. **How to reproduce**, collapsed.

Language: Norwegian prose with domain terms verbatim (AGENTS.md "Writing Norwegian" and the house
language in `~/CNOPS/CLAUDE.md`); the Jira issue's own wording is the glossary. Tone from
design.vy.no språkprofil: saklig, presis, rett på sak.

## Where to publish

Publish with `twg artifacts file create`, not the `Artifact` tool: claude.ai pages cannot be
opened by colleagues. Preview locally (open the HTML file, or `--access private`) while
iterating. Use the `Artifact` tool only when the user asks for claude.ai by name.

| Audience | Publish as |
|---|---|
| CargoNet / Vygruppen colleagues (the default) | `twg artifacts file create page.html --site vygruppen --description "…" --thumbnail page.png --access private`, review, then `--access open`; embed its link as a Smart Link in a Confluence page (`twg confluence content create … --format html`) and link that from the Jira issue |
| External parties (Bane NOR) | Short email or PDF: the ask and examples only, no background |

Atlassian Artifacts: single self-contained HTML, no localStorage/sessionStorage, some JS disabled.
Inline `<style>` and inline SVG render as written, and the page follows the viewer's dark mode.
Pass `--site`: twg's default site is not necessarily Vygruppen's. For `--thumbnail`, screenshot the
page top in headless Chrome (`--headless=new --screenshot=page.png --window-size=1100,700`) or use
`qlmanage -t -s 512 -o <dir> page.html`.
Mermaid does not render in Confluence or Jira without a Marketplace app; pre-render to SVG.
