"""World Trip Note post pipeline: spec JSON -> photos -> WordPress blocks -> QA -> draft.

    python3 wtn.py photos  specs/hotels-in-myeongdong.json   # pick + convert photos (cached)
    python3 wtn.py render  specs/hotels-in-myeongdong.json   # -> build/<slug>/post.html
    python3 wtn.py qa      specs/hotels-in-myeongdong.json   # rule checks, exit 1 on failure
    python3 wtn.py publish specs/hotels-in-myeongdong.json   # upload media + create/update DRAFT
    python3 wtn.py all     specs/hotels-in-myeongdong.json   # photos -> render -> qa -> publish
    python3 wtn.py slugs   specs/hotels-in-myeongdong.json   # Booking slugs for booking_facts.js
    python3 wtn.py refresh specs/hotels-in-myeongdong.json facts.txt   # update ratings, flag changes

The writer (Claude/Codex) only produces the spec (see WRITER.md). Design, links, maps,
photo credits and checks are applied here the same way for every post.
Publishing needs WTN_WP_USER and WTN_WP_APP_PASSWORD in sites/worldtripnote/.env.
It always creates a draft; a person publishes.
"""
import base64
import html
import io
import json
import mimetypes
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = HERE.parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(SITE / 'research'))
import photos as finder  # noqa: E402

BUILD = ROOT / 'output' / 'worldtripnote-build'
WP = 'https://worldtripnote.com'
STAY22_AID = 'worldtripnote'
MAP_COLOR = '0052a4'
CAPTION_EN = ("walk times estimated from map distance. Price level per night: $ under about $80 (₩110,000), $$ about $80-150 "
              "(₩110,000-210,000), $$$ about $150-250 (₩210,000-350,000), $$$$ above $250 (₩350,000).")
AGODA_CITY = 'seoul-kr'
ENV_KEYS = ('WTN_WP_USER', 'WTN_WP_APP_PASSWORD')
ENV_FILE = SITE / '.env'
SITE_NAME = 'worldtripnote'
# Other sites that share this pipeline: "site" in the spec picks one.
SITES = {
    'japanstaypicks': {
        'BUILD': ROOT / 'output' / 'japanstaypicks-build', 'WP': 'https://japanstaypicks.com',
        'STAY22_AID': 'worldtripnote', 'MAP_COLOR': '2b4c7e', 'AGODA_CITY': 'tokyo-jp',
        'ENV_KEYS': ('JSP_WP_USER', 'JSP_WP_APP_PASSWORD'), 'ENV_FILE': ROOT / 'sites' / 'japanstaypicks' / '.env',
        'CAPTION_EN': ("ryokan prices usually include dinner and breakfast for two. Price level per room per night: "
                       "$ under about $100 (¥15,000), $$ about $100-200 (¥15,000-30,000), $$$ about $200-400 "
                       "(¥30,000-60,000), $$$$ above $400 (¥60,000)."),
        'L10N': {'zh-tw': {'head': ['旅館', '類型', '價位', '評分', '位置', '特色'],
                           'caption': '評分來自Booking.com住客評價（{mon}）。日本旅館的價格通常含兩人的晚餐和早餐。'
                                      '每房每晚價位參考：$ 約NT$3,200（¥15,000）以下、$$ 約NT$3,200–6,400、'
                                      '$$$ 約NT$6,400–12,800、$$$$ 約NT$12,800（¥60,000）以上。實際依匯率變動。',
                           'map_group': '地圖上的{name}推薦旅館（附照片、評分和即時價格）：', 'map_live': '{name}周邊旅館的即時價格：',
                           'alt': '{name}的客房'}},
    },
}


def set_site(name):
    """Point the module globals at another site (World Trip Note is the default)."""
    global SITE_NAME, BUILD, WP, STAY22_AID, MAP_COLOR, CAPTION_EN, AGODA_CITY, ENV_KEYS, ENV_FILE, AGODA_CACHE
    if not name or name == SITE_NAME:
        return
    cfg = SITES.get(name)
    if not cfg:
        raise SystemExit(f'unknown site {name}; use one of worldtripnote, {", ".join(SITES)}')
    SITE_NAME = name
    BUILD, WP, STAY22_AID, MAP_COLOR = cfg['BUILD'], cfg['WP'], cfg['STAY22_AID'], cfg['MAP_COLOR']
    CAPTION_EN, AGODA_CITY, ENV_KEYS, ENV_FILE = cfg['CAPTION_EN'], cfg['AGODA_CITY'], cfg['ENV_KEYS'], cfg['ENV_FILE']
    AGODA_CACHE = BUILD / 'agoda-urls.json'
    for lang, over in cfg.get('L10N', {}).items():
        L10N[lang] = {**L10N[lang], **over}

# Minimum bar per article type (from the top-site benchmark, 레퍼런스-수익구조.md).
RULES = {
    'where-to-stay': {'words': 3500, 'images': 16, 'aff': 60, 'maps': 3, 'picks': True, 'faq': True},
    'hotel-list':    {'words': 3000, 'images': 14, 'aff': 60, 'maps': 1, 'picks': True, 'faq': True},
    'tour-compare':  {'words': 2500, 'images': 12, 'aff': 25, 'maps': 0, 'picks': True, 'faq': True},
    'how-to':        {'words': 1800, 'images': 8,  'aff': 3,  'maps': 0, 'picks': False, 'faq': True},
    'itinerary':     {'words': 3000, 'images': 18, 'aff': 20, 'maps': 1, 'picks': False, 'faq': True},
    'comparison':    {'words': 2000, 'images': 6,  'aff': 6, 'maps': 0, 'picks': True, 'faq': True},
    'list':          {'words': 2500, 'images': 14, 'aff': 10, 'maps': 1, 'picks': True, 'faq': True},   # things to do
    'attraction':    {'words': 2000, 'images': 10, 'aff': 6, 'maps': 1, 'picks': False, 'faq': True},  # one place or season
}
# Claims of first-hand experience we can't back up. The site never says it stayed/visited.
FAKE_EXPERIENCE = re.compile(
    r"\b(I|we)\s+(stayed|slept|checked in|checked out|booked (a|our|my) room|spent (a|two|three|\d+) nights?)\b"
    r"|\b(my|our) (stay|room|visit|trip) (at|to|in)\b|\bduring (my|our) stay\b|\bwe loved (our|the) room\b", re.I)
FAKE_EXPERIENCE_JA = re.compile(r"(私|僕|筆者|私たち)(が|は|も)[^。]{0,20}(泊まった|宿泊した|滞在した|泊まりました|宿泊しました|滞在しました|食べました|行ってきました)"
                                r"|(我|我們|筆者)[^。]{0,12}(住過|入住過|住了|入住了|待了|吃過)")


# ---------------------------------------------------------------- helpers
def load_env():
    env = {}
    p = ENV_FILE
    if p.exists():
        for line in p.read_text(encoding='utf-8').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                env[k.strip()] = v.strip().strip('"\'')
    import os
    for k in (*ENV_KEYS, 'TOURAPI_KEY'):  # GitHub Actions secrets
        if os.environ.get(k):
            env[k] = os.environ[k]
    env['WP_USER'], env['WP_APP_PASSWORD'] = env.get(ENV_KEYS[0]), env.get(ENV_KEYS[1])
    return env


