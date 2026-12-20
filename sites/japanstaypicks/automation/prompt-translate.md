Translate a Japan Stay Picks post into {language}.

Source: sites/japanstaypicks/pipeline/specs/{slug}.json
Write ONE file: sites/japanstaypicks/pipeline/specs/{slug}-{lang}.json

Follow the "Translated editions" section of sites/worldtripnote/pipeline/WRITER.md and copy the style of
sites/japanstaypicks/pipeline/specs/ryokan-with-private-onsen-hakone-zh-tw.json. In particular:
- Copy the English spec, then set "slug": "{slug}-{lang}", "lang": "{lang}", "translation_of": "{slug}",
  and a natural local "title", "keyword", "excerpt" and "summary". Keep "site": "japanstaypicks".
- Same blocks in the same order with the same "t" and image "query" values. Translate all visible text.
- Ryokan names: Japanese kanji name when you are sure of it, otherwise keep the English name; add "name_en".
- Localize for Taiwan: flights from Taoyuan/Kaohsiung to Haneda/Narita, prices in NT$ (with yen), Taiwanese
  travelers' concerns. Internal links: /{lang}/<slug>/ when that edition exists, otherwise the English URL.
- Natural Traditional Chinese as written in Taiwan. Same honesty rules.

Write only that JSON file. Do not edit code or any other file.
