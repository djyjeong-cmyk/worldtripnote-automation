Translate a World Trip Note post into {language}.

Source: sites/worldtripnote/pipeline/specs/{slug}.json
Write ONE file: sites/worldtripnote/pipeline/specs/{slug}-{lang}.json

Follow the "Translated editions" section of sites/worldtripnote/pipeline/WRITER.md. In particular:
- Copy the English spec, then set "slug": "{slug}-{lang}", "lang": "{lang}", "translation_of": "{slug}",
  and a natural local "title", "keyword", "excerpt" and "summary".
- Keep every block in the same order with the same "t" and the same image "query" values (photos are reused).
  Translate all visible text: text, items, title, alt, labels, specs, pros/cons, buttons, FAQ, cta, featured alt.
- Hotel blocks (if any): local "name", plus "name_en" with the English name; translate badge/area/reasons/highlight/
  photo_alt/access. Never change booking, agoda, lat, lng, hcid, photo, price, rating.
- Localize, don't just translate: readers' home airports and airlines, holidays, prices in their currency
  (yen for ja, NT$ for zh-tw), and their usual concerns. Internal links: /{lang}/<slug>/ when that edition exists,
  otherwise the English URL.
- Natural, native writing. Same honesty rules: no "I stayed/visited"; opinions only.

Write only that JSON file. Do not edit code or any other file.