LANG = 'en'  # language of the spec being built ("lang" in the spec); set by load_spec
# Station names and interface text of translated editions.
STATION_NAMES = {
    'ja': {'Myeongdong': '明洞', 'Euljiro 1-ga': '乙支路入口', 'Euljiro 3-ga': '乙支路3街', 'Euljiro 4-ga': '乙支路4街',
           'Hoehyeon': '会賢', 'Chungmuro': '忠武路', 'City Hall': '市庁', 'Seoul Station': 'ソウル駅',
           'Jonggak': '鐘閣', 'Gwanghwamun': '光化門', 'Anguk': '安国', 'Jongno 3-ga': '鍾路3街',
           "Incheon Int'l Airport Terminal 1": '仁川空港第1ターミナル', "Incheon Int'l Airport Terminal 2": '仁川空港第2ターミナル',
           'Airport Cargo Terminal': '空港貨物ターミナル', 'Unseo': '雲西', 'Yeongjong': '永宗',
           'Hongik University': '弘大入口', 'Hapjeong': '合井', 'Sangsu': '上水',
           'Mangwon': '望遠', 'Sinchon': '新村', 'Gajwa': '加佐',
           'Gangnam': '江南', 'Yeoksam': '駅三', 'Seolleung': '宣陵', 'Samseong': '三成', 'Bongeunsa': '奉恩寺', 'Samseong Jungang': '三成中央', 'Seonjeongneung': '宣靖陵', 'Eonju': '彦州', 'Sinnonhyeon': '新論峴', 'Nonhyeon': '論峴', 'Hak-dong': '鶴洞', 'Gangnam-gu Office': '江南区庁', 'Cheongdam': '清潭', 'Sinsa': '新沙', 'Apgujeong': '狎鴎亭', 'Express Bus Terminal': '高速ターミナル', 'Dongdaemun History & Culture Park': '東大門歴史文化公園', 'Dongdaemun': '東大門', 'Jamsil': '蚕室', 'Dongguk Univ.': '東大入口', 'Yeouido': '汝矣島', 'Hangangjin': '漢江鎮', 'Itaewon': '梨泰院', 'Apgujeong Rodeo': '狎鴎亭ロデオ', 'Hanti': '漢峙'},
    'zh-tw': {'Myeongdong': '明洞', 'Euljiro 1-ga': '乙支路入口', 'Euljiro 3-ga': '乙支路3街', 'Euljiro 4-ga': '乙支路4街',
              'Hoehyeon': '會賢', 'Chungmuro': '忠武路', 'City Hall': '市廳', 'Seoul Station': '首爾站',
              'Jonggak': '鐘閣', 'Gwanghwamun': '光化門', 'Anguk': '安國', 'Jongno 3-ga': '鍾路3街',
              "Incheon Int'l Airport Terminal 1": '仁川機場第一航廈', "Incheon Int'l Airport Terminal 2": '仁川機場第二航廈',
              'Airport Cargo Terminal': '機場貨運站', 'Unseo': '雲西', 'Yeongjong': '永宗',
              'Hongik University': '弘大入口', 'Hapjeong': '合井', 'Sangsu': '上水',
              'Mangwon': '望遠', 'Sinchon': '新村', 'Gajwa': '加佐',
              'Gangnam': '江南', 'Yeoksam': '驛三', 'Seolleung': '宣陵', 'Samseong': '三成', 'Bongeunsa': '奉恩寺', 'Samseong Jungang': '三成中央', 'Seonjeongneung': '宣靖陵', 'Eonju': '彥州', 'Sinnonhyeon': '新論峴', 'Nonhyeon': '論峴', 'Hak-dong': '鶴洞', 'Gangnam-gu Office': '江南區廳', 'Cheongdam': '清潭', 'Sinsa': '新沙', 'Apgujeong': '狎鷗亭', 'Express Bus Terminal': '高速巴士客運站', 'Dongdaemun History & Culture Park': '東大門歷史文化公園', 'Dongdaemun': '東大門', 'Jamsil': '蠶室', 'Dongguk Univ.': '東大入口', 'Yeouido': '汝矣島', 'Hangangjin': '漢江鎮', 'Itaewon': '梨泰院', 'Apgujeong Rodeo': '狎鷗亭羅德奧', 'Hanti': '漢峙'},
}
L10N = {
    'ja': {'lines_sep': '・', 'lines': '{n}号線', 'walk': '{st}駅（{ln}）まで徒歩{m}分', 'table_st': '{st}駅まで{m}分（{ln}）',
           'price': '価格帯：{p}', 'rating': 'Booking.com評価 {r}/10（{mon}時点）', 'month': '{y}年{m}月',
           'map_group': '{name}のおすすめホテルを地図で（写真・評価・最新料金つき）：', 'map_live': '{name}周辺のホテルの最新料金：',
           'head': ['ホテル', 'タイプ', '価格帯', '評価', '最寄り駅', '特徴'],
           'caption': '評価はBooking.comの宿泊者レビュー（{mon}時点）、徒歩時間は地図上の距離から算出。'
                      '1泊の価格帯の目安：$ 約1.2万円（₩110,000）未満、$$ 約1.2万〜2.2万円、$$$ 約2.2万〜3.7万円、$$$$ 約3.7万円（₩350,000）以上。為替により変わります。',
           'take': '私の結論：', 'alt': '{name}の客室', 'credit': '写真：', 'agoda': 'ja-jp', 'booking': 'ja'},
    'zh-tw': {'lines_sep': '、', 'lines': '{n}號線', 'walk': '步行{m}分鐘到{st}站（{ln}）', 'table_st': '{st}站 {m}分鐘（{ln}）',
              'price': '價位：{p}', 'rating': 'Booking.com評分 {r}/10（{mon}）', 'month': '{y}年{m}月',
              'map_group': '地圖上的{name}推薦飯店（附照片、評分和即時價格）：', 'map_live': '{name}周邊飯店的即時價格：',
              'head': ['飯店', '類型', '價位', '評分', '最近地鐵站', '特色'],
              'caption': '評分來自Booking.com住客評價（{mon}），步行時間依地圖距離估算。'
                         '每晚價位參考：$ 約NT$2,600（₩110,000）以下、$$ 約NT$2,600–4,900、$$$ 約NT$4,900–8,100、$$$$ 約NT$8,100（₩350,000）以上。實際依匯率變動。',
              'take': '我的結論：', 'alt': '{name}的客房', 'credit': '照片：', 'agoda': 'zh-tw', 'booking': 'zh-tw'},
}


def local_station(st):
    """('Euljiro 3-ga', 'Lines 2, 3') -> ('乙支路3街', '2・3号線') in the spec's language."""
    L = L10N[LANG]
    nums = re.findall(r'\d+', st['lines'])
    lines = L['lines'].format(n=L['lines_sep'].join(nums)) if nums else ''
    extra = {'ja': {'AREX': '空港鉄道', 'Gyeongui-Jungang': '京義中央線', 'Suin-Bundang': '水仁・盆唐線', 'Sinbundang': '新盆唐線'},
             'zh-tw': {'AREX': '機場快線', 'Gyeongui-Jungang': '京義中央線', 'Suin-Bundang': '水仁盆唐線', 'Sinbundang': '新盆唐線'}}[LANG]
    more = [v for k, v in extra.items() if k in st['lines']]
    lines = L['lines_sep'].join([x for x in [lines] + more if x]) or st['lines']
    return STATION_NAMES[LANG].get(st['name'], st['name']), lines


def esc(s):
    return html.escape(str(s or ''), quote=True)


def booking_url(query):
    u = 'https://www.booking.com/searchresults.html?ss=' + urllib.parse.quote_plus(query)
    return u + '&lang=' + L10N[LANG]['booking'] if LANG != 'en' else u


AGODA_CACHE = BUILD / 'agoda-urls.json'


def slugify(name):
    s = name.lower().replace('&', 'and').replace('é', 'e').replace('è', 'e')
    s = re.sub(r"[’'.,()]", '', s)
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')


def url_ok(url):
    rq = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Macintosh) Chrome/131'})
    try:
        with urllib.request.urlopen(rq, timeout=20) as r:
            return r.status == 200 and 'pagenotfound' not in r.geturl() and '/city/' not in r.geturl()  # unknown hotels redirect to the city list
    except Exception:
        return False


def agoda_url(name, slug=None, city='seoul-kr'):
    """Agoda hotel page for a hotel, verified live (Stay22 Lift turns it into an affiliate link)."""
    cache = json.loads(AGODA_CACHE.read_text(encoding='utf-8')) if AGODA_CACHE.exists() else {}
    if name in cache and (cache[name] or not slug):  # retry when a slug is given
        return agoda_local(cache[name])
    tries = [slug] if slug else []
    base = slugify(name)
    tries += [base, re.sub(r'-(seoul|hotel)$', '', base), base.replace('-seoul-', '-')]
    found = ''
    for t in dict.fromkeys(x for x in tries if x):
        u = t if t.startswith('http') else f'https://www.agoda.com/{t}/hotel/{city}.html'
        if url_ok(u):
            found = u
            break
    cache[name] = found
    AGODA_CACHE.parent.mkdir(parents=True, exist_ok=True)
    AGODA_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding='utf-8')
    return agoda_local(found)


def agoda_local(u):
    return u.replace('https://www.agoda.com/', f"https://www.agoda.com/{L10N[LANG]['agoda']}/", 1) if (u and LANG != 'en') else u


def sc_attr(s):
    """Value safe inside a shortcode attribute."""
    return str(s or '').replace('"', '&quot;').replace('[', '(').replace(']', ')')


def block(name, inner, attrs=None):
    a = (' ' + json.dumps(attrs, ensure_ascii=False, separators=(',', ':'))) if attrs else ''
    return f'<!-- wp:{name}{a} -->\n{inner}\n<!-- /wp:{name} -->'


def load_spec(path):
    spec = json.loads(Path(path).read_text(encoding='utf-8'))
    for k in ('slug', 'title', 'type', 'category', 'blocks'):
        if k not in spec:
            raise SystemExit(f'spec missing "{k}"')
    if spec['type'] not in RULES:
        raise SystemExit(f'unknown type {spec["type"]}; use one of {", ".join(RULES)}')
    set_site(spec.get('site'))
    image_slots(spec)  # assign stable photo keys
    spec['_path'] = str(path)
    global LANG
    LANG = spec.get('lang', 'en')
    return spec


def source_dir(spec):
    """Build folder of the English post a translation reuses photos from (None for English posts)."""
    return BUILD / spec['translation_of'] if spec.get('translation_of') else None


def load_photos(spec):
    """photos.json of the post; a translation uses the English post's photos with its own alt text."""
    src = source_dir(spec) or build_dir(spec)
    pj = src / 'photos.json'
    photos_ = json.loads(pj.read_text(encoding='utf-8')) if pj.exists() else {}
    if spec.get('translation_of'):
        alts = {k: b.get('alt') for k, b in image_slots(spec) if b.get('alt')}
        for b in spec['blocks']:
            if b.get('t') == 'hotel' and b.get('photo_alt'):
                alts['hotel-' + slugify(b.get('booking') or b['name'])] = b['photo_alt']
        for k, p in photos_.items():
            if k in alts:
                p['alt'] = alts[k]
            if LANG != 'en':
                p['credit'] = re.sub(r'^Photo: ', L10N[LANG]['credit'], p.get('credit', ''))
    return photos_


