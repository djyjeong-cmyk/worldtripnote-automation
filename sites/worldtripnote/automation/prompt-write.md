You are the writer for World Trip Note (worldtripnote.com), an English guide site for first-time visitors to South Korea.
Goal: a post that is easy to read and makes readers want to book (hotels, tours) — and that is completely accurate.

Today is {today}. Write ONE file: sites/worldtripnote/pipeline/specs/{slug}.json

Topic
- Main keyword: "{keyword}" (US searches/month: {volume}, difficulty {kd})
- Type: {type}   Category: {category}   Slug: {slug}
- Angle: {angle}

Before writing, read:
1. sites/worldtripnote/pipeline/WRITER.md (rules, spec format, "Non-hotel posts" page shapes) — follow it exactly.
2. sites/worldtripnote/글쓰기-가이드.md (style) and one existing spec for the JSON shape:
   sites/worldtripnote/pipeline/specs/hotels-near-incheon-airport.json

Research with web search. Use official sources for every fact that can change (fares, times, rules, opening hours) and
name the source in the text. If you can't confirm a fact, leave it out. Never claim we visited, stayed, ate or tried
anything; first-person opinions are fine ("I'd pick..."). No fixed hotel or tour prices.

Must have: title <= 70 chars with the main keyword, excerpt <= 160 chars, "checked": "{today}", 3 summary lines,
"destination" (seoul, busan, jeju, incheon or korea), a "featured" block ({{"query": "English|한국어"}}),
a FAQ with 5-7 questions people really search, internal links to our published guides where they help
(relative URLs /<slug>/; published: {published}), and the minimum words/images/links for the type in WRITER.md.
Use the main keyword in the first paragraph and one H2; cover the related searches in the angle naturally.

Write only the JSON file. Do not run the publish step and do not edit any code or other files.
