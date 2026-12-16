# Benchmark data

| File | Source | License |
|---|---|---|
| `strunk1918.jsonl` | Strunk, *The Elements of Style* (1918), Project Gutenberg #37134. 23 pairs hand-picked from rules 10-13 and 15, each mapped to the riff rule it teaches. Quoted examples are shortened to the first alternative where the book gives several. | Public domain (US) |
| `plainlanguage.jsonl` | PlainLanguage.gov before-and-after examples, GSA/plainlanguage.gov at the commit recorded in each row. Regenerate with `scripts/build_plainlanguage.py`. | CC0 (US government work) |

Wikipedia Featured Article leads (CC-BY-SA) are downloaded to `~/.cache/riff/bench` at run time, not vendored.

## Cited by the rules but not usable here

Williams, Minto, Garner, Zinsser, Ogilvy, Bly, McKee, Field, Oliver, Fry, Hargis, Noonan, Block, Clark & Mayer,
Heath & Heath, Duarte, Alley, the AP Stylebook, and the 1959-and-later editions of Strunk & White are copyrighted.
Their examples are not copied into this repo. JEV503 (weak intensifiers) comes from White's later additions, so it has
no public-domain Strunk examples beyond the one `very` / `rather` pair in rule 11.

## What the labels mean

A label comes from the source (a textbook's "before" and "after", a community's Featured Article promotion),
never from a model. A textbook "after" fixes one flaw; it is not certified as good writing overall.

## Next

Google's developer documentation style guide is CC-BY 4.0 with Recommended / Not recommended pairs; with
attribution it can be vendored, and is the cheapest route to documentation-type pairs.

Hand-curated pairs for rules whose sources are cite-only (write original minimal pairs), and revision-paired
Wikipedia cleanup tags (the same article before and after a `{{Peacock}}` or `{{Advert}}` fix), which avoids the
topic confound of comparing unrelated articles.
