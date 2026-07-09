# Lexicon product strategy

This document describes the product-level dictionary model for Slovoboj. The
low-level build policy remains documented in `docs/lexicon-policy.md`.

## Public profiles

The app exposes three dictionary profiles:

| Profile | Role | Intended use |
|---|---|---|
| `standard` | Default official game lexicon | Normal games; conservative acceptance; no proper names or toponyms |
| `strict` | Stricter public fallback | Serious play when the local standard profile is unavailable |
| `beta` | Wide playtest lexicon | Finding disputed words and gaps; not authoritative |

Legacy API values are still accepted for compatibility:

| Legacy value | Current profile |
|---|---|
| `v1` | `standard` |
| `competition` | `strict` |
| `home`, `home_beta` | `beta` |

## Standard profile

`standard` is the product cornerstone. It is not presented as a one-to-one copy
of any third-party dictionary. It is a versioned game lexicon with a documented
policy, reproducible build inputs, and reviewable overrides.

Rules for `standard`:

- false accepts are treated as more damaging than false rejects;
- personal names and geographic names are excluded;
- common-word homographs may be accepted only when the common-word use is
  explicitly documented;
- ktetic/common adjectives such as forms meaning Serbian, Danubian, or Belgrade
  are handled as common words when they are orthographically standard;
- every manual accept/reject must be recorded through the override pipeline.

The local reference-filtered SQLite index may be used as the private local
implementation of `standard` during development. Generated local artifacts stay
under `.local/` and must not be committed or redistributed.

Decision (2026-07-09): the production/public default stays `strict`, because
the current `standard` implementation is a Matica-derived local artifact that
must not be distributed (see `docs/source-and-license-audit.md`). `strict`
quality is raised instead through the homograph review pipeline
(`scripts/classify_ambiguous_homographs.py` → review HTML →
`scripts/apply_homograph_decisions.py`) and in-game word reports
(`scripts/export_word_reports.py`). `standard` and `pravi` remain local-only
profiles.

## Proper names and toponyms

Proper names and toponyms are not part of the core standard lexicon. Examples:
personal names, city names, country names, river names, clubs, brands, and
institutions are rejected unless the same spelling is independently accepted as
a common word.

The product can still support names and places through separate modes:

- geography or sports challenges;
- bonus categories for a normal valid word that also matches a theme;
- private custom games with explicit dictionary rules.

Those modes should not change the meaning of `standard`.

## Themed play

Themed content should be implemented as challenges or bonus layers, not as
parallel default dictionaries. A theme can award extra points or provide a
special objective when a word belongs to the selected category, while the base
word must still be valid in the active core lexicon unless the mode explicitly
says otherwise.

This keeps the main game credible while leaving room for custom play.
