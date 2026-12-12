# World Trip Note: writer brief (for Claude / Codex)

You write ONE file: `specs/<slug>.json`. Code does the rest (photos, links, maps, design, QA, draft upload).
Read `../글쓰기-가이드.md` (style) and `../레퍼런스-수익구조.md` (what top sites do) first.

## Hard rules
1. **No invented experience.** Never write that we stayed, slept, ate, booked or visited anywhere.
   Write from research: "Rooms here are…", "Guests often mention…", "It's a 3-minute walk to…".
2. **No invented facts.** Check every hotel's current name (hotels get renamed, e.g. Lotte Hotel Seoul became
   The Grand Lotte Seoul in Aug 2026) and give its exact Booking.com page slug: a name search often shows
   other hotels first, so QA fails without it. Every hotel must exist and be in the stated area. Check names on the hotel's
   official site or a booking site before using them. Transport facts (bus numbers, lines, times)
   must come from official sources (KTO, Korail, Seoul Metro, Incheon Airport, airport limousine sites).
   If you can't verify something, leave it out.
3. **No fixed prices** for hotels or tours. Use the live map, or relative words (budget / mid-range / luxury).
4. Plain, friendly US English for first-time visitors. Short paragraphs (2–4 sentences). Answer first.
5. Title ≤ 70 chars, excerpt ≤ 160 chars, 3 summary lines.

## Article types and minimums (QA fails below these)
| type | words | images | affiliate links | live maps |
|---|---|---|---|---|
| where-to-stay | 3500 | 20 | 60 | 3 |
| hotel-list | 3000 | 18 | 60 | 1 |
| tour-compare | 2500 | 12 | 25 | 0 |
| itinerary | 3000 | 18 | 30 | 1 |
| comparison | 2000 | 6 | 12 | 0 |
| how-to | 1800 | 8 | 6 | 0 |

Hotel cards get an Agoda button (found and checked automatically) plus a Booking.com button.
Stay22 Lift turns both into affiliate links on the live site (Agoda, Booking.com, Expedia, Hotels.com,
Trip.com, KAYAK, Vrbo, GetYourGuide are enabled). Affiliate links come from: hotel cards (name + button), Top picks, compare cards, and the first
mention of each hotel name in paragraphs (auto-linked). So name hotels in the text, too.

## Page shape that converts (copy for stay/hotel posts)
1. Answer paragraph (who should stay where) → 1 more paragraph → `tip` "How we chose"
2. `picks` (5–8 "Best for …" lines, first = best overall)
3. `compare` cards (areas or hotels)
4. One H2 per area/hotel group: `img` → paragraph → `ul` (Subway / From the airport / Good for / Watch out for)
   → `img` → H3 "Hotels to check in X" → 2–4 `hotel` → `map`
5. H2 "Tips for booking…" → `ul`
6. `faq` (5–7 real questions people search) → `toolkit`

## Spec format
```json
{
  "slug": "hotels-in-myeongdong",
  "title": "Best Hotels in Myeongdong, Seoul: Where to Stay by Budget",
  "type": "hotel-list",
  "category": "stay",               // stay | tour | transport | essentials | itineraries | things-to-do
  "destination": "seoul",
  "keyword": "hotels in myeongdong",
  "checked": "2026-12-12",
  "excerpt": "≤160 chars, used as meta description",
  "summary": ["line 1", "line 2", "line 3"],
  "cta": {"label": "Compare hotels in Myeongdong", "search": "Myeongdong, Seoul",
          "button": "See Myeongdong hotels", "note": "Prices change daily; check your dates."},
  "featured": {"query": "Myeongdong|명동", "alt": "…"},
  "blocks": [
    {"t": "p", "text": "HTML allowed: <strong>, <em>, <a href>"},
    {"t": "h2", "text": "…"}, {"t": "h3", "text": "…"},
    {"t": "ul", "items": ["<strong>Subway:</strong> …", "…"]},
    {"t": "tip", "type": "info|tip|warn", "title": "How we chose", "text": "…"},
    {"t": "picks", "title": "Short on time? Our top picks", "items": [
      {"icon": "🏆", "label": "Best overall", "hotel": "Exact hotel name used in a hotel block"}]},
    {"t": "compare", "title": "…", "items": [
      {"name": "Myeongdong", "label": "Best for first-timers", "best": true, "search": "Myeongdong, Seoul",
       "specs": {"Airport": "…", "Subway": "…"}, "pros": ["…"], "cons": ["…"], "button": "See Myeongdong hotels"}]},
    {"t": "hotel", "badge": "Luxury|Mid-range|Value|Hanok stay|Family", "name": "Exact name",
     "booking": "REQUIRED Booking.com slug, e.g. l7-myeongdong-by-lotte (from booking.com/hotel/kr/<slug>.html)",
     "agoda": "optional Agoda slug if auto-match fails",
     "lat": 37.5613, "lng": 126.9870,          // REQUIRED, from the Booking page map; walk time to the nearest station is computed
     "price": "$ | $$ | $$$ | $$$$",          // REQUIRED ($ < ~$80, $$ ~$80-150, $$$ ~$150-250, $$$$ > $250)
     "rating": "8.8",                          // Booking.com guest score on the "checked" date
     "highlight": "Next to Myeongdong Station, rooftop bar",   // REQUIRED, 2-6 words for the table
     "photo": "https://cf.bstatic.com/xdata/images/hotel/max1024x768/<id>.jpg?k=<key>",  // REQUIRED room photo
     "photo_alt": "A double room at L7 Myeongdong by Lotte", "area": "street / landmark", "reasons": ["3 short lines"]},
    {"t": "map", "name": "Myeongdong", "lat": 37.5636, "lng": 126.9850, "zoom": 15},
    {"t": "img", "query": "English search|한국어 검색어", "alt": "What is in the photo, place name"},
    {"t": "faq", "title": "… FAQ", "items": [{"q": "…?", "a": "…"}]},
    {"t": "hotel-table"},   // REQUIRED for hotel posts: at-a-glance table built from the hotel blocks
    {"t": "toolkit"}
  ]
}
```

