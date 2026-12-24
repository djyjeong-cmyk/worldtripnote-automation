"""World Trip Note daily post helper. Claude (a cloud scheduled task) writes the specs; this script does the rest.

    python3 sites/worldtripnote/automation/daily.py next              # next queued topic + writing brief
    python3 sites/worldtripnote/automation/daily.py build <slug>      # photos/render/qa for <slug>, -ja, -zh-tw
    python3 sites/worldtripnote/automation/daily.py publish <slug>    # upload all built editions, update calendar
    python3 sites/worldtripnote/automation/daily.py fail <slug> <why> # mark a topic failed (skipped next time)
    Add --site japanstaypicks (first argument) to work on Japan Stay Picks instead (its own calendar, specs and briefs).

Publishing needs WTN_WP_USER and WTN_WP_APP_PASSWORD (environment or sites/worldtripnote/.env); photos use TOURAPI_KEY.
AUTO_PUBLISH=true makes the posts live; otherwise they stay drafts for a person to check. Output never prints secrets.
"""
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = HERE.parent
ROOT = HERE.parents[2]
PIPE = SITE / 'pipeline'
# Sites that share this runner. Each has its own topic calendar, spec folder, briefs and translated editions.
SITES = {
    'worldtripnote': {'specs': PIPE / 'specs', 'cal': HERE / 'calendar.json', 'langs': ('ja', 'zh-tw'), 'briefs': HERE,
                      'always': ['hotels-in-myeongdong', 'hotels-near-incheon-airport'],
                      'languages': '<Japanese | Traditional Chinese (Taiwan)>'},
    'japanstaypicks': {'specs': ROOT / 'sites/japanstaypicks/pipeline/specs', 'cal': ROOT / 'sites/japanstaypicks/automation/calendar.json',
                       'langs': ('zh-tw',), 'briefs': ROOT / 'sites/japanstaypicks/automation',
                       'always': ['ryokan-with-private-onsen-hakone'], 'languages': 'Traditional Chinese (Taiwan)'},
}
SITE_KEY = 'worldtripnote'
if len(sys.argv) > 2 and sys.argv[1] == '--site':
    SITE_KEY = sys.argv[2]
    del sys.argv[1:3]
CFG = SITES[SITE_KEY]
SPECS, CAL, BRIEFS = CFG['specs'], CFG['cal'], CFG['briefs']
# Translated editions to build and publish; a site's calendar can switch them off ("langs": []) while it is new.
_cal_langs = json.loads(CAL.read_text(encoding='utf-8')).get('langs') if CAL.exists() else None
LANGS = tuple(_cal_langs) if _cal_langs is not None else CFG['langs']


# Most new English posts per day, automatic and hand-made together. Hand-made hotel posts come first: the runner rests.
DAILY_CAP = {'worldtripnote': 2, 'japanstaypicks': 1}


def today():
    """Date in Korea: the cloud clock is UTC, where the 08:40 run would still be yesterday."""
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()


def live_dates():
    """Publish dates (site time, Korea) of the newest live English posts, hand-made ones included; None if the site can't be read."""
    url = f'https://{SITE_KEY}.com/wp-json/wp/v2/posts?per_page=60&_fields=date,link'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=30) as r:
            posts = json.load(r)
        return [p['date'][:10] for p in posts if '/ja/' not in p['link'] and '/zh-tw/' not in p['link']]
    except Exception:
        return None


def slots_left(cal, day=None):
    """Posts still allowed today; anything over the cap yesterday is taken off today."""
    day, cap = day or today(), DAILY_CAP[SITE_KEY]
    dates = live_dates()
    if dates is None:
        dates = [x.get('date') for x in cal['queue'] if x.get('status') in ('drafted', 'published')]
    done, before = (dates.count(d.isoformat()) for d in (day, day - datetime.timedelta(days=1)))
    return cap - done - max(0, before - cap)


def say(msg):
    print(f'[{SITE_KEY}] {msg}', flush=True)


def load_cal():
    return json.loads(CAL.read_text(encoding='utf-8'))


def save_cal(cal):
    CAL.write_text(json.dumps(cal, ensure_ascii=False, indent=1), encoding='utf-8')


def published_slugs(cal):
    return CFG['always'] + [
        x['slug'] for x in cal['queue'] if x.get('status') in ('drafted', 'published')]


