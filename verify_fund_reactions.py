"""Manual live UI test. Uses synthetic questions and the configured cloud provider."""
import os
from verify_mr_fund import open_widget,sync_playwright,expect
with sync_playwright() as pw:
 b=pw.chromium.launch(channel="chrome",headless=True)
 p=b.new_page(viewport=dict(width=390,height=844),is_mobile=True,has_touch=True)
 errors=[]
 p.on('pageerror',lambda e: errors.append(str(e)))
 p.goto(os.environ.get("FINMAYAK_BASE_URL","http://127.0.0.1:8803"))
 actor=p.locator(".mr-fund-actor")
 p.evaluate("""() => {window.clips=[];const a=document.querySelector('.mr-fund-actor'); new MutationObserver(()=>{if(a.dataset.clip && window.clips.at(-1)!==a.dataset.clip)window.clips.push(a.dataset.clip)}).observe(a,{attributes:true})}""")
 p.wait_for_function("() => window.clips.includes('tap')", timeout=25000)
 print(p.evaluate('window.clips'),flush=True)
 _,d=open_widget(p)
 expect(actor).to_have_attribute('data-clip','welcome')
 d.get_by_role('button',name='Объясни по-простому').click()
 for q in ["У меня 100 000 ₽ на три года", "Я сомневаюсь","Сравни SUGB и INFL по расходам и доходности за год и за три года, посчитай разницу и объясни"]:
  with p.expect_response('**/api/agent',timeout=30000) as response:
   d.get_by_label('Ваш вопрос').fill(q)
   d.get_by_role('button',name='Отправить').click()
  data=response.value.json()
  print(data["mode"],data["action"],data.get("brief") or data["reply"][:120],flush=True)
  assert data["state"]["amount_rub"]==100000
  p.wait_for_timeout(650)
 assert data.get("chart_only") and not data.get("model_failed")
 expect(d.locator(".mf-plot:visible")).to_have_count(1)
 d.locator("[data-kind][data-plot='1']").click()
 d.locator("[data-periods] [data-plot='2']").click()
 expect(d.locator(".mf-plot:visible")).to_contain_text("3 года")
 p.wait_for_timeout(650)
 p.screenshot(path="reference/qa/mr-fund-mobile-graph.png")
 p.emulate_media(reduced_motion="reduce")
 expect(actor).to_have_attribute("data-idle-mode","static")
 expect(actor.locator("video")).to_be_hidden()
 print("motions",p.evaluate("window.clips"),"errors",errors)
 assert not errors and {"tap","welcome","tablet-in","weigh"} <= set(p.evaluate("window.clips"))
 b.close()