## Hotel facts (what makes readers book)
Every hotel needs checkable specifics, not adjectives: nearest station (computed), price level, guest rating,
and 2-3 concrete facilities from the Booking.com facility list (pool, spa, rooftop bar, laundry, family rooms).
Never claim a facility that is not on the hotel's official site or Booking.com page. Rewrite in your own words;
never copy Booking.com description text.

## Photos
`img.query` = "English|한국어". Korean finds Korea Tourism Organization photos (best quality);
English finds Wikimedia Commons. Use concrete places ("Myeongdong Cathedral|명동성당"), not moods.
Alt text describes what is actually in the photo. Credits are added automatically.
Only use photos that help the reader decide (the neighborhood, landmarks next to the hotels, transport).
No filler: a photo that is only loosely related lowers trust. After `photos`, open build/<slug>/picks.jpg and
fix any alt text that does not match the picture.

## Run
```
python3 wtn.py all specs/<slug>.json     # photos -> render -> qa -> draft (stops if QA fails)
```
Fix every FAIL in the spec and run again. Never edit the rendered HTML by hand.

## Keeping hotel posts fresh (every 30 days, and before each republish)
Booking.com blocks plain HTTP clients, so facts are collected in the browser:
1. `python3 wtn.py slugs specs/<slug>.json` prints `const SLUGS = [...]`.
2. On a booking.com tab (Claude in Chrome), run that line plus `booking_facts.js`, then read
   `window.__c` five lines at a time and save every line to a facts.txt file.
3. `python3 wtn.py refresh specs/<slug>.json facts.txt` updates ratings and the "checked" date, and prints
   FLAG lines for closed or redirected pages, renames, moved map pins, ratings that moved 0.3+ and
   pool/spa/fitness/parking claims no longer in Booking's facility list. Fix every FLAG in the text
   (ratings quoted in sentences are not rewritten automatically), then render, qa and publish.
Hotel maps: `{"t": "map", "name": "Myeongdong", "hotels": "section"}` shows only that H2 section's hotels
(needs `hcid`, the Booking hotel id); `"hotels": "all"` shows every hotel in the post. Put one "all" map
right after the hotel-table.

