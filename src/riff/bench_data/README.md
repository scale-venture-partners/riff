# Benchmark data

| File | Source | License |
|---|---|---|
| `strunk1918.jsonl` | Strunk, *The Elements of Style* (1918), Project Gutenberg #37134. 23 pairs hand-picked from rules 10-13 and 15, each mapped to the riff rule it teaches. Quoted examples are shortened to the first alternative where the book gives several. | Public domain (US) |
| `plainlanguage.jsonl` | 35 PlainLanguage.gov before/after pairs (short web text, handbooks, regulations, brochures; 8 to 400 words a side), GSA/plainlanguage.gov at the commit recorded in each row. Regenerate with `scripts/build_plainlanguage.py`. | CC0 (US government work) |

Downloaded to `~/.cache/riff/bench` at run time, not vendored (Wikipedia text is CC-BY-SA):

- Featured Article leads, from the MediaWiki API.
- WikiEvolve (De Kock and Vlachos, ACL 2022): per article, a revision labeled with a cleanup tag (`pos`: `{{advert}}`, `{{peacock}}`, `{{weasel}}` or `{{fanpov}}`) and a later revision after editors rewrote it (`neg_post`). The 72 MB archive
  comes from the authors' GitHub repo, which has no license file; the text is Wikipedia's. The suite needs
  `mwparserfromhell` (`pip install riff-lint[bench]`) to strip wikitext.

## Cited by the rules but not usable here

Williams, Minto, Garner, Zinsser, Ogilvy, Bly, McKee, Field, Oliver, Fry, Hargis, Noonan, Block, Clark & Mayer,
Heath & Heath, Duarte, Alley, the AP Stylebook, and the 1959-and-later editions of Strunk & White are copyrighted.
Their examples are not copied into this repo. JEV503 (weak intensifiers) comes from White's later additions, so it has
no public-domain Strunk examples beyond the one `very` / `rather` pair in rule 11.

## Dev and test halves

`python -m riff.bench` reports on the `test` half by default. Each item's half is a hash of its id, so it never
moves. Tune rules on `--split dev`; report on `--split test`. The first rules were written and the first runs looked
at before the split existed, so the split protects future tuning only. riff's questions and thresholds were tuned
on Jev, so thresholded findings favor it; compare models on rank (the strongest-rule and win-rate columns).

## What the labels mean

A label comes from the source (a textbook's "before" and "after", a community's Featured Article promotion),
never from a model. A textbook "after" fixes one flaw; it is not certified as good writing overall.

## Considered and not used

- GCDC (Grammarly, emails, Yahoo Answers, Yelp, with human coherence ratings): access is by request and needs the
  Yahoo Answers license first.
- CLEAR (CommonLit, teacher-rated readability): CC BY-NC-SA, and it measures ease of reading rather than quality.
- SEC Plain English Handbook (public domain before/after pairs): sec.gov rate-limited the fetch, so it is not
  included.

## Next

- Google's developer documentation style guide is CC-BY 4.0 and pairs "Recommended" with "Not recommended". Few
  pairs map to a riff rule (active voice, excessive claims, tone), so it is a small add rather than a suite.
- Original minimal pairs for the rules whose sources are cite-only.
- Email, memo, marketing and slide-deck pairs: no public-domain or openly licensed source found yet.
- WikiEvolve's `autobiography` tag is in the same archive and not used yet.
