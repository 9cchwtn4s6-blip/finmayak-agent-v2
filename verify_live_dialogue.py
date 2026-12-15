"""Opt-in real GigaChat smoke test with synthetic messages and a failed options request."""
import os
from verify_mr_fund import open_widget,sync_playwright,expect
url=os.getenv("FINMAYAK_BASE_URL","http://127.0.0.1:8814")
with sync_playwright() as pw:
    b=pw.chromium.launch(channel="chrome")
    p=b.new_page(viewport=dict(width=390,height=844),is_mobile=True,has_touch=True)
    p.route("**/api/guide/options",lambda route:route.abort(),times=1)
    errors=[]
    p.on("pageerror",lambda e: errors.append(str(e)))
    p.goto(url)
    _,d=open_widget(p)
    d.get_by_role("button",name="Объясни по-простому").click()
    field=d.locator("#mr-fund-question")
    texts=[]
    for msg in ["У меня 100 тысяч на три года","Я сомневаюсь","Я всё ещё сомневаюсь"]:
        with p.expect_response("**/api/agent",timeout=45000) as response:
            field.fill(msg)
            field.press("Enter")
        r=response.value
        x=r.json()
        assert r.request.post_data_json["offline"] is False
        assert r.request.post_data_json["conversational"] is True
        print(msg,x["mode"],x.get("dialogue_status"),x.get("brief"),flush=True)
        assert x["state"]["amount_rub"]==100000 and x["state"]["horizon_months"]==36
        assert "cloud.compose_reply" in x["tools_called"]
        texts.append(x.get("brief"))
        expect(d.locator(".mf-source").last).to_contain_text("GigaChat" if x.get("dialogue_status")=="verified" else "ИИ")
    p.wait_for_timeout(500)
    p.screenshot(path="reference/qa/dialogue-live.png")
    assert len(set(texts))==len(texts) and not errors,errors
    b.close()
