"""Private local rendering of captured FinMayak pages plus competition additions."""
import html
import json
from pathlib import Path
from starlette.responses import HTMLResponse

ROOT=Path(__file__).parent/'static'
PAGES=ROOT/'replica'
DATA=json.loads((PAGES/'data.json').read_text(encoding='utf-8'))
ROUTES={'/':'home','/funds':'funds','/groups':'groups','/leaders':'leaders','/learn':'learn','/methodology':'methodology','/onboarding/story':'onboarding-story'}

async def replica_page(request):
    path=request.url.path
    name=ROUTES.get(path)
    if name:
        body=(PAGES/f'{name}.html').read_text(encoding='utf-8')
    else:
        header=(PAGES/'header.html').read_text(encoding='utf-8')
        footer=(PAGES/'footer.html').read_text(encoding='utf-8')
        body=f'<body class="font-sans antialiased"><div class="flex min-h-screen w-full flex-col">{header}<main id="replica-main" class="mx-auto w-full max-w-7xl flex-1 px-4 py-8"></main>{footer}</div></body>'
    boot=json.dumps(DATA,ensure_ascii=False).replace('</','<\\/')
    extra=f'''<script id="replica-data" type="application/json">{boot}</script>
    <aside class="local-label" title="Частная конкурсная копия. Подбор по цели использует 12 проверенных фондов.">Локальная конкурсная версия</aside>
    <div id="selection-tray" hidden></div>
    <button id="open-assistant" class="assistant-launch">Подобрать по моей цели <span aria-hidden="true">↗</span></button>
    <dialog id="assistant-dialog" aria-label="Подбор фонда по цели"><div class="assistant-dialog-header"><strong>Подбор по моей цели</strong><button id="close-assistant" aria-label="Закрыть помощника">✕</button></div><iframe title="Помощник выбора фонда" src="about:blank"></iframe></dialog>
    <dialog id="filter-dialog"><form method="dialog"><header><strong id="filter-title"></strong><button aria-label="Закрыть">✕</button></header><div id="filter-options"></div></form></dialog>
    <script src="/static/replica.js"></script>'''
    body=body.replace('</body>',extra+'</body>')
    head='''<!doctype html><html lang="ru" style="color-scheme:light"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ФинМаяк — локальная конкурсная версия</title><link rel="icon" href="/static/replica/logo.svg" type="image/svg+xml"><link rel="stylesheet" href="/static/original.css"><link rel="stylesheet" href="/static/replica.css"></head>'''
    return HTMLResponse(head+body+'</html>',headers={'Cache-Control':'no-store'})
