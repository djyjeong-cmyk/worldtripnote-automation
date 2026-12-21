"""Refuse to commit if any file in the public repository looks like it holds a secret.

    python3 sites/worldtripnote/automation/secret_scan.py [repo_dir]

Checks file names (.env, auth.json, keys) and contents (WordPress application passwords, API keys, tokens,
private keys, and the literal values of known secrets when they are present in the environment or a local .env).
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
BAD_NAMES = re.compile(r'(^|/)(\.env(\..*)?|auth\.json|id_rsa.*|.*\.pem|.*\.p12|credentials.*\.json)$')
PATTERNS = [
    (re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----'), 'private key'),
    (re.compile(r'\b(?=[a-zA-Z0-9 ]{0,28}(?:[0-9]|[a-zA-Z][A-Z]))[a-zA-Z0-9]{4}( [a-zA-Z0-9]{4}){5}\b'), 'WordPress application password'),
    (re.compile(r'\bgh[pousr]_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b'), 'GitHub token'),
    (re.compile(r'\bsk-[A-Za-z0-9_-]{20,}\b'), 'API key'),
    (re.compile(r'"refresh_token"\s*:\s*"[^"]{20,}"'), 'OAuth refresh token'),
    (re.compile(r'(?i)\b(app_password|api_key|secret|password|token)\s*[=:]\s*["\']?[A-Za-z0-9+/_\-]{16,}'), 'key=value secret'),
]
SKIP_DIRS = {'.git', 'node_modules', '__pycache__'}
TEXT_EXT = {'.py', '.md', '.json', '.yml', '.yaml', '.txt', '.js', '.html', '.css', '.csv', '.toml', '.cfg', ''}


def known_values():
    vals = set()
    keys = ('WTN_WP_APP_PASSWORD', 'TOURAPI_KEY', 'DATAFORSEO_PASSWORD', 'WTN_SECRETS_TOKEN')
    for k in keys:
        if len(os.environ.get(k, '')) >= 8:
            vals.add(os.environ[k])
    local = Path(__file__).resolve().parents[1] / '.env'
    if local.exists():
        for line in local.read_text(encoding='utf-8').splitlines():
            if '=' in line:
                k, v = line.split('=', 1)
                v = v.strip().strip('"\'')
                if 'PASSWORD' in k or 'KEY' in k or 'TOKEN' in k:
                    if len(v) >= 8:
                        vals.add(v)
    return vals


def main():
    vals = known_values()
    problems = []
    for p in ROOT.rglob('*'):
        if not p.is_file() or set(p.relative_to(ROOT).parts) & SKIP_DIRS:
            continue
        rel = p.relative_to(ROOT).as_posix()
        if BAD_NAMES.search(rel):
            problems.append(f'{rel}: secret-like file name')
            continue
        if p.suffix.lower() not in TEXT_EXT or p.stat().st_size > 5_000_000:
            continue
        txt = p.read_text(encoding='utf-8', errors='ignore')
        for rx, what in PATTERNS:
            m = rx.search(txt)
            if m:
                line = txt.count('\n', 0, m.start()) + 1
                problems.append(f'{rel}:{line}: looks like a {what}')
        for v in vals:
            if v in txt:
                problems.append(f'{rel}: contains the value of a known secret')
    if problems:
        print('SECRET SCAN FAILED (values not shown):')
        print('\n'.join(sorted(set(problems))))
        return 1
    print('secret scan: clean')
    return 0


if __name__ == '__main__':
    sys.exit(main())