def wtn(cmd, spec):
    r = subprocess.run([sys.executable, str(PIPE / 'wtn.py'), cmd, str(spec)], cwd=ROOT,
                       capture_output=True, text=True, timeout=30 * 60)
    return r.returncode == 0, r.stdout + r.stderr


def cmd_next():
    cal = load_cal()
    if slots_left(cal) <= 0:
        say('calendar is empty for today: the daily post limit is reached, so nothing to write (this is normal, not an error)')
        return 0
    item = next((x for x in cal['queue'] if x.get('status') == 'queued' and not x.get('needs')), None)
    if not item:
        say('calendar is empty: nothing to write today')
        return 0
    brief = (BRIEFS / 'prompt-write.md').read_text(encoding='utf-8').format(
        **item, today=today().isoformat(), published=', '.join(published_slugs(cal)))
    print(json.dumps(item, ensure_ascii=False))
    print('\n' + brief)
    if not LANGS:
        print('\n--- no translated editions for this site yet: write the English spec only ---')
        return 0
    print(f'\n--- translation brief (for each of {", ".join(LANGS)}) ---\n')
    print((BRIEFS / 'prompt-translate.md').read_text(encoding='utf-8').format(
        slug=item['slug'], lang=LANGS[0] if len(LANGS) == 1 else '<lang>', language=CFG['languages']))
    return 0


def cmd_build(slug):
    ok_all = True
    for s in [slug] + [f'{slug}-{l}' for l in LANGS]:
        spec = SPECS / f'{s}.json'
        if not spec.exists():
            say(f'{s}: no spec yet')
            ok_all = False
            continue
        steps = ['render', 'qa'] if s != slug else ['photos', 'render', 'qa']
        for st in steps:
            ok, out = wtn(st, spec)
            tail = '\n'.join(ln for ln in out.splitlines()[-25:])
            print(f'--- {s} {st}: {"ok" if ok else "FAILED"}\n{tail}')
            if not ok:
                ok_all = False
                break
    return 0 if ok_all else 1


def cmd_publish(slug):
    cal = load_cal()
    item = next((x for x in cal['queue'] if x['slug'] == slug), None)
    ids = []
    for s in [slug] + [f'{slug}-{l}' for l in LANGS]:
        spec = SPECS / f'{s}.json'
        if not spec.exists():
            say(f'{s}: skipped (no spec)')
            continue
        ok, out = wtn('qa', spec)
        if not ok:
            say(f'{s}: skipped (QA fails)')
            continue
        ok, out = wtn('publish', spec)
        m = re.search(r'post (\d+) \((\w+)\)', out)
        say(f'{s}: {"uploaded post " + m.group(1) if ok and m else "upload FAILED"}')
        if ok and m:
            ids.append(int(m.group(1)))
        if s == slug and not (ok and m):
            break  # translations need the English post
    live = bool(ids) and os.environ.get('AUTO_PUBLISH') == 'true'
    if live:
        sys.path.insert(0, str(PIPE))
        import wtn as w  # noqa: E402
        w.set_site(SITE_KEY)  # the other site's WordPress, not World Trip Note's
        wp = w.WPClient()
        for pid in ids:
            p = wp.req('POST', f'/wp/v2/posts/{pid}', {'status': 'publish'})
            say(f'live: post {pid} {p.get("status")} {p.get("link", "")}')
    if item:
        item.update(status=('published' if live else 'drafted') if ids else 'failed-publish',
                    post_ids=ids, date=today().isoformat())
        save_cal(cal)
    say(f'result: {item["status"] if item else "not in calendar"}')
    return 0 if ids else 1


def cmd_fail(slug, why):
    cal = load_cal()
    for x in cal['queue']:
        if x['slug'] == slug:
            x.update(status='failed', reason=why[:200], date=today().isoformat())
    save_cal(cal)
    say(f'{slug}: marked failed')
    return 0


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] not in ('next', 'build', 'publish', 'fail'):
        print(__doc__)
        sys.exit(2)
    sys.exit({'next': lambda: cmd_next(), 'build': lambda: cmd_build(a[1]), 'publish': lambda: cmd_publish(a[1]),
              'fail': lambda: cmd_fail(a[1], ' '.join(a[2:]))}[a[0]]())
