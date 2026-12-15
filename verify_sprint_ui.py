"""Loopback Chrome acceptance. No financial or personal data from users."""
import os,time
from pathlib import Path
from verify_mr_fund import open_widget,sync_playwright,expect
URL=os.getenv("FINMAYAK_BASE_URL","http://127.0.0.1:8806")
out=Path("reference/qa")
def run(browser,w,h,record=False):
    begin=time.monotonic()
    size=dict(width=w,height=h)
    ctx=browser.new_context(viewport=size,is_mobile=w<700,has_touch=w<700,locale="ru-RU",
        **(dict(record_video_dir=str(out/"rehearsal"),record_video_size=size) if record else {}))
    p=ctx.new_page()
    errors=[]
    p.on("pageerror",lambda e: errors.append(str(e)))
    p.on("requestfailed",lambda req: print("module",req.url,req.failure) if req.resource_type=="script" else None)
    p.goto(URL)
    p.evaluate("""sessionStorage.setItem("finmayak.contest.v2",JSON.stringify({forceOffline:true}))""")
    _,d=open_widget(p)
    def capture(name):
        p.wait_for_timeout(1450 if record else 420)
        p.screenshot(path=out/f"sprint-{w}-{name}.png")
        assert d.evaluate("d=>d.scrollWidth<=d.clientWidth+1 && d.querySelector('.mr-fund-scroll').scrollWidth<=d.querySelector('.mr-fund-scroll').clientWidth+1"),name
    d.locator("[data-example]").click()
    start=d.locator("[data-start-chat] input")
    assert "квартиру" in start.input_value()
    capture("start")
    start.fill("Коплю на квартиру. Есть 100 тысяч на 3 года, риск умеренный.")
    start.press("Enter")
    def ready():
        expect(d.locator(".mr-fund-turn-state")).to_have_count(0,timeout=30000)
        p.wait_for_timeout(250)
    ready()
    field=d.locator("#mr-fund-question")
    def send(q):
        field.fill(q)
        field.press("Enter")
        ready()
    def state():
        return p.evaluate("JSON.parse(sessionStorage.getItem('finmayak.contest.v2')).agentState")
    print(w,state()["horizon_months"],state()["liquidity"],state()["risk_tolerance"],flush=True)
    capture("first")
    if w==390 and not record:
        d.locator("[data-edit-condition]").click()
        d.locator("[data-why]").click()
        d.locator("[data-check-name]").fill("TBEU")
        d.locator("[data-check-id='182']").click()
        ready()
        # With scenario support the server explains the exclusion directly in chat.
        explanation = d.locator("[role=log] [data-role=agent]").last
        expect(explanation).to_contain_text("TBEU")
        expect(explanation).to_contain_text("24 мес.")
        expect(d.locator(".mf-editor")).to_be_hidden()
        send("А если понадобятся раньше?")
        expect(d.locator("[role=log] [data-role=agent]").last).to_contain_text("быстрый доступ")
        d.get_by_role("button", name="Доступ в любой момент", exact=True).click()
        ready()
        expect(d.locator(".mf-preview")).to_contain_text("В любой момент")
        d.locator("[data-cancel-preview]").click()
        send("А если через полгода?")
        expect(d.locator(".mf-preview")).to_contain_text("6 мес.")
        d.locator("[data-cancel-preview]").click()
        d.locator("[data-edit-condition]").click()
        d.locator("[data-new='drawdown']").click()
        ready()
        expect(d.locator(".mf-preview")).to_contain_text("Просадка")
        d.locator("[data-cancel-preview]").click()
    field.fill("Мой черновик" if not record else "")
    def change(n):
        d.locator("[data-edit-condition]").click()
        d.locator(f"[data-new='{n}']").click()
        ready()
        capture("preview")
        expect(d.locator(".mf-preview")).to_be_visible(timeout=2500)
    draft=field.input_value()
    old=state()
    change(6)
    assert old==state()
    d.locator("[data-cancel-preview]").click()
    assert state()==old and field.input_value()==draft
    change(6)
    d.locator("[data-apply-preview]").click()
    ready()
    assert state()["horizon_months"]==6 and field.input_value()==draft
    capture("applied")
    send("Сравни SUGB и INFL по расходам и доходности за год и за три года, посчитай разницу и объясни")
    g=d.locator(".mf-graph").last
    g.locator("[data-kind][data-plot='1']").click()
    g.locator("[data-periods] [data-plot='2']").click()
    expect(g.locator(".mf-plot:visible")).to_contain_text("3 года")
    field.fill("Вернёмся к цели")
    capture("chart")
    g.locator(".mf-plot:visible a").first.click()
    p.wait_for_url("**/funds/*")
    p.wait_for_load_state("networkidle")
    p.go_back()
    expect(d).to_be_visible()
    expect(field).to_have_value("Вернёмся к цели")
    expect(g.locator(".mf-plot:visible")).to_contain_text("3 года")
    if record:
        ctx.close()
        print(p.video.path(),flush=True)
        return
    if w<700:
        p.set_viewport_size(dict(width=h,height=w))
        capture("landscape")
        p.set_viewport_size(size)
    print(w,"elapsed",round(time.monotonic()-begin,2),errors,flush=True)
    assert not errors
    ctx.close()

if __name__=="__main__":
    with sync_playwright() as pw:
        browser=pw.webkit.launch() if os.getenv("WEBKIT") else pw.chromium.launch(channel="chrome",headless=True)
        for w,h in [(390,844),(320,568),(1440,900)]:
            run(browser,w,h,os.getenv("RECORD")=="1" and w==390)
            if os.getenv("RECORD") or os.getenv("WEBKIT"): break
        browser.close()
