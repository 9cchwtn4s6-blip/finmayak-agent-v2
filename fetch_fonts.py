"""Download the same open-source font families from the font publisher's npm mirror."""
import concurrent.futures
import re
import urllib.request
from pathlib import Path
root=Path(__file__).parent/'static'
out=root/'fonts'
out.mkdir(exist_ok=True)
files=set(re.findall(r'url\(/static/fonts/([^)]*\.woff2)\)',(root/'original.css').read_text(encoding='utf-8')))
def fetch(name):
    if (out/name).exists(): return name
    family='ibm-plex-mono' if name.startswith('ibm') else 'manrope'
    original=re.sub(r'-[A-Za-z0-9_-]+\.woff2$', '.woff2',name) # rebuilt below to avoid swallowing weight
    match=re.match(r'(.+-\d+-normal)-',name)
    original=match.group(1)+'.woff2'
    url=f'https://cdn.jsdelivr.net/npm/@fontsource/{family}@5.3.2/files/{original}' if family=='manrope' else f'https://cdn.jsdelivr.net/npm/@fontsource/{family}/files/{original}'
    try:
        content=urllib.request.urlopen(url,timeout=20).read()
        if content[:4]!=b'wOF2': raise ValueError('Invalid font')
        (out/name).write_bytes(content)
        return 'OK '+name
    except Exception as e:return 'FAILED '+name+' '+str(e)
with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
    for result in pool.map(fetch,files):print(result)
