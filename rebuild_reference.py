"""Build the private replica from captured public FinMayak HTML. No runtime scraper."""
import json
import re
from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).parent
OUT = ROOT / 'static' / 'replica'
OUT.mkdir(exist_ok=True)

def soup(name):
    return BeautifulSoup((ROOT / 'reference' / f'{name}.html').read_text(encoding='utf-8'), 'html.parser')

home = soup('home')
header = home.select_one('#app > div > div')
footer = home.select_one('#app > div > footer')
logo = home.select_one('svg[aria-label="ФинМаяк"]')
(OUT / 'logo.svg').write_text(str(logo).replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ', 1), encoding='utf-8')

def sanitize(s):
    for el in list(s.select('script, link, meta, style')):
        el.decompose()
    for el in s.select('[href], [src]'):
        for attr in ('href', 'src'):
            v = el.get(attr, '')
            if v.startswith('https://finmayak.com'):
                el[attr] = v.removeprefix('https://finmayak.com') or '/'
    for el in s.select('[onload], [onclick]'):
        el.attrs.pop('onload', None)
        el.attrs.pop('onclick', None)
    for el in list(s.select('section[aria-label="Уведомления alt+T"]')):
        el.decompose()
    return s

for name in ('home','funds','groups','leaders','learn','methodology','onboarding-story'):
    s = soup(name)
    sanitize(s)
    body = str(s.body) if s.body else str(s)
    (OUT / f'{name}.html').write_text(body, encoding='utf-8')

sanitize(home)
(OUT / 'header.html').write_text(str(header), encoding='utf-8')
(OUT / 'footer.html').write_text(str(footer), encoding='utf-8')

data = {}
for p in (ROOT / 'reference').glob('*.json'):
    d = json.loads(p.read_text(encoding='utf-8'))
    data[p.stem] = d.get('props', {})
(OUT / 'data.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

# Preserve the original CSS, while resolving every font locally.
css = (ROOT / 'static' / 'original.css').read_text(encoding='utf-8')
css = re.sub(r'/assets/([^)]+)', r'/static/fonts/\1', css)
(ROOT / 'static' / 'original.css').write_text(css, encoding='utf-8')
print('Built captured pages and data in', OUT)