def build_dir(spec):
    d = BUILD / spec['slug']
    (d / 'img').mkdir(parents=True, exist_ok=True)
    return d


STATIONS = json.loads((HERE / 'stations.json').read_text(encoding='utf-8'))['stations']


MAX_WALK = 30  # stations.json covers Seoul only: beyond this, a city has no listed station (Busan, Gyeongju, Jeju)


def nearest_stations(lat, lng, n=1):
    """Closest subway stations with an estimated walk (map distance x1.3 at 80 m/min, rounded up).
    Stations more than MAX_WALK minutes away are dropped, so the list can be empty."""
    import math

    def dist(s):
        p1, p2 = math.radians(lat), math.radians(s['lat'])
        dp, dl = p2 - p1, math.radians(s['lng'] - lng)
        return 2 * 6371000 * math.asin(math.sqrt(math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2))
    out = []
    for m, st in sorted((dist(x), i) for i, x in enumerate(STATIONS))[:n]:
        x = STATIONS[st]
        mins = max(2, math.ceil(m * 1.3 / 80))
        if mins <= MAX_WALK:
            out.append({'name': x['name'], 'lines': x['lines'], 'min': mins})
    return out


def walk_text(b):
    if b.get('access'):  # e.g. airport hotels: "Free shuttle from T1 and T2" beats a long walk time
        return b['access']
    if not (b.get('lat') and b.get('lng')):
        return ''
    near = nearest_stations(b['lat'], b['lng'])
    if not near:
        return ''
    s = near[0]
    if LANG != 'en':
        name, lines = local_station(s)
        return L10N[LANG]['walk'].format(st=name, ln=lines, m=s['min'])
    return f"{s['min']} min walk to {s['name']} Station ({s['lines']})"


def short_walk(b):
    """'3 min to Samseong' for the picks list (access text for airport hotels)."""
    if b.get('access'):
        return b['access']
    if not (b.get('lat') and b.get('lng')):
        return ''
    near = nearest_stations(b['lat'], b['lng'])
    if not near:
        return ''
    s = near[0]
    name = local_station(s)[0] if LANG != 'en' else s['name']
    return {'en': '{m} min to {st}', 'ja': '{st}駅まで徒歩{m}分', 'zh-tw': '步行{m}分鐘到{st}站'}[LANG].format(st=name, m=s['min'])



def month_label(spec):
    import datetime
    try:
        d = datetime.date.fromisoformat(spec.get('checked', ''))
        return L10N[LANG]['month'].format(y=d.year, m=d.month) if LANG != 'en' else d.strftime('%b %Y')
    except ValueError:
        return spec.get('checked', '')


def price_line(b, spec):
    bits = []
    if LANG != 'en':
        if b.get('price'):
            bits.append(L10N[LANG]['price'].format(p=b['price']))
        if b.get('rating'):
            bits.append(L10N[LANG]['rating'].format(r=b['rating'], mon=month_label(spec)))
        return ' · '.join(bits)
    if b.get('price'):
        bits.append(f"Price level: {b['price']}")
    if b.get('rating'):
        bits.append(f"Guest rating {b['rating']}/10 on Booking.com ({month_label(spec)})")
    return ' · '.join(bits)


def hotel_booking_url(b):
    """Booking.com page of the exact hotel when the spec gives its slug; name search otherwise.
    (A name search often lists other hotels first, so stay posts must give the slug.)"""
    if b.get('booking'):
        cc = 'kr' if SITE_NAME == 'worldtripnote' else 'jp'  # the wrong country gives a 404
        return f"https://www.booking.com/hotel/{cc}/{b['booking']}{'.' + L10N[LANG]['booking'] if LANG != 'en' else ''}.html"
    return booking_url(b.get('search') or b['name'])


def hotels_in(spec):
    return {b['name']: hotel_booking_url(b) for b in spec['blocks'] if b.get('t') == 'hotel'}


# ---------------------------------------------------------------- photos
def image_slots(spec):
    """Each photo slot gets a stable key from its query (not its position), so adding or
    removing a photo never shifts the other photos or their alt text."""
    slots = []
    if spec.get('featured'):
        slots.append(('featured', spec['featured']))
    seen = set()
    for b in spec['blocks']:
        if b.get('t') == 'img':
            if not b.get('key') or b['key'] in seen:
                base = 'img-' + slugify(b['query'].split('|')[0])[:32]
                k, n = base, 2
                while k in seen:
                    k, n = f'{base}-{n}', n + 1
                b['key'] = k
            seen.add(b['key'])
            slots.append((b['key'], b))
    return slots



def on_topic(c, en, ko):
    """True when the photo's own title names the place we asked for (so the alt text stays true).
    KTO photos: the Korean query appears in the title. Commons: the whole English query appears as a phrase."""
    title = c.get('title') or ''
    if c['source'].startswith('kto') and ko:
        return re.sub(r'\s', '', ko) in re.sub(r'\s', '', title)
    norm = lambda x: ' '.join(re.findall(r'[a-z0-9]+', x.lower()))
    return bool(en) and norm(en) in norm(title)


def hotel_photos(spec, d, picks):
    """Room photo for each hotel card ("photo": image URL, usually the hotel's own photo on Booking.com)."""
    from PIL import Image
    for b in spec['blocks']:
        if b.get('t') != 'hotel' or not b.get('photo'):
            continue
        key = 'hotel-' + slugify(b.get('booking') or b['name'])
        f = d / 'img' / f'{spec["slug"]}-{key}.webp'
        # "photo_crop": [left, top, right, bottom] shares of width/height to cut (text banners, white borders)
        crop = [float(x) for x in (b.get('photo_crop') or [0, 0, 0, 0])]
        if key not in picks or picks[key]['url'] != b['photo'] or picks[key].get('crop', [0, 0, 0, 0]) != crop or not f.exists():
            req = urllib.request.Request(b['photo'], headers={'User-Agent': 'Mozilla/5.0'})
            img = Image.open(io.BytesIO(urllib.request.urlopen(req, timeout=30).read())).convert('RGB')
            if any(crop):
                w, h = img.size
                img = img.crop((round(w * crop[0]), round(h * crop[1]), round(w * (1 - crop[2])), round(h * (1 - crop[3]))))
            img.save(f, 'WEBP', quality=90, method=6)
        picks[key] = {'file': f.name, 'url': b['photo'], 'alt': b.get('photo_alt') or f"A guest room at {b['name']}",
                      'credit': f"Photo: {b['name']}", 'hotel': True, 'crop': crop}
        # "gallery": up to 3 more of the hotel's own photos (bathroom, lobby, pool) shown as a strip under the main one
        for n, g in enumerate(b.get('gallery', [])[:3], 1):
            url, alt = (g, '') if isinstance(g, str) else (g['url'], g.get('alt', ''))
            gk = f'{key}-g{n}'
            gf = d / 'img' / f'{spec["slug"]}-{gk}.webp'
            if gk not in picks or picks[gk]['url'] != url or not gf.exists():
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                im = Image.open(io.BytesIO(urllib.request.urlopen(req, timeout=30).read())).convert('RGB')
                im.thumbnail((900, 900))
                im.save(gf, 'WEBP', quality=85, method=6)
            picks[gk] = {'file': gf.name, 'url': url, 'alt': alt or f"{b['name']} ({n})",
                         'credit': f"Photo: {b.get('name_en') or b['name']}", 'hotel': True}