## Hotel room photos
Every hotel card needs a real room photo (owner decision, Dec 2026: use the hotel's own photos).
Take it from the hotel's Booking.com gallery: on a booking.com tab, fetch `/hotel/kr/<slug>.html` and read the
`xdata/images/hotel/.../<id>.jpg?k=<key>` URLs; pick a bright, landscape guest-room photo (not a sign,
amenity close-up or watermarked shot) and use the max2048x2048 size.
**No text on hotel photos (owner rule).** Grid thumbnails crop the edges, so check every pick at full aspect
(contact sheet of build/<slug>/img). If every room photo has a text banner, cut it off with
`"photo_crop": [left, top, right, bottom]` (shares, e.g. [0, 0.1, 0, 0]) and check the result. `wtn.py photos` downloads it and the
card shows it. Never use photos from personal blogs (Naver, etc.).
Featured image of a hotel post: a hotel photo, not a street scene. Pick the most striking exterior or room
shot of a recommended hotel (ideally with a landmark in view) and set
`"featured": {"url": "<max3000 Booking photo URL>", "alt": "...", "credit": "Photo: <hotel>"}`.

## "The good and the not-so-good" + "My take" (every hotel)
Order for every hotel: card (photo, name, buttons) -> intro paragraph -> "The good and the not-so-good" paragraph -> {"t": "take", "text": "..."} (rendered as a highlighted "My take:" box).
After the intro add one paragraph built from real reviews: on a booking.com tab, read the hotel page's
review subscores (`[data-testid="review-subscore"]`) and the embedded `"positiveText"` / `"negativeText"` reviews.
Write it in your own words (never quote reviews): 2-3 concrete things guests praise, 1-3 honest downsides,
then a separate `{"t": "take"}` block with who should book it (no label in the text; it is added). First person is fine for opinions
("I'd book this for a first trip"); never claim we stayed, ate or tried anything.
When a hotel is added, re-check every "highest / top / joint-highest" claim in the post.

## Translated editions (Japanese first)
A translation is its own spec: `specs/<slug>-ja.json` with `"lang": "ja"`, `"translation_of": "<english slug>"`,
`"slug": "<english slug>-ja"`. It reuses the English post's uploaded photos (no photos step), so keep the same
blocks and image queries; translate text, alt text, badges, areas, reasons and map names.
- Hotel blocks: `name` in the local form (katakana for ja), plus `"name_en"` with the English name (Agoda lookup).
- Localize, don't just translate: airports the readers fly into (Gimpo for Japan), local holidays
  (Golden Week, Obon, New Year), prices in their currency, concerns of that market (bathtubs, Japanese chains).
- Same honesty rules: no "I stayed"; first-person opinions only. QA checks Japanese first-hand claims too.
- `python3 wtn.py render|qa|publish specs/<slug>-ja.json`. The theme serves it at /ja/<english slug>/,
  adds hreflang both ways, a language switch, `lang="ja"` and Japanese interface text.
  Booking/Agoda links switch to their Japanese pages automatically.
- Roll out one language at a time; check indexing for 2-4 weeks before adding the next (zh-TW, th, vi, id).

## Hotels outside central Seoul (airport, Incheon, Busan…)
- `"agoda_city": "incheon-kr"` at spec level when hotels are not in Seoul (Agoda page lookup uses it; default `seoul-kr`).
- `"access": "Free shuttle from T1 and T2"` on a hotel replaces the computed walk-to-subway line in the card and table
  (the table column becomes "Getting there"). Use it when guests don't walk to a station (shuttle hotels, airside transit hotels).
- Add any new stations to `stations.json` (AREX airport stations are there).

## Non-hotel posts (how-to, comparison, itinerary, list, attraction)
Same hard rules (no invented experience, no invented facts, no fixed prices for hotels/tours, plain US English).
Facts that change (fares, opening hours, train times, visa rules) must come from an official source checked today
(KTO / VisitKorea, Korail, Seoul Metro, AREX, Incheon Airport, T-money, Korea Immigration, K-ETA). Name the source in
the text ("according to Korail"). If an official page can't be reached, leave the number out and tell readers where to check.
Prices of everyday items (adapter, card fee, ticket fare) may be given only from the official source, with the month ("as of Dec 2026").

Page shapes that convert:
- **how-to** (one task, e.g. airport to Seoul): answer paragraph (the best option in one sentence) -> `tip` "Quick answer"
  -> one H2 per option/step with `ul` facts (time, cost, where, how to pay) -> "Common mistakes" `ul` -> `faq` -> `toolkit`.
- **comparison** (A vs B): answer paragraph (who should pick which) -> `picks` -> `compare` cards with specs/pros/cons
  -> one H2 per option -> "Which one should you get?" by traveler type -> `faq` -> `toolkit`.
- **itinerary**: answer paragraph (route + why) -> `tip` "Before you go" -> H2 per day (`img` -> morning/afternoon/evening
  paragraphs -> `ul` with transport between stops) -> "Where to stay on this route" with `compare` cards whose `search`
  is the area (Booking search links) -> `map` (no hotels: `{"t":"map","name":"Seoul","lat":..,"lng":..,"zoom":12}`) -> `faq`.
- **list** (things to do): answer paragraph -> `picks` (top 5) -> H2 per area, H3 per sight (`img`, 2 short paragraphs,
  `ul`: how to get there, hours source, time needed, tip) -> "Where to stay in X" `compare` cards -> `map` -> `faq`.
- **attraction** (one place or season): answer paragraph (when/where in one line) -> facts `ul` -> H2s (best spots, timing,
  getting there, nearby) -> where to stay `compare` -> `map` -> `faq`.
Affiliate links in these posts come from `compare` cards with `"search"` (Booking.com area search), `picks` with
`"search"`, the `cta` block and `toolkit`. Add a "Where to stay" section only when it truly helps the reader.
Link to our other guides with relative URLs (e.g. /hotels-near-incheon-airport/, /hotels-in-myeongdong/).
Photos: 1 `img` per H2/H3 where a real place is shown, query "English|한국어" (KTO photos first). No stock moods.
