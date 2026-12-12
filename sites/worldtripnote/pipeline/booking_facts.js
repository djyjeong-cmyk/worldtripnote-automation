// Collect current Booking.com facts for a spec's hotels. Run on any booking.com tab with
// Claude in Chrome (javascript_tool). Booking blocks plain HTTP clients, so this runs in the browser.
//   1) python3 wtn.py slugs specs/<slug>.json   -> paste the "const SLUGS = [...]" line above this code
//   2) run; then read window.__c in slices of 5 lines (tool output is ~1000 chars):
//        window.__c.slice(0,5).join('\n')
//   3) save all lines to facts.txt; python3 wtn.py refresh specs/<slug>.json facts.txt
// Line format: slug|http status|same page|rating|lat|lng|closed|name|facilities(+ joined)
window.__f = {};
await Promise.all(SLUGS.map(async (s) => {
  try {
    const r = await fetch('/hotel/kr/' + s + '.en-us.html?lang=en-us');
    const h = await r.text();
    const d = new DOMParser().parseFromString(h, 'text/html');
    const rs = d.querySelector('[data-testid="review-score-component"]')?.textContent || '';
    const sc = rs.match(/(\d{1,2}(?:\.\d)?)/);
    const ll = h.match(/data-atlas-latlng="([\d.]+),([\d.]+)"/);
    const fac = [...new Set([...d.querySelectorAll('[data-testid="property-most-popular-facilities-wrapper"] li')]
      .map(e => e.textContent.trim()))].filter(x => /pool|spa|fitness|parking|laundry|family|bar|restaurant|breakfast/i.test(x));
    window.__f[s] = [s, r.status, new URL(r.url).pathname.endsWith(s + '.html') ? 1 : 0, sc ? sc[1] : '',
      ll ? (+ll[1]).toFixed(5) : '', ll ? (+ll[2]).toFixed(5) : '',
      /no longer accept|not accepting reservations|permanently closed/i.test(h) ? 1 : 0,
      ((h.match(/<title>([^<]*?),/) || [])[1] || '').slice(0, 40), fac.map(x => x.replace(/\s+/g, '_')).join('+')].join('|');
  } catch (e) { window.__f[s] = [s, 0, 0, '', '', '', 0, String(e).slice(0, 40), ''].join('|'); }
}));
window.__c = Object.values(window.__f);
window.__c.length + ' hotels collected';