def cmd_photos(spec, quiet=False):
    d = build_dir(spec)
    picks_path = d / 'photos.json'
    picks = json.loads(picks_path.read_text(encoding='utf-8')) if picks_path.exists() else {}
    (d / 'img').mkdir(parents=True, exist_ok=True)
    hotel_photos(spec, d, picks)
    used = {p['url'] for p in picks.values()}
    key = finder.tourapi_key()
    for slot, b in image_slots(spec):
        if b.get('url'):  # a chosen photo (e.g. the hotel's own photo for the featured image)
            f = f"{spec['slug'][:40]}-{slot}-{slugify(b['url'].split('/')[-1].split('.')[0])[:12]}.webp"
            crop = [float(x) for x in (b.get('photo_crop') or [0, 0, 0, 0])]  # cut text badges / logos
            if not (slot in picks and picks[slot]['url'] == b['url'] and picks[slot].get('crop', [0, 0, 0, 0]) == crop
                    and (d / 'img' / f).exists()):
                from PIL import Image
                req = urllib.request.Request(b['url'], headers={'User-Agent': 'Mozilla/5.0'})
                img = Image.open(io.BytesIO(urllib.request.urlopen(req, timeout=30).read())).convert('RGB')
                if any(crop):
                    W, H = img.size
                    img = img.crop((round(W * crop[0]), round(H * crop[1]), round(W * (1 - crop[2])), round(H * (1 - crop[3]))))
                if img.width > 2400:
                    img = img.resize((2400, round(img.height * 2400 / img.width)), Image.LANCZOS)
                img.save(d / 'img' / f, 'WEBP', quality=88, method=6)
            picks[slot] = {'file': f, 'query': b.get('query', ''), 'url': b['url'], 'alt': b['alt'],
                           'credit': b.get('credit', ''), 'source': 'chosen', 'title': b['alt'], 'crop': crop}
            continue
        if slot in picks and (d / 'img' / picks[slot]['file']).exists():
            if b.get('alt'):
                picks[slot]['alt'] = b['alt']  # the spec's alt wins, so fixing it after review sticks
            if b.get('reroll') and picks[slot]['url'] in b['reroll']:
                del picks[slot]
            else:
                continue
        en, _, ko = b['query'].partition('|')
        en, ko = en.strip(), (ko.strip() or en.strip())
        min_w = 1200 if slot == 'featured' else 900
        cands = []
        order = b.get('sources') or (['commons'] if SITE_NAME != 'worldtripnote'  # KTO photos cover Korea only
                                     else ['commons', 'kto-gallery', 'kto-tour'] if slot == 'featured'
                                     else ['kto-gallery', 'kto-tour', 'commons'])
        for src in order:
            try:
                if src == 'kto-gallery' and key:
                    cands += finder.kto_gallery(ko, key, 6)
                elif src == 'kto-tour' and key:
                    cands += finder.kto_tour(ko, key, 6) or finder.kto_tour(en, key, 6, service='EngService2')
                elif src == 'commons':
                    cands += finder.commons(en, 6, min_width=1600)
            except Exception as e:
                print(f'  {slot}: {src} failed ({str(e)[:80]})')
            cands = [c for c in cands if c['url'] not in used and (c.get('width') or 0) >= min_w]
            if any(on_topic(c, en, ko) for c in cands):
                break
        if not cands:
            print(f'  {slot}: NO PHOTO for "{b["query"]}" -> change the query in the spec')
            continue
        good = [c for c in cands if on_topic(c, en, ko)]
        if not good:
            print(f'  {slot}: no photo that clearly shows "{b["query"]}" (best: {cands[0].get("title","")[:40]}) '
                  f'-> skipped; change the query')
            continue
        c = good[0]
        f = f"{spec['slug'][:40]}-{slot}.webp"
        save_webp(c['url'], d / 'img' / f)
        used.add(c['url'])
        picks[slot] = {'file': f, 'query': b['query'], 'url': c['url'], 'alt': b.get('alt') or c.get('title', ''), 'credit': c['credit'],
                       'link': c.get('page', ''), 'license': c['license'], 'modifiable': c.get('modifiable', True),
                       'source': c['source'], 'title': c.get('title', '')}
        if not quiet:
            print(f'  {slot}: {c["source"]} {c.get("width")}px  {c.get("title","")[:40]}')
    picks_path.write_text(json.dumps(picks, ensure_ascii=False, indent=1), encoding='utf-8')
    review_sheet(spec, picks, d / 'picks.jpg')
    return picks


