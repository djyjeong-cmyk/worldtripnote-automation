"""Copy only approved files from this private workspace into the public worldtripnote-automation repo.

    python3 sites/worldtripnote/automation/sync_public.py /path/to/worldtripnote-automation

A whitelist, not a blacklist: anything not listed here never reaches the public repo. Runs the secret scan after copying.
"""
import shutil
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[3]          # blog-automation/
DST = Path(sys.argv[1]).resolve()
W = 'sites/worldtripnote'
FILES = [
    f'{W}/pipeline/wtn.py', f'{W}/pipeline/WRITER.md', f'{W}/pipeline/stations.json', f'{W}/pipeline/booking_facts.js',
    f'{W}/research/photos.py', f'{W}/글쓰기-가이드.md', f'{W}/레퍼런스-수익구조.md',
    f'{W}/automation/daily.py', f'{W}/automation/prompt-write.md', f'{W}/automation/prompt-translate.md',
    f'{W}/automation/calendar.json', f'{W}/automation/secret_scan.py', f'{W}/automation/sync_public.py',
    'output/worldtripnote-build/agoda-urls.json',
]
GLOBS = [f'{W}/pipeline/specs/*.json', 'output/worldtripnote-build/*/published.json',
         'output/worldtripnote-build/*/photos.json']
EXTRA = {  # generated files: path in repo -> content
    '.github/workflows/wtn-daily.yml': (SRC / W / 'automation/wtn-daily.yml').read_text(encoding='utf-8'),
    'requirements.txt': 'Pillow>=10\n',
    '.gitignore': '.env\n*.env\n**/auth.json\n__pycache__/\noutput/wtn-daily/\noutput/worldtripnote-build/*/img/\n'
                  'output/worldtripnote-build/*/post.html\noutput/worldtripnote-build/*/picks.jpg\n.DS_Store\n',
    'README.md': '# World Trip Note automation\n\nDaily post pipeline for worldtripnote.com: a topic calendar, '
                 'a Codex writer that produces JSON specs, and a Python renderer/QA/publisher.\n'
                 'Secrets live in GitHub Actions secrets only. See sites/worldtripnote/pipeline/WRITER.md.\n',
}


def main():
    paths = [SRC / f for f in FILES] + [p for g in GLOBS for p in SRC.glob(g)]
    for p in paths:
        if not p.exists():
            print('missing (skipped):', p.relative_to(SRC))
            continue
        out = DST / p.relative_to(SRC)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, out)
    for rel, content in EXTRA.items():
        out = DST / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding='utf-8')
    print(f'copied {len(paths)} files + {len(EXTRA)} generated')
    return subprocess.call([sys.executable, str(SRC / W / 'automation/secret_scan.py'), str(DST)])


if __name__ == '__main__':
    sys.exit(main())
