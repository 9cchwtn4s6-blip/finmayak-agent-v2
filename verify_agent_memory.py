"""Manual Chrome integration check. Uses the configured server provider on localhost:8800."""
import os
URL = os.getenv("MR_FUND_LOCAL_URL", "http://127.0.0.1:8800")
from verify_mr_fund import open_widget,sync_playwright,expect
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='chrome',headless=True)
 ctx=b.new_context(viewport=dict(width=390,height=844),is_mobile=True,has_touch=True)
 page=ctx.new_page()
 page.on('pageerror',lambda e: print(e))
 page.goto(URL)
 _,d=open_widget(page)
 d.get_by_role('button',name='Объясни по-простому').click()
 page.set_default_timeout(5000)
 for msg in ['Сравни SUGB и INFL по расходам и доходности за 8 лет, посчитай разницу и объясни','Что такое пай?',None,'За три года']:
  if not msg:
   d.locator('.mr-fund-memory summary').click()
   d.locator('[data-memory=save]').click()
   saved=page.evaluate("JSON.parse(localStorage.getItem('finmayak.mrFund.bookmark.v1'))")
   assert saved['state']['dialogue']['task']['difference'] and 'reply' not in str(saved)
   page=page.context.new_page()
   page.set_default_timeout(5000)
   page.goto(URL)
   _,d=open_widget(page)
   d.get_by_role('button',name='Объясни по-простому').click()
   d.locator('.mr-fund-memory summary').click()
   print(d.locator('.mr-fund-memory').inner_text(),flush=True)
   d.locator('[data-memory=load]').click()
   d.locator('.mr-fund-memory summary').click()
   d.locator('[data-memory=remove]').click()
   assert not page.evaluate("localStorage.getItem('finmayak.mrFund.bookmark.v1')")
  with page.expect_response('**/api/agent',timeout=30000) as response:
   if msg:
    d.get_by_label('Ваш вопрос').fill(msg)
    d.get_by_role('button',name='Отправить').click()
   else:
    btn=d.locator('[data-quick-reply]').first
    msg=btn.get_attribute('data-quick-reply')
    btn.click()
  data=response.value.json()
  print(data['mode'],data['action'],data.get('tools_called'),data['reply'][:145],flush=True)
  expect(d.get_by_role("log")).to_contain_text(msg)
  page.wait_for_timeout(350)
 assert 'dialogue.resume' in data['tools_called'] and 'calculator.difference' in data['tools_called']
 assert data['state']['dialogue']['period']=='3y' and not data['next_question']
 print('sources',d.get_by_role("log").locator('a').count())
 b.close()
