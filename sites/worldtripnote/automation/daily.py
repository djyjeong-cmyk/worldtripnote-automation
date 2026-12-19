"""World Trip Note daily post helper. Claude (a cloud scheduled task) writes the specs; this script does the rest.

    python3 sites/worldtripnote/automation/daily.py next              # next queued topic + writing brief
    python3 sites/worldtripnote/automation/daily.py build <slug>      # photos/render/qa for <slug>, -ja, -zh-tw
    python3 sites/worldtripnote/automation/daily.py publish <slug>    # upload all built editions, update calendar
    python3 sites/worldtripnote/automation/daily.py fail <slug> <why> # mark a topic failed (skipped next time)

Publishing needs WTN_WP_USER and WTN_WP_APP_PASSWORD (environment or sites/worldtripnote/.env); photos use TOURAPI_KEY.
AUTO_PUBLISH=true makes the posts live; otherwise they stay drafts for a person to check. Output never prints secrets.
"""
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = HERE.parent
ROOT = HERE.parents[2]
PIPE = SITE / 'pipeline'
SPECS = PIPE / 'specs'
CAL = HERE / 'calendar.json'
LANGS = ('ja', 'zh-tw')


def say(msg):
    print(f'[wtn] {msg}', flush=True)


def load_cal():
    return json.loads(CAL.read_text(encoding='utf-8'))


def save_cal(cal):
    CAL.write_text(json.dumps(cal, ensure_ascii=False, indent=1), encoding='utf-8')


def published_slugs(cal):
    return ['hotels-in-myeongdong', 'hotels-near-incheon-airport'] + [
        x['slug'] for x in cal['queue'] if x.get('status') in ('drafted', 'published')]


def wtn(cmd, spec):
    r = subprocess.run([sys.executable, str(PIPE / 'wtn.py'), cmd, str(spec)], cwd=ROOT,
                       capture_output=True, text=True, timeout=30 * 60)
    return r.returncode == 0, r.stdout + r.stderr


def cmd_next():
    cal = load_cal()
    item = next((x for x in cal['queue'] if x.get('status') == 'queued' and not x.get('needs')), None)
    if not item:
        say('calendar is empty: nothing to write today')
        return 0
    brief = (HERE / 'prompt-write.md').read_text(encoding='utf-8').format(
        **item, today=datetime.date.today().isoformat(), published=', '.join(published_slugs(cal)))
    print(json.dumps(item, ensure_ascii=False))
    print('\n' + brief)
    print('\n--- translation brief (for each of ja, zh-tw) ---\n')
    print((HERE / 'prompt-translate.md').read_text(encoding='utf-8').format(slug=item['slug'], lang='<lang>',
                                                                            language='<Japanese | Traditional Chinese (Taiwan)>'))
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
        wp = w.WPClient()
        for pid in ids:
            p = wp.req('POST', f'/wp/v2/posts/{pid}', {'status': 'publish'})
            say(f'live: post {pid} {p.get("status")} {p.get("link", "")}')
    if item:
        item.update(status=('published' if live else 'drafted') if ids else 'failed-publish',
                    post_ids=ids, date=datetime.date.today().isoformat())
        save_cal(cal)
    say(f'result: {item["status"] if item else "not in calendar"}')
    return 0 if ids else 1


def cmd_fail(slug, why):
    cal = load_cal()
    for x in cal['queue']:
        if x['slug'] == slug:
            x.update(status='failed', reason=why[:200], date=datetime.date.today().isoformat())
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
