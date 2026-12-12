"""Photo finder for World Trip Note posts.

    python3 photos.py --name seoul-stay "Bukchon Hanok Village|북촌한옥마을" "Myeongdong|명동" --per 6
        -> output/worldtripnote-photos/<name>/candidates.json + numbered contact sheet (sheet.jpg)

A query is "English|한국어". The English part searches Wikimedia Commons and the KTO English
service; the Korean part searches the KTO photo gallery and Korean service (more photos).

Sources, best first:
  1. kto-gallery  Korea Tourism Organization photo gallery (PhotoGalleryService1).
                  data.go.kr licence: "no restriction". Credit the photographer + KTO.
  2. kto-tour     KTO tourist-information images (EngService2 / KorService2 detailImage2).
                  Only KOGL Type1 (free use) and Type3 (commercial OK, NO modification).
  3. commons      Wikimedia Commons, CC0 / PD / CC BY / CC BY-SA only.

Every candidate carries: credit line, licence, whether it may be modified (crop/overlay).
Type3 photos must only be resized/re-encoded, never cropped or written on.
Needs TOURAPI_KEY in sites/worldtripnote/.env for the KTO sources (Commons works without).
"""
import argparse
import html
import io
import json
import os
import re
import struct
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'output' / 'worldtripnote-photos'
UA = 'WorldTripNotePhotoFinder/1.1 (editorial photo research)'
OK_LICENSE = re.compile(r'^(cc0|public domain|pd|cc by(-sa)? ?[1-4]\.0|cc by(-sa)?$)', re.I)
KTO = 'https://apis.data.go.kr/B551011/'


def _get(url, headers=None, timeout=60):
    req = urllib.request.Request(url, headers={'User-Agent': UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def strip(s):
    return html.unescape(re.sub(r'<[^>]+>', '', s or '')).strip()


def tourapi_key():
    key = os.environ.get('TOURAPI_KEY')
    env = HERE.parent / '.env'
    if not key and env.exists():
        for line in env.read_text(encoding='utf-8').splitlines():
            if line.startswith('TOURAPI_KEY='):
                key = line.split('=', 1)[1].strip().strip('"\'')
    return key


def jpeg_size(url):
    """Width/height from the first bytes of a JPEG (no full download)."""
    try:
        d = _get(url, {'Range': 'bytes=0-131071'}, timeout=30)
        if d[:8] == b'\x89PNG\r\n\x1a\n':
            return struct.unpack('>II', d[16:24])
        i = 2
        while i < len(d) - 9:
            if d[i] != 0xFF:
                i += 1
                continue
            if d[i + 1] in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack('>HH', d[i + 5:i + 9])
                return w, h
            i += 2 + struct.unpack('>H', d[i + 2:i + 4])[0]
    except Exception:
        pass
    return 0, 0


def relevant(query, *texts):
    """Query appears as its own word: '명동' matches '명동거리', not '광명동굴' or '평화생명동산'."""
    q = query.strip()
    if not q:
        return True
    pat = re.compile(r'(?<![가-힣A-Za-z])' + re.escape(q), re.I)
    return any(pat.search(t or '') for t in texts)


def kto_call(service, op, key, **params):
    q = {'serviceKey': key, 'MobileOS': 'ETC', 'MobileApp': 'WorldTripNote', '_type': 'json',
         'numOfRows': 50, 'pageNo': 1, **params}
    body = json.loads(_get(KTO + f'{service}/{op}?' + urllib.parse.urlencode(q)))['response']['body']
    items = body.get('items')
    items = items.get('item', []) if isinstance(items, dict) else []
    return items if isinstance(items, list) else [items]


def kto_gallery(query_ko, key, limit, min_width=1000, min_year=2015):
    out = []
    for it in kto_call('PhotoGalleryService1', 'gallerySearchList1', key, keyword=query_ko, numOfRows=100):
        year = int((it.get('galPhotographyMonth') or it.get('galCreatedtime') or '0')[:4] or 0)
        url = it.get('galWebImageUrl')
        if not url or year < min_year:
            continue
        if not relevant(query_ko, it.get('galTitle'), it.get('galSearchKeyword'), it.get('galPhotographyLocation')):
            continue
        out.append({'source': 'kto-gallery', 'title': it.get('galTitle', ''), 'url': url, 'thumb': url,
                    'year': year, 'location': it.get('galPhotographyLocation', ''),
                    'keywords': it.get('galSearchKeyword', ''),
                    'photographer': re.sub(r'^한국관광공사\s*', '', it.get('galPhotographer', '')).strip()})
    out.sort(key=lambda c: -c['year'])
    keep = []
    for c in out:
        w, h = jpeg_size(c['url'])
        if w < min_width or w <= h:
            continue  # landscape and big enough
        c.update(width=w, height=h, license='KTO photo gallery (data.go.kr: no restriction)', modifiable=True,
                 credit='Photo: Korea Tourism Organization' + (f" / {c['photographer']}" if c['photographer'] else ''))
        keep.append(c)
        if len(keep) >= limit:
            break
    return keep


def kto_tour(query, key, limit, service='KorService2', min_width=900):
    ctype = 12 if service == 'KorService2' else 76  # tourist attractions only (no shops)
    out, seen = [], set()
    hits = [it for it in kto_call(service, 'searchKeyword2', key, keyword=query, contentTypeId=ctype, numOfRows=20)
            if relevant(query, it.get('title'))]
    for it in hits[:5]:
        for im in kto_call(service, 'detailImage2', key, contentId=it['contentid'], imageYN='Y'):
            lic, url = im.get('cpyrhtDivCd'), im.get('originimgurl')
            if lic not in ('Type1', 'Type3') or not url or url in seen:
                continue
            seen.add(url)
            w, h = jpeg_size(url)
            if w < min_width or w <= h:
                continue
            out.append({'source': 'kto-tour', 'title': it.get('title', ''), 'url': url,
                        'thumb': im.get('smallimageurl') or url, 'width': w, 'height': h,
                        'license': f'KOGL {lic}', 'modifiable': lic == 'Type1',
                        'credit': f'Photo: Korea Tourism Organization (KOGL {lic})'})
            if len(out) >= limit:
                return out
    return out


def commons(query, limit=12, min_width=1600):
    api = 'https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode({
        'action': 'query', 'format': 'json', 'generator': 'search', 'gsrnamespace': 6,
        'gsrsearch': f'{query} filetype:bitmap', 'gsrlimit': limit * 3,
        'prop': 'imageinfo', 'iiprop': 'url|size|extmetadata|mime', 'iiurlwidth': 1600,
    })
    pages = (json.loads(_get(api)).get('query') or {}).get('pages') or {}
    out = []
    for p in sorted(pages.values(), key=lambda p: p.get('index', 99)):
        ii = (p.get('imageinfo') or [{}])[0]
        meta = ii.get('extmetadata') or {}
        lic = strip((meta.get('LicenseShortName') or {}).get('value'))
        if ii.get('mime') not in ('image/jpeg', 'image/png', 'image/webp'):
            continue
        if not OK_LICENSE.match(lic) or (ii.get('width') or 0) < min_width or ii.get('width', 0) < ii.get('height', 1):
            continue
        author = strip((meta.get('Artist') or {}).get('value'))[:80] or 'Unknown author'
        out.append({
            'source': 'commons', 'title': p['title'][5:], 'url': ii.get('thumburl'), 'thumb': ii.get('thumburl'),
            'page': ii.get('descriptionurl'), 'width': ii.get('width'), 'height': ii.get('height'),
            'license': lic, 'license_url': strip((meta.get('LicenseUrl') or {}).get('value')),
            'author': author, 'modifiable': True,
            'credit': f'Photo: {author} / {lic} via Wikimedia Commons',
        })
        if len(out) >= limit:
            break
    return out


