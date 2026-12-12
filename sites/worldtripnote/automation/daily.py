"""World Trip Note daily post: calendar -> Codex writes the spec -> photos/render/QA -> ja + zh-tw -> WordPress.

    python3 sites/worldtripnote/automation/daily.py            # next queued topic
    python3 sites/worldtripnote/automation/daily.py --dry-run  # no Codex, no WordPress: show what would run

Codex only writes JSON specs. It never sees WordPress or API secrets: they stay in this process and are removed
from the environment Codex runs in. Logs print short status lines only (the repository is public).
AUTO_PUBLISH=true publishes the three posts; otherwise they stay drafts for a person to check.
"""
import argparse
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
LOGS = ROOT / 'output' / 'wtn-daily'
SECRET_KEYS = ('WTN_WP_USER', 'WTN_WP_APP_PASSWORD', 'TOURAPI_KEY', 'GH_TOKEN', 'GITHUB_TOKEN',
               'WTN_SECRETS_TOKEN', 'CODEX_AUTH_JSON', 'WTN_CODEX_AUTH_JSON')
LANGS = {'ja': 'Japanese', 'zh-tw': 'Traditional Chinese (Taiwan)'}
MAX_FIXES = 3


def say(msg):
    print(f'[wtn] {msg}', flush=True)


def codex(prompt, tag):
    """Run Codex in the repository with no secrets in its environment. Output goes to a local log only."""
    LOGS.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in SECRET_KEYS and not k.startswith(('WTN_', 'INPUT_'))}
    args = ['codex', 'exec', '--ignore-user-config', '--ephemeral', '--skip-git-repo-check',
            '--sandbox', 'workspace-write', '-c', 'sandbox_workspace_write.network_access=true',
            '-c', 'web_search="live"', '-C', str(ROOT), '-o', str(LOGS / f'{tag}-last.txt'), prompt]
    with open(LOGS / f'{tag}.log', 'w') as log:
        r = subprocess.run(args, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=40 * 60)
    say(f'codex {tag}: exit {r.returncode}')
    return r.returncode == 0


def wtn(cmd, spec):
    r = subprocess.run([sys.executable, str(PIPE / 'wtn.py'), cmd, str(spec)], cwd=ROOT,
                       capture_output=True, text=True, timeout=30 * 60)
    out = (r.stdout + r.stderr)
    return r.returncode == 0, out


def build(spec, tag):
    """photos (English only) -> render -> qa; ask Codex to fix the spec until QA passes."""
    for attempt in range(MAX_FIXES + 1):
        steps = ['render', 'qa'] if '-ja' in spec.name or '-zh-tw' in spec.name else ['photos', 'render', 'qa']
        report = ''
        ok = True
        for st in steps:
            ok, out = wtn(st, spec)
            report += f'--- {st}\n' + out[-3000:]
            if not ok:
                break
        qa_line = next((ln for ln in report.splitlines() if ln.startswith('QA ')), '')
        say(f'{tag} build {attempt}: {"PASS" if ok else "FAIL"} {qa_line[:120]}')
        if ok:
            return True
        if attempt == MAX_FIXES:
            return False
        fix = (f'The spec {spec.relative_to(ROOT)} failed the pipeline. Read the report below, fix ONLY the spec JSON '
               f'(follow sites/worldtripnote/pipeline/WRITER.md; add real, sourced content when words/images/links are '
               f'short; for a photo query that found nothing, change the query to a concrete place). Do not edit code.\n\n'
               + report)
        codex(fix, f'{tag}-fix{attempt}')
    return False


def write_prompt(item):
    t = (HERE / 'prompt-write.md').read_text(encoding='utf-8')
    return t.format(**item, today=datetime.date.today().isoformat(),
                    published=', '.join(published_slugs()) or 'none yet')


def translate_prompt(item, lang):
    t = (HERE / 'prompt-translate.md').read_text(encoding='utf-8')
    return t.format(slug=item['slug'], lang=lang, language=LANGS[lang])


def published_slugs():
    cal = json.loads(CAL.read_text(encoding='utf-8'))
    done = [x['slug'] for x in cal['queue'] if x.get('status') in ('drafted', 'published')]
    return ['hotels-in-myeongdong', 'hotels-near-incheon-airport'] + done


def publish(spec):
    ok, out = wtn('publish', spec)
    m = re.search(r'post (\d+) \((\w+)\)', out)
    say(f'publish {spec.name}: {"ok" if ok and m else "FAILED"} {m.group(0) if m else ""}')
    return int(m.group(1)) if (ok and m) else None


def set_live(post_ids):
    sys.path.insert(0, str(PIPE))
    import wtn as w  # noqa: E402
    wp = w.WPClient()
    for pid in post_ids:
        p = wp.req('POST', f'/wp/v2/posts/{pid}', {'status': 'publish'})
        say(f'live: post {pid} {p.get("status")}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    cal = json.loads(CAL.read_text(encoding='utf-8'))
    item = next((x for x in cal['queue'] if x.get('status') == 'queued'), None)
    if not item:
        say('calendar is empty: add topics to calendar.json')
        return 0
    say(f'topic: {item["slug"]} ({item["type"]})')
    if a.dry_run:
        print(write_prompt(item)[:1500])
        return 0

    en = SPECS / f'{item["slug"]}.json'
    if not en.exists() and not codex(write_prompt(item), 'write'):
        item['status'] = 'failed-write'
    elif not en.exists():
        item['status'] = 'failed-write'
        say('codex finished without writing the spec')
    elif not build(en, 'en'):
        item['status'] = 'failed-qa'
    else:
        ids = []
        pid = publish(en)
        if pid:
            ids.append(pid)
            for lang in LANGS:
                tr = SPECS / f'{item["slug"]}-{lang}.json'
                if not tr.exists():
                    codex(translate_prompt(item, lang), f'tr-{lang}')
                if tr.exists() and build(tr, lang):
                    tid = publish(tr)
                    if tid:
                        ids.append(tid)
                else:
                    say(f'{lang}: skipped (not built)')
        if ids and os.environ.get('AUTO_PUBLISH') == 'true':
            set_live(ids)
            item['status'] = 'published'
        else:
            item['status'] = 'drafted' if ids else 'failed-publish'
        item['post_ids'] = ids
    item['date'] = datetime.date.today().isoformat()
    CAL.write_text(json.dumps(cal, ensure_ascii=False, indent=1), encoding='utf-8')
    say(f'result: {item["status"]}')
    return 0 if item['status'] in ('drafted', 'published') else 1


if __name__ == '__main__':
    sys.exit(main())
