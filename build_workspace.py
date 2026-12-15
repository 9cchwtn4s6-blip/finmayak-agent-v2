"""Wrap the existing deterministic agent as an embedded tool in the FinMayak replica."""
from pathlib import Path
root=Path(__file__).parent/'static'
js=(root/'app.js').read_text(encoding='utf-8')
for route in ('funds','guide','compare','methodology'):
    js=js.replace('/'+route,'/workspace/'+route)
(root/'workspace.js').write_text(js,encoding='utf-8')
css=(root/'styles.css').read_text(encoding='utf-8')
colors={'#f6f7f1':'#edebe6','#edf2ea':'#f5f3ef','#123d37':'#171512','#08796c':'#c62a21','#065a50':'#a9231b','#dcefe6':'#f5e6e3','#173531':'#171512','#465f57':'#78716a','#cddbd2':'#e1ddd6'}
for old,new in colors.items():css=css.replace(old,new)
css='@import url("/static/original.css");\n'+css+'''
html,body{font-family:Manrope,sans-serif;font-size:14px;background:#edebe6;color:#171512}
.site-header,.site-footer{display:none}
.page-main{padding-top:16px;padding-bottom:24px;max-width:1280px}
h1{font-weight:600;letter-spacing:-.8px;font-size:28px}
h2{font-weight:600;letter-spacing:-.4px}
.hero{background:#fff;color:#171512;border:1px solid #e1ddd6}
button,input,select,textarea{font-family:inherit}
.panel,.card,.fund-card{box-shadow:none}
'''
(root/'workspace.css').write_text(css,encoding='utf-8')
print('Embedded workspace built')