def sheet(cands, path, cols=4, w=320):
    h = int(w * 0.66)
    rows = max(1, (len(cands) + cols - 1) // cols)
    img = Image.new('RGB', (cols * w, rows * (h + 30)), 'white')
    d = ImageDraw.Draw(img)
    font = None
    for fp in ('/System/Library/Fonts/AppleSDGothicNeo.ttc', '/System/Library/Fonts/Supplemental/AppleGothic.ttf'):
        try:
            from PIL import ImageFont
            font = ImageFont.truetype(fp, 12)
            break
        except Exception:
            pass
    for i, c in enumerate(cands):
        try:
            src = c['thumb'].replace('/1600px-', '/400px-') if c['source'] == 'commons' else c['thumb']
            t = Image.open(io.BytesIO(_get(src))).convert('RGB')
        except Exception:
            continue
        t.thumbnail((w - 4, h))
        x, y = (i % cols) * w, (i // cols) * (h + 30)
        img.paste(t, (x, y))
        d.text((x + 4, y + h + 2), f"#{i} {c['source']} {c.get('width')}x{c.get('height')}", fill='black', font=font)
        d.text((x + 4, y + h + 15), (c.get('title') or '')[:40], fill='#555555', font=font)
    img.save(path, quality=82)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('queries', nargs='+', help='"English|한국어"')
    ap.add_argument('--per', type=int, default=6, help='max candidates per source per query')
    ap.add_argument('--name', default='batch')
    ap.add_argument('--sources', default='kto-gallery,kto-tour,commons')
    a = ap.parse_args()
    sources = a.sources.split(',')
    key = tourapi_key()
    if not key and any(s.startswith('kto') for s in sources):
        print('TOURAPI_KEY missing: KTO sources skipped')
        sources = [s for s in sources if not s.startswith('kto')]
    folder = OUT / a.name
    folder.mkdir(parents=True, exist_ok=True)
    allc = []
    for q in a.queries:
        en, _, ko = q.partition('|')
        en, ko = en.strip(), (ko.strip() or en.strip())
        got = {}
        for s in sources:
            try:
                if s == 'kto-gallery':
                    cs = kto_gallery(ko, key, a.per)
                elif s == 'kto-tour':
                    cs = kto_tour(ko, key, a.per) or kto_tour(en, key, a.per, service='EngService2')
                else:
                    cs = commons(en, a.per)
            except Exception as e:  # one source failing must not stop the run
                print(f'  {s} failed for {en}: {str(e)[:120]}')
                cs = []
            for c in cs:
                c['query'] = en
            got[s] = len(cs)
            allc += cs
        print(f'{en}: ' + ', '.join(f'{k} {v}' for k, v in got.items()))
    for i, c in enumerate(allc):
        c['n'] = i
    (folder / 'candidates.json').write_text(json.dumps(allc, ensure_ascii=False, indent=1), encoding='utf-8')
    sheet(allc, folder / 'sheet.jpg')
    print(f'{len(allc)} candidates ->', folder / 'candidates.json', folder / 'sheet.jpg')


if __name__ == '__main__':
    sys.exit(main())