def review_sheet(spec, picks, path):
    """Picked photo + its alt text side by side, to check that every alt is true."""
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype('/System/Library/Fonts/AppleSDGothicNeo.ttc', 13)
    except Exception:
        font = None
    keys = [k for k, _ in image_slots(spec) if k in picks and (path.parent / 'img' / picks[k]['file']).exists()]
    w, h = 300, 200
    sheet = Image.new('RGB', (3 * w, max(1, (len(keys) + 2) // 3) * (h + 44)), 'white')
    d = ImageDraw.Draw(sheet)
    for i, k in enumerate(keys):
        im = Image.open(path.parent / 'img' / picks[k]['file']).convert('RGB')
        im.thumbnail((w - 6, h))
        x, y = (i % 3) * w, (i // 3) * (h + 44)
        sheet.paste(im, (x, y))
        d.text((x + 3, y + h + 2), f"{k} | {picks[k]['title'][:30]}", fill='black', font=font)
        d.text((x + 3, y + h + 20), picks[k]['alt'][:44], fill='#a33', font=font)
    sheet.save(path, quality=80)


def save_webp(url, path, max_w=1600):
    from PIL import Image
    img = Image.open(io.BytesIO(finder._get(url))).convert('RGB')
    if img.width > max_w:  # downscale only; never crop (KOGL Type3 forbids modification)
        img = img.resize((max_w, round(img.height * max_w / img.width)), Image.LANCZOS)
    img.save(path, 'WEBP', quality=82, method=6)


# ---------------------------------------------------------------- render
def link_hotels(text, hotels, done):
    """Turn the first plain mention of each hotel into a booking link (outside existing <a>)."""
    for name, url in hotels.items():
        if name in done or name not in text:
            continue
        parts = re.split(r'(<a\b.*?</a>)', text, flags=re.S)
        for i, p in enumerate(parts):
            if not p.startswith('<a') and name in p:
                parts[i] = p.replace(name, f'<a href="{esc(url)}" target="_blank" rel="sponsored nofollow noopener" data-wtn-partner="Booking.com" data-wtn-placement="inline">{esc(name)}</a>', 1)
                done.add(name)
                break
        text = ''.join(parts)
    return text


def partner_of(url):
    for host, name in (('getyourguide.', 'GetYourGuide'), ('klook.', 'Klook'), ('agoda.', 'Agoda'), ('trip.com', 'Trip.com'),
                       ('booking.', 'Booking.com')):
        if host in url:
            return name
    return 'Partner'


import re
PC_LABELS = {'en': '<strong>The good and the not-so-good:</strong>', 'ja': '<strong>良い点・気になる点：</strong>', 'zh-tw': '<strong>優點與缺點：</strong>'}
PC_CUES = {
 'en': r"complain|negative|weak point|downside|trade-off|know before|to know|careful|the catch|however|gripe|but |weak|light sleepers|on the flip side|drawback|minus|issue|only real|note that|be aware|worth knowing",
 'ja': r"不満|弱点|意外|唯一|注意|知っておき|一方|その代わり|気になる|難点|ただし|デメリット|残念|マイナス",
 'zh-tw': r"缺點|抱怨|注意|要知道|代價|不過|美中不足|小問題|缺憾|可惜|扣分",
}
def sentences(text, lang):
    if lang == 'en':
        parts = re.split(r'(?<=[.!?])\s+(?=[A-Z<"(])', text)
    else:
        parts = re.split(r'(?<=[。！？])', text)
    return [p.strip() for p in parts if p.strip()]
def split_pc(body, lang):
    s = sentences(body, lang)
    cut = None
    for i, x in enumerate(s):
        if i and re.search(PC_CUES[lang], x, re.I):
            cut = i; break
    if cut is None:
        if len(s) < 2: return None
        cut = len(s) - 1
    pros, cons = s[:cut], s[cut:]
    # merge a short cue lead-in ("Two things to know." / "知っておきたい点は2つ。") into the next sentence
    if len(cons) > 1 and len(cons[0]) < (30 if lang == 'en' else 14):
        cons = [cons[0] + ' ' + cons[1]] + cons[2:] if lang == 'en' else [cons[0] + cons[1]] + cons[2:]
    if lang == 'en':
        pros = [p[0].upper() + p[1:] for p in pros]
        cons = [c[0].upper() + c[1:] for c in cons]
    return pros, cons

PC_VERB = (r"n't\b|\b(is|are|was|were|be|been|can|could|may|might|will|would|has|have|had|do|does|did|feel|feels|find|finds|found|"
           r"mention|mentions|mentioned|wish|wished|want|wants|wanted|get|gets|got|need|needs|charge|charges|close|closes|open|opens|"
           r"take|takes|let|lets|seem|seems|sit|sits|catch|catches|cost|costs|stop|stops|come|comes|say|says|said|note|noted|"
           r"notice|noticed|complain|complained|lack|lacks|run|runs|show|shows|smell|smells|look|looks|make|makes|go|goes|"
           r"there's|it's|that's)\b")
PC_HEAD = {'en': ('What guests love', 'Know before you book'), 'ja': ('宿泊者の高評価ポイント', '予約前に知っておきたいこと'),
           'zh-tw': ('住客好評', '訂房前要知道')}


def render_pc(body, ctx):
    """'The good and the not-so-good' paragraph -> two scannable boxes of bullets (pros / cons)."""
    r = split_pc(body, LANG)
    if not r:
        return None
    hotels, done = ctx['hotels'], ctx['linked']
    def box(items, head, icon, fg, bg, extra=''):
        lis = ''.join(f'<li style="margin:0 0 4px">{link_hotels(x, hotels, done)}</li>' for x in items)
        return (f'<div style="background:{bg};border-radius:10px;padding:12px 16px 8px">'
                f'<p style="margin:0 0 6px;font-weight:700;font-size:15px;color:{fg}">{icon} {head}</p>{extra}'
                f'<ul style="margin:0;padding-left:1.15em;font-size:16px;line-height:1.55">{lis}</ul></div>')
    h = PC_HEAD[LANG]
    pros, cons = r
    # cons written as "Lead: a, b and c" -> one short bullet per item
    if len(cons) == 1 and LANG == 'en':  # Chinese commas join clauses as often as they list items: never split those
        m = re.match(r'^([^:：]{3,60})[:：]\s*(.+)$', cons[0])
        if m:
            items = re.split(r',\s*(?:and\s+)?|，|；|;', m.group(2).rstrip('.。'))  # not 、: it lists nouns inside one point
            items = [x.strip() for x in items if len(x.strip()) > 3]
            def ok(x):  # every piece must read as a full point, not half of a phrase ("the low, floor-style beds")
                if re.match(r'(though|so|but|which|while|plus|although)\b|(所以|但|不過|而且|而|也|ただし|でも)', x.strip(), re.I):
                    return False  # a clause that leans on the previous one: keep the sentence whole
                if LANG == 'en' and not re.search(PC_VERB, x, re.I):
                    return False  # no verb: a fragment such as "ornate rooms too heavy"
                return len(x) < 110 and (len(x.split()) >= 3 if LANG == 'en' else len(x) >= 6)
            if 2 <= len(items) <= 5 and all(ok(x) for x in items):
                cons = [(x[0].upper() + x[1:]) if LANG == 'en' else x for x in items]
    # guest subscores as small badges above the pros
    lab = {'en': r'\b(location|staff|comfort|cleanliness|value(?: for money)?|facilities|Wi-Fi|breakfast)\s*\((\d\.\d)\)',
           'ja': r'(立地|スタッフ|快適さ|清潔さ|コスパ|設備|朝食)(\d\.\d)',
           'zh-tw': r'(位置|員工|舒適度|乾淨度|清潔度|CP值|設施|早餐)(\d\.\d)'}[LANG]
    seen, chips = set(), []
    for k, v in re.findall(lab, ' '.join(pros), re.I):
        if k.lower() not in seen and len(chips) < 4:
            seen.add(k.lower())
            chips.append(f'<span style="display:inline-block;margin:0 6px 6px 0;padding:2px 9px;border-radius:999px;background:#fff;'
                         f'border:1px solid #cfe3dc;font-size:13px;color:#1f6f63">{esc(k[0].upper() + k[1:] if LANG == "en" else k)} <b>{v}</b></span>')
    head_extra = ('<div>' + ''.join(chips) + '</div>') if len(chips) >= 2 else ''
    if head_extra and LANG == 'en':  # the badges carry the numbers; keep the sentence clean
        pros = [re.sub(r'\s\((\d\.\d)\)', '', x) for x in pros]
    r = (pros, cons)
    html = ('<div class="wtn-pc" style="display:grid;gap:10px;margin:0.6em 0 1em">'
            + box(r[0], h[0], '👍', '#1f6f63', '#eef6f3', head_extra) + box(r[1], h[1], '⚠️', '#9a3a2a', '#fbf1ec') + '</div>')
    return block('html', html)


METHOD_NOTE = {
    'en': {'stay': 'Every place in this guide is rated 8 or higher by guests, with plenty of reviews, and we read what guests love and complain about before picking it. No place can pay to be listed, and prices change daily, so check the live rate for your dates.',
           'tour': 'Every tour in this guide is well rated by hundreds of travelers, and we compared what each one includes, how long it takes and what reviewers complain about. No operator can pay to be listed, and prices change, so we link to live availability.'},
    'ja': {'stay': 'この記事の宿はすべて口コミ評価8以上・口コミ数の多いところだけで、宿泊者が評価する点と不満な点を読んだうえで選んでいます。掲載料は受け取っていません。料金は毎日変わるので、日程を入れて最新料金を確認してください。',
           'tour': 'この記事のツアーはどれも多くの旅行者から高く評価されていて、含まれる内容、所要時間、口コミでの不満点を比べて選んでいます。掲載料は受け取っていません。料金は変わるため、最新の空き状況へのリンクをつけています。'},
    'zh-tw': {'stay': '這篇的住宿全部是住客評分8以上、評論數多的地方，我們看過住客稱讚和抱怨的內容才挑選。住宿無法付費上榜；房價每天變動，請用你的日期查即時房價。',
              'tour': '這篇的行程都獲得大量旅客好評，我們比較了包含的內容、所需時間和評論中的抱怨才挑選。業者無法付費上榜；價格會變動，所以附上即時可預訂日期的連結。'},
}


# used when a listed hotel is rated under 8, so the note never claims "all 8 or higher"
METHOD_NOTE_LOW = {
    'en': ('Every place in this guide is rated 8 or higher by guests, with plenty of reviews, and we read', 'We read'),
    'ja': ('この記事の宿はすべて口コミ評価8以上・口コミ数の多いところだけで、宿泊者が', 'この記事の宿は、宿泊者が'),
    'zh-tw': ('這篇的住宿全部是住客評分8以上、評論數多的地方，我們', '這篇的住宿，我們'),
}


def method_note(spec, kind):
    note = METHOD_NOTE[LANG][kind]
    low = any(re.match(r'[0-7](\.\d)?$', str(b.get('rating') or '')) for b in spec.get('blocks', []) if b.get('t') == 'hotel')
    return note.replace(*METHOD_NOTE_LOW[LANG]) if low and kind == 'stay' else note


def render_block(b, ctx):
    t = b['t']
    hotels, done = ctx['hotels'], ctx['linked']
    if t == 'p':
        if b['text'].startswith(PC_LABELS[LANG]):
            pc = render_pc(b['text'][len(PC_LABELS[LANG]):].strip(), ctx)
            if pc:
                return pc
        return block('paragraph', f'<p>{link_hotels(b["text"], hotels, done)}</p>')
    if t in ('h2', 'h3'):
        lvl = int(t[1])
        if lvl == 2:
            done.clear()  # each section links its first mention of a hotel again (top-site pattern)
        return block('heading', f'<h{lvl} class="wp-block-heading">{esc(b["text"])}</h{lvl}>', None if lvl == 2 else {'level': lvl})
    if t == 'ul':
        items = ''.join(f'<li>{link_hotels(x, hotels, done)}</li>' for x in b['items'])
        return block('list', f'<ul>{items}</ul>')
    if t == 'tip' and re.search(r'How we chose|選び方|我們怎麼', b.get('title', '')):
        # method note: one quiet sentence, no box, no booking-site name up front (the table caption cites the ratings source)
        kind = 'tour' if 'tour' in ctx['spec'].get('type', '') else 'stay'
        return (f'<!-- wp:paragraph {{"className":"wtn-method"}} -->\n<p class="wtn-method" style="font-size:0.9em;color:#666">'
                f'{method_note(ctx["spec"], kind)}</p>\n<!-- /wp:paragraph -->')
    if t == 'tip':
        return block('shortcode', f'[wtn_tip type="{b.get("type","tip")}" title="{sc_attr(b.get("title",""))}"]{b["text"]}[/wtn_tip]')
    if t == 'picks':
        lines = []
        for it in b['items']:
            name = it.get('hotel') or it.get('name')
            url = it.get('url') or hotels.get(name) or booking_url(it.get('search') or name)
            line = f'{it.get("icon","")} | {it["label"]} | {name} | {url} | {it.get("partner") or ("Booking.com" if not it.get("url") else partner_of(url))}'
            hb = next((x for x in ctx['spec']['blocks'] if x.get('t') == 'hotel' and x['name'] == name), None)
            if hb and hb.get('photo'):  # photo, rating and walk time in the list itself
                meta = ' · '.join(x for x in (f"★ {hb['rating']}" if hb.get('rating') else '', short_walk(hb)) if x)
                line += f' | __MID_hotel-{slugify(hb.get("booking") or hb["name"])}__ | {meta.replace("|", "/")}'
            lines.append(line)
        return block('shortcode', f'[wtn_picks title="{sc_attr(b.get("title","Short on time? Our top picks"))}"]\n' + '\n'.join(lines) + '\n[/wtn_picks]')
    if t == 'compare':
        rows = []
        for it in b['items']:
            specs = '|'.join(f'{k}:{v}' for k, v in it.get('specs', {}).items())
            rows.append(
                f'[wtn_item name="{sc_attr(it["name"])}" label="{sc_attr(it.get("label",""))}"'
                + (' best="yes"' if it.get('best') else '')
                + f' specs="{sc_attr(specs)}" pros="{sc_attr("|".join(it.get("pros", [])))}" cons="{sc_attr("|".join(it.get("cons", [])))}"'
                + f' url="{esc(it.get("url") or booking_url(it.get("search") or it["name"]))}"'
                + f' partner="{sc_attr(it.get("partner") or (partner_of(it["url"]) if it.get("url") else "Booking.com"))}" button="{sc_attr(it.get("button","See hotels"))}"]')
        return block('shortcode', f'[wtn_compare title="{sc_attr(b.get("title",""))}"]\n' + '\n'.join(rows) + '\n[/wtn_compare]')
    if t == 'hotel':
        done.add(b['name'])
        area = ' · '.join(x for x in (b.get('area', ''), walk_text(b)) if x)
        attrs = {'badge': b.get('badge', ''), 'name': b['name'], 'area': area, 'price': price_line(b, ctx['spec']),
                 'reasons': '\n'.join(b.get('reasons', [])), 'bookingUrl': hotel_booking_url(b)}
        if b.get('photo'):
            attrs['imageId'] = '__MEDIA_hotel-' + slugify(b.get('booking') or b['name']) + '__'
            attrs['imageAlt'] = b.get('photo_alt') or (L10N[LANG]['alt'].format(name=b['name']) if LANG != 'en' else f"A guest room at {b['name']}")
        if b.get('gallery'):
            k0 = 'hotel-' + slugify(b.get('booking') or b['name'])
            attrs['gallery'] = [f'__MEDIA_{k0}-g{n}__' for n in range(1, min(3, len(b['gallery'])) + 1)]
        ag = agoda_url(b.get('name_en') or b['name'], b.get('agoda'), ctx['spec'].get('agoda_city', AGODA_CITY))
        if ag:
            attrs['agodaUrl'] = ag  # Agoda first: often cheaper for Korean hotels
        else:
            print(f'  agoda: no page found for "{b["name"]}" (add "agoda": "<slug>" to the hotel block)')
        return f'<!-- wp:wtn/hotel-card {json.dumps(attrs, ensure_ascii=False, separators=(",", ":"))} /-->'
    if t == 'map':
        params = {'aid': STAY22_AID, 'maincolor': MAP_COLOR, 'hidebrandlogo': 'true'}
        if SITE_NAME != 'worldtripnote':
            params['campaign'] = SITE_NAME  # same Stay22 account: tell the sites apart in reports
        group = ctx['map_groups'].get(id(b)) if b.get('hotels') else None
        lat, lng = b.get('lat'), b.get('lng')
        if group:
            # Only the hotels we recommend, with their photos, ratings and live prices in the list.
            params.update(onlyhcids=','.join(str(h['hcid']) for h in group), showhotels='true',
                          hotelsapi='booking', listviewexpand='true')
            lat = lat or round(sum(h['lat'] for h in group) / len(group), 5)
            lng = lng or round(sum(h['lng'] for h in group) / len(group), 5)
        params.update(lat=lat, lng=lng, zoom=b.get('zoom', 15))
        src = 'https://www.stay22.com/embed/gm?' + urllib.parse.urlencode(params)
        if LANG != 'en':
            label = b.get('lead') or L10N[LANG]['map_group' if group else 'map_live'].format(name=b['name'])
        else:
            label = b.get('lead') or (f"Our {b['name']} picks on the map, with photos and live prices:" if group
                                      else f"Live prices for hotels around {b['name']}:")
        lead = block('paragraph', f'<p><strong>{esc(label)}</strong></p>')
        frame = (f'<div class="wtn-stay-map"><iframe title="{esc(label)}" src="{esc(src)}" '
                 f'width="100%" height="{b.get("height", 520 if group else 460)}" loading="lazy" style="border:0;border-radius:12px" '
                 f'referrerpolicy="no-referrer-when-downgrade"></iframe></div>')
        return lead + '\n\n' + block('html', frame)
    if t == 'img':
        p = ctx['photos'].get(b['key'])
        if not p:
            return ''
        return '{{IMG:' + b['key'] + '}}'
    if t == 'faq':
        done.clear()
        out = [block('heading', f'<h2 class="wp-block-heading">{esc(b.get("title","FAQ"))}</h2>')]
        for it in b['items']:
            out.append(block('heading', f'<h3 class="wp-block-heading">{esc(it["q"])}</h3>', {'level': 3}))
            out.append(block('paragraph', f'<p>{link_hotels(it["a"], hotels, done)}</p>'))
        return '\n\n'.join(out)
    if t == 'hotel-table':
        rows = []
        for h in [x for x in ctx['spec']['blocks'] if x.get('t') == 'hotel']:
            if h.get('access'):
                st = h['access']
            elif not walk_text(h):  # no subway nearby: show the area instead
                st = h.get('area', '')
            elif LANG != 'en' and h.get('lat'):
                s0 = nearest_stations(h['lat'], h['lng'])[0]
                nm, ln = local_station(s0)
                st = L10N[LANG]['table_st'].format(st=nm, m=s0['min'], ln=ln)
            else:
                st = walk_text(h).replace(' walk to ', ' to ').replace(' Station', '')
            name = (f'<a href="{esc(hotel_booking_url(h))}" target="_blank" rel="sponsored nofollow noopener" '
                    f'data-wtn-partner="Booking.com" data-wtn-placement="table">{esc(h["name"])}</a>')
            rows.append(f'<tr><td>{name}</td><td>{esc(h.get("badge", ""))}</td><td>{esc(h.get("price", ""))}</td>'
                        f'<td>{esc(h.get("rating", ""))}</td><td>{esc(st)}</td><td>{esc(h.get("highlight", ""))}</td></tr>')
        acc = any(x.get('access') or not walk_text(x) for x in ctx['spec']['blocks'] if x.get('t') == 'hotel')
        head = ('<tr><th>Hotel</th><th>Type</th><th>Price</th><th>Rating</th><th>'
                + ('Getting there' if acc else ('Nearest station' if SITE_NAME != 'worldtripnote' else 'Nearest subway')) + '</th><th>Stand-out</th></tr>')
        if LANG != 'en':
            hd = list(L10N[LANG]['head'])
            if acc:
                hd[4] = {'ja': 'アクセス', 'zh-tw': '交通方式'}.get(LANG, hd[4])
            head = '<tr>' + ''.join(f'<th>{x}</th>' for x in hd) + '</tr>'
            b = dict(b, caption=b.get('caption') or L10N[LANG]['caption'].format(mon=month_label(ctx['spec'])))
        cap = esc(b.get('caption') or f"Ratings from Booking.com guest reviews ({month_label(ctx['spec'])}); " 
                  + CAPTION_EN)
        return block('table', f'<figure class="wp-block-table wtn-hotel-table"><table><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table>'
                     f'<figcaption class="wp-element-caption">{cap}</figcaption></figure>')
    if t == 'take':  # the author's verdict on a hotel, shown as a highlighted box
        text = link_hotels(b['text'], ctx['hotels'], done)
        lab = L10N[LANG]['take'] if LANG != 'en' else 'My take:'
        return (f'<!-- wp:paragraph {{"className":"wtn-take"}} -->\n<p class="wtn-take"><strong>{lab}</strong> {text}</p>\n'
                '<!-- /wp:paragraph -->')
    TOUR_BTN = {'en': 'Check availability', 'ja': '空き状況を確認', 'zh-tw': '查看可預訂日期'}
    if t == 'tour':  # a bookable tour: GetYourGuide / Klook card plus an optional second-provider button
        desc = ' · '.join(x for x in (b.get('duration', ''), b.get('rating', '')) if x)
        out = (f'[wtn_product name="{sc_attr(b["name"])}" desc="{sc_attr(desc)}" badge="{sc_attr(b.get("badge", ""))}"'
               f' partner="{sc_attr(partner_of(b["url"]))}" url="{esc(b["url"])}" button="{sc_attr(b.get("button", TOUR_BTN[LANG]))}"]')
        tid = re.search(r'getyourguide\.com/.*-t(\d+)/?', b['url'])
        if tid:  # GetYourGuide's official partner widget: the tour's own photos, rating and live price
            loc = {'en': 'en-US', 'ja': 'ja-JP', 'zh-tw': 'zh-TW'}[LANG]
            first = not ctx.setdefault('gyg_script', False); ctx['gyg_script'] = True
            out += (f'\n<div class="wtn-gyg-widget" data-gyg-widget="activities" data-gyg-number-of-items="1" data-gyg-tour-ids="{tid.group(1)}"'
                    f' data-gyg-locale-code="{loc}" data-gyg-partner-id="9GA45EE" data-gyg-cmp="{ctx["spec"]["slug"]}"></div>')
            if first:
                out += '\n<script async defer src="https://widget.getyourguide.com/dist/pa.umd.production.min.js" data-gyg-partner-id="9GA45EE"></script>'
        if b.get('reasons'):
            out += '\n<ul class="wtn-tour-reasons">' + ''.join(f'<li>{x}</li>' for x in b['reasons']) + '</ul>'
        if b.get('alt_url'):
            out += (f'\n[wtn_button url="{esc(b["alt_url"])}" partner="{sc_attr(partner_of(b["alt_url"]))}"'
                    f' button="{sc_attr(b.get("alt_button", "Compare on " + partner_of(b["alt_url"])))}" style="line"]')
        return block('shortcode', out)
    if t == 'toolkit':
        return block('shortcode', '[wtn_toolkit]')
    if t == 'html':
        return block('html', b['html'])
    raise SystemExit(f'unknown block type {t}')


def map_groups(spec):
    """For maps with "hotels": "section" use the hotel blocks of the same H2 section; "all" uses every hotel."""
    groups, section, allh = {}, [], [b for b in spec['blocks'] if b.get('t') == 'hotel' and b.get('hcid')]
    for b in spec['blocks']:
        if b.get('t') == 'h2':
            section = []
        elif b.get('t') == 'hotel' and b.get('hcid'):
            section.append(b)
        elif b.get('t') == 'map' and b.get('hotels'):
            pool = allh if b['hotels'] == 'all' else section
            if pool:
                groups[id(b)] = list(pool)
    return groups


def cmd_refresh(spec, facts_path):
    """Apply facts collected by booking_facts.js: update ratings, flag closures, renames,
    moved pins and lost facilities. Prints what needs a human or writer look."""
    import datetime
    facts = {}
    for line in Path(facts_path).read_text(encoding='utf-8').splitlines():
        x = line.strip().split('|')
        if len(x) < 9:
            continue
        facts[x[0]] = {'status': int(x[1] or 0), 'same': x[2] == '1', 'rating': x[3] or None,
                       'lat': float(x[4]) if x[4] else None, 'lng': float(x[5]) if x[5] else None,
                       'closed': x[6] == '1', 'name': x[7], 'facilities': x[8].replace('_', ' ').split('+')}
    path = Path(spec['_path'])
    raw = json.loads(path.read_text(encoding='utf-8'))
    flags, changed = [], 0
    for b in raw['blocks']:
        if b.get('t') != 'hotel' or b.get('booking') not in facts:
            continue
        f, n = facts[b['booking']], b['name']
        if f['status'] != 200 or not f['same']:
            flags.append(f"{n}: Booking page did not load or redirected ({f['status']}) - check if closed")
            continue
        if f.get('closed'):
            flags.append(f"{n}: Booking says it no longer takes reservations - remove or replace")
        if f.get('rating') and f['rating'] != str(b.get('rating')):
            old = float(b.get('rating') or 0)
            b['rating'] = f['rating']; changed += 1
            if abs(float(f['rating']) - old) >= 0.3:
                flags.append(f"{n}: rating moved {old} -> {f['rating']} - check the text still fits")
        if f.get('lat') and b.get('lat') and nearest_m(b, f) > 150:
            flags.append(f"{n}: map pin moved {nearest_m(b, f):.0f} m - check area text")
        words = lambda t: set(slugify(t).split('-')) - {'the', 'hotel', 'seoul', 'by', 'myeongdong', 'myeong', 'dong', 'hotels'}
        if f.get('name') and not words(f['name']) & words(n):
            flags.append(f"{n}: Booking now lists it as '{f['name']}' - renamed?")
        fac = ' '.join(f.get('facilities', [])).lower()
        for word in ('pool', 'spa', 'fitness', 'parking'):
            claims = word in ' '.join([b.get('highlight', '')] + b.get('reasons', [])).lower()
            if claims and fac and word not in fac:
                flags.append(f"{n}: text mentions '{word}' but it is not in Booking's top facilities - verify")
    raw['checked'] = datetime.date.today().isoformat()
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'refresh {path.stem}: {changed} values updated, checked={raw["checked"]}')
    for x in flags:
        print('  FLAG', x)
    if not flags:
        print('  no issues')


def nearest_m(a, b):
    from math import radians, sin, cos, asin, sqrt
    la1, lo1, la2, lo2 = map(radians, (a['lat'], a['lng'], b['lat'], b['lng']))
    return 6371000 * 2 * asin(sqrt(sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2))


def cmd_render(spec):
    d = build_dir(spec)
    photos_ = load_photos(spec)
    image_slots(spec)  # assigns keys
    ctx = {'hotels': hotels_in(spec), 'linked': set(), 'photos': photos_, 'spec': spec, 'map_groups': map_groups(spec)}
    # Hotel cards link their own name; inline text should link hotels that appear before their card too.
    blocks = list(spec['blocks'])
    is_method = lambda x: x.get('t') == 'tip' and re.search(r'How we chose|選び方|我們怎麼', x.get('title', ''))
    m = next((x for x in blocks if is_method(x)), None)
    tbl = next((i for i, x in enumerate(blocks) if x.get('t') == 'hotel-table'), None)
    if m is not None and tbl is not None:  # the method note sits under the comparison table, not above the picks
        blocks.remove(m); tbl = next(i for i, x in enumerate(blocks) if x.get('t') == 'hotel-table'); blocks.insert(tbl + 1, m)
    parts = [render_block(b, ctx) for b in blocks]
    body = '\n\n'.join(p for p in parts if p)
    (d / 'post.html').write_text(body, encoding='utf-8')
    return body


def image_block(media_id, src, p, w=None, h=None):
    cap = esc(p['credit'])
    if p.get('link'):
        cap = f'<a href="{esc(p["link"])}" rel="nofollow noopener" target="_blank">{cap}</a>'
    size = f' width="{w}" height="{h}"' if w and h else ''
    return block('image', f'<figure class="wp-block-image size-full"><img src="{esc(src)}" alt="{esc(p["alt"])}" '
                 f'class="wp-image-{media_id}" loading="lazy"{size}/><figcaption class="wp-element-caption">{cap}</figcaption></figure>',
                 {'id': media_id, 'sizeSlug': 'full', 'linkDestination': 'none'})


# ---------------------------------------------------------------- QA
def text_of(spec):
    out = [spec.get('title', ''), spec.get('excerpt', '')] + spec.get('summary', [])
    for b in spec['blocks']:
        for k in ('text', 'title', 'label', 'area'):
            if isinstance(b.get(k), str):
                out.append(b[k])
        for x in b.get('items', []) if isinstance(b.get('items'), list) else []:
            out += [v for v in (x.values() if isinstance(x, dict) else [x]) if isinstance(v, str)]
        out += b.get('reasons', [])
    return re.sub(r'<[^>]+>', ' ', ' '.join(out))


def cmd_qa(spec, body=None):
    d = build_dir(spec)
    body = body if body is not None else (d / 'post.html').read_text(encoding='utf-8')
    photos_ = load_photos(spec)
    r = RULES[spec['type']]
    n_hotels = sum(b.get('t') == 'hotel' for b in spec.get('blocks', []))
    if spec['type'] == 'hotel-list' and n_hotels <= 8:  # short-list format (owner decision Dec 2026): fewer, deeper picks
        r = {**r, 'words': 2200, 'images': 10, 'aff': 25}
    txt = text_of(spec)
    words = len(re.findall(r"[A-Za-z0-9'’-]+", txt))
    if LANG != 'en':  # characters per English word: Japanese ~2.5 (kana), Chinese ~1.6 (denser)
        ratio = 1.6 if LANG.startswith('zh') else 2.5
        words = int(len(re.findall(r'[\u3040-\u30ff\u3400-\u9fff]', txt)) / ratio) + words // 3
    n_img = body.count('{{IMG:') + body.count('"__MEDIA_') + (1 if 'featured' in photos_ else 0)
    hotel_cards = body.count('wp:wtn/hotel-card')
    aff = (len(re.findall(r'booking\.com/(searchresults|hotel/)', body)) + body.count('agoda.com/')
           + len(re.findall(r'getyourguide\.com/|trip\.com/|expedia\.com/|klook\.com/', body))
           + hotel_cards)  # card name link; buttons counted by URL above
    maps = body.count('stay22.com/embed')
    problems, warns = [], []

    def need(ok, msg):
        if not ok:
            problems.append(msg)
    cc = 'kr' if SITE_NAME == 'worldtripnote' else 'jp'
    wrong = [c for c in re.findall(r'booking\.com/hotel/([a-z]{2})/', body) if c != cc]
    need(not wrong, f'{len(wrong)} Booking links to the wrong country {sorted(set(wrong))} (should be /hotel/{cc}/): they give a 404')
    need(words >= r['words'], f'words {words} < {r["words"]}')
    need(n_img >= r['images'], f'images {n_img} < {r["images"]}')
    need(aff >= r['aff'], f'affiliate links ~{aff} < {r["aff"]}')
    need(maps >= r['maps'], f'live maps {maps} < {r["maps"]}')
    if r['picks']:
        need('[wtn_picks' in body, 'missing Top picks block')
    if r['faq']:
        need(any(b['t'] == 'faq' for b in spec['blocks']), 'missing FAQ')
    need(len(spec.get('summary', [])) >= 3, 'summary needs 3 lines')
    need(bool(spec.get('excerpt')) and len(spec['excerpt']) <= 160, 'excerpt missing or over 160 chars')
    need(len(spec['title']) <= 70, f'title {len(spec["title"])} chars > 70')
    if spec['type'] in ('hotel-list', 'where-to-stay'):
        need(any(b['t'] == 'hotel-table' for b in spec['blocks']), 'missing at-a-glance hotel table ({"t": "hotel-table"})')
    for b in spec['blocks']:
        if b.get('t') == 'hotel' and b.get('lat'):
            # a reason that names minutes to a station must agree with the computed walk time
            near = nearest_stations(b['lat'], b['lng'])
            if not near:
                continue
            st = near[0]
            numw = {'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'ten': 10}
            for r in b.get('reasons', []):
                mt = re.search(r'\b(\d+|two|three|four|five|six|seven|eight|ten)[ -]min(?:ute)?s?\b[^.]*\bStation', r, re.I)
                if mt:
                    n = int(mt.group(1)) if mt.group(1).isdigit() else numw[mt.group(1).lower()]
                    if abs(n - st['min']) > 1:
                        warns.append(f"{b['name']}: reason says {n} min to a station, computed {st['min']} min to {st['name']}")
        if b.get('t') == 'hotel':
            miss = [k for k in ('lat', 'lng', 'price', 'highlight', 'hcid', 'photo') if not b.get(k)]
            if miss:
                problems.append(f'hotel "{b["name"]}" missing {", ".join(miss)}')
            if LANG == 'en' and len(re.findall(r"[A-Za-z']+", ' '.join(b.get('reasons', [])))) < 18:
                warns.append(f'hotel "{b["name"]}": reasons are thin; add concrete facts')
        if b.get('t') == 'hotel' and not b.get('booking'):
            problems.append(f'hotel "{b["name"]}" has no "booking" slug (name searches show other hotels first)')
    for a in re.findall(r'<a\b[^>]*booking\.com[^>]*>', body):
        if 'sponsored' not in a:
            problems.append('affiliate link without rel="sponsored"'); break
    for m in list(FAKE_EXPERIENCE.finditer(txt)) + list(FAKE_EXPERIENCE_JA.finditer(txt)):
        problems.append(f'first-hand claim not allowed: "{m.group(0)}"')
    for k, p in photos_.items():
        need(bool(p.get('credit')), f'photo {k} has no credit')
        need(bool(p.get('alt')), f'photo {k} has no alt text')
    missing = [b['key'] for b in spec['blocks'] if b.get('t') == 'img' and b.get('key') not in photos_]
    if missing:
        warns.append(f'image slots without a photo: {", ".join(missing)}')
    if re.search(r'\$\s?\d|₩\s?\d|\d+\s?(won|KRW|USD)\b', txt):
        warns.append('fixed prices found: double-check them or point to the live map instead')
    if re.search(r'\b(20\d\d)\b', spec['title']) and str(spec.get('year', '')) not in spec['title']:
        warns.append('title year: make sure it is current')
    h2 = sum(1 for b in spec['blocks'] if b['t'] == 'h2') + (1 if any(b['t'] == 'faq' for b in spec['blocks']) else 0)
    need(h2 >= 4, f'only {h2} H2 sections')
    need('Method note.' not in body, 'placeholder "Method note." is visible: use the standard box title (How we chose / 選び方 / 我們怎麼選)')

    print(f'QA {spec["slug"]} ({spec["type"]}): words {words}, images {n_img}, aff ~{aff}, maps {maps}, H2 {h2}')
    for w in warns:
        print('  WARN', w)
    for p in problems:
        print('  FAIL', p)
    print('  PASS' if not problems else f'  {len(problems)} problem(s)')
    return not problems


# ---------------------------------------------------------------- publish
class WPClient:
    def __init__(self):
        env = load_env()
        user, pw = env.get('WP_USER'), env.get('WP_APP_PASSWORD')
        if not user or not pw:
            raise SystemExit(f'Add {ENV_KEYS[0]} and {ENV_KEYS[1]} to {ENV_FILE} '
                             '(WordPress > Users > Profile > Application Passwords).')
        self.auth = 'Basic ' + base64.b64encode(f'{user}:{pw.replace(" ", "")}'.encode()).decode()

    def req(self, method, path, data=None, raw=None, headers=None, timeout=120):
        h = {'Authorization': self.auth, 'User-Agent': 'WorldTripNotePipeline/1.0', **(headers or {})}
        body = raw
        if data is not None:
            body = json.dumps(data).encode()
            h['Content-Type'] = 'application/json'
        rq = urllib.request.Request(WP + '/wp-json' + path, data=body, method=method, headers=h)
        try:
            with urllib.request.urlopen(rq, timeout=timeout) as r:
                return json.loads(r.read() or b'null')
        except urllib.error.HTTPError as e:
            raise SystemExit(f'WordPress {method} {path} -> {e.code}: {e.read()[:300].decode("utf-8", "replace")}')

    def term_id(self, tax, slug, name=None):
        found = self.req('GET', f'/wp/v2/{tax}?slug={urllib.parse.quote(slug)}')
        if found:
            return found[0]['id']
        return self.req('POST', f'/wp/v2/{tax}', {'name': name or slug.title(), 'slug': slug})['id']

    def upload(self, path, alt, caption):
        mime = mimetypes.guess_type(path.name)[0] or 'image/webp'
        for attempt in range(4):
            try:
                m = self.req('POST', '/wp/v2/media', raw=path.read_bytes(), timeout=30,
                             headers={'Content-Type': mime, 'Content-Disposition': f'attachment; filename="{path.name}"'})
                break
            except (OSError, ValueError) as e:  # the server sometimes saves the file but never answers: look before resending
                time.sleep(3)
                found = [x for x in self.req('GET', f'/wp/v2/media?search={urllib.parse.quote(path.stem)}&per_page=20&orderby=date', timeout=30)
                         if x['source_url'].rsplit('/', 1)[-1] == path.name and x.get('media_details', {}).get('width')]
                if found:
                    m = found[0]
                    break
                print(f'  retry {path.name}: {e}')
        else:
            raise SystemExit(f'upload failed 4 times: {path.name}')
        for attempt in range(3):
            try:
                self.req('POST', f'/wp/v2/media/{m["id"]}', {'alt_text': alt, 'caption': caption, 'title': alt}, timeout=30)
                break
            except OSError:
                if attempt == 2:
                    raise
        return m


def cmd_publish(spec):
    d = build_dir(spec)
    body = (d / 'post.html').read_text(encoding='utf-8')
    photos_ = load_photos(spec)
    state_p = d / 'published.json'
    state = json.loads(state_p.read_text(encoding='utf-8')) if state_p.exists() else {'media': {}}
    src = source_dir(spec)
    if src:  # a translation reuses the English post's uploaded photos
        src_state = json.loads((src / 'published.json').read_text(encoding='utf-8'))
        state['media'] = {**src_state['media'], **state['media']}
        state['translation_of_id'] = src_state['post_id']
    wp = WPClient()
    for key, p in photos_.items():
        if key in state['media']:
            continue
        m = wp.upload((src or d) / 'img' / p['file'], p['alt'], p['credit'])
        state['media'][key] = {'id': m['id'], 'src': m['source_url'],
                               'w': m.get('media_details', {}).get('width'), 'h': m.get('media_details', {}).get('height')}
        state_p.write_text(json.dumps(state, indent=1), encoding='utf-8')
        print('  uploaded', key, m['id'])

    def sub(mt):
        k = mt.group(1)
        s = state['media'].get(k)
        return image_block(s['id'], s['src'], photos_[k], s.get('w'), s.get('h')) if s else ''
    content = re.sub(r'\{\{IMG:([\w-]+)\}\}', sub, body)
    content = re.sub(r'"__MEDIA_([\w-]+)__"', lambda mt: str(state['media'][mt.group(1)]['id']) if mt.group(1) in state['media'] else '0', content)
    content = re.sub(r'__MID_([\w-]+)__', lambda mt: str(state['media'][mt.group(1)]['id']) if mt.group(1) in state['media'] else '0', content)

    meta = {'_wtn_summary': '\n'.join(spec.get('summary', [])), '_wtn_checked': spec.get('checked', '')}
    if LANG != 'en':
        meta.update({'_wtn_lang': LANG, '_wtn_tr': str(state.get('translation_of_id', ''))})
    cta = spec.get('cta') or {}
    if cta:
        meta.update({'_wtn_cta_label': cta.get('label', ''), '_wtn_cta_partner': cta.get('partner', 'Booking.com'),
                     '_wtn_cta_url': cta.get('url') or booking_url(cta.get('search', '')),
                     '_wtn_cta_button': cta.get('button', 'Check prices'), '_wtn_cta_note': cta.get('note', '')})
    data = {'title': spec['title'], 'slug': spec['slug'], 'excerpt': spec.get('excerpt', ''), 'content': content,
            'status': 'draft', 'categories': [wp.term_id('categories', spec['category'])], 'meta': meta}
    if spec.get('destination'):
        data['destination'] = [wp.term_id('destination', spec['destination'])]
    if 'featured' in state['media']:
        data['featured_media'] = state['media']['featured']['id']
    if state.get('post_id'):
        cur = wp.req('GET', f'/wp/v2/posts/{state["post_id"]}?context=edit&_fields=status')
        if cur and cur.get('status') == 'publish':
            data.pop('status')  # never unpublish a live post; update it in place
        post = wp.req('POST', f'/wp/v2/posts/{state["post_id"]}', data)
    else:
        post = wp.req('POST', '/wp/v2/posts', data)
        state['post_id'] = post['id']
    state_p.write_text(json.dumps(state, indent=1), encoding='utf-8')
    print(f'  draft saved: post {post["id"]} ({post["status"]})  preview: {WP}/?p={post["id"]}&preview=true')


# ---------------------------------------------------------------- main
def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ('photos', 'render', 'qa', 'publish', 'all', 'refresh', 'slugs'):
        print(__doc__)
        return 2
    cmd, spec = sys.argv[1], load_spec(sys.argv[2])
    if cmd == 'slugs':  # paste into booking_facts.js
        print('const SLUGS = ' + json.dumps([b['booking'] for b in spec['blocks'] if b.get('t') == 'hotel' and b.get('booking')]) + ';')
        return 0
    if cmd == 'refresh':
        cmd_refresh(spec, sys.argv[3])
        return 0
    if cmd in ('photos', 'all'):
        print('photos'); cmd_photos(spec)
    if cmd in ('render', 'all'):
        cmd_render(spec); print('rendered', build_dir(spec) / 'post.html')
    if cmd in ('qa', 'all'):
        ok = cmd_qa(spec)
        if not ok:
            return 1
    if cmd in ('publish', 'all'):
        cmd_publish(spec)
    return 0


if __name__ == '__main__':
    sys.exit(main())
