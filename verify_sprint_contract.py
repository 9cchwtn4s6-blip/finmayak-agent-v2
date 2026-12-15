"""Browser fixtures for the future API. Never imported by the application."""
from verify_sprint_ui import URL,open_widget,sync_playwright,expect
with sync_playwright() as pw:
    b=pw.chromium.launch(channel="chrome")
    p=b.new_page(viewport=dict(width=390,height=844),is_mobile=True,has_touch=True)
    p.add_init_script("""Object.defineProperty(window,'speechSynthesis',{value:undefined})""")
    errors=[]
    p.on("pageerror",lambda e: errors.append(str(e)))
    calls=[]
    def answer(route):
        req=route.request.post_data_json
        act=req.get("scenario_action",{})
        calls.append(act.get("op"))
        rev="r2" if len(calls)>2 else "r1"
        s=dict(goal="save",horizon_months=36,profile_version=2,active_goal="home",criterion="fee")
        data=dict(state=s,reply="Уточним срок.",data_status=dict(mode="snapshot",revision=rev,as_of="2026-12-10"))
        if act:
            assert act["goal_id"]=="home" and act["before"]==36 and act["after"]==6
            if act["op"]=="apply" and act["revision"]==rev:
                s["horizon_months"]=6
                data["reply"]="Новый срок сохранён."
            else:
                data["scenario"]={**act,"revision":rev,"before_ids":["191"],"after_ids":["152"],
                    "summary":"Обновили расчёт." if rev=="r2" else "Изменился состав.",
                    "changes":[dict(id="191",status="missing_data",reason="Нет данных за период.")]}
        if req.get("message")=="Графики":
            data["charts"]=[]
            for n,m,ok in [(0,0,True),(-1,4,True),(None,5,False),(1,8,False)]:
                data["charts"].append(dict(metric="return",period=str(len(data["charts"])+1)+" год",comparable=ok,
                    delta_pp=m-n if ok else None,higher_id="152" if n and ok else None,
                    rows=[dict(id="191",label="INFL",value_pct=n,date="10.12.2026"),
                          dict(id="152",label="SUGB",value_pct=m,date="10.12.2026" if ok else "09.12.2026")]))
        route.fulfill(json=data)
    p.route("**/api/agent",answer)
    p.route("**/api/tts",lambda r:r.fulfill(status=503))
    p.goto(URL)
    _,d=open_widget(p)
    d.locator("#mr-fund-start-question").fill("Квартира")
    d.locator("#mr-fund-start-question").press("Enter")
    d.locator("[data-edit-condition]").click()
    d.locator("[data-new='6']").click()
    expect(d.locator(".mf-preview")).to_contain_text("Нет данных")
    d.locator("[data-apply-preview]").click()
    expect(d.locator(".mf-preview")).to_contain_text("Обновили расчёт")
    expect(d.locator("[data-edit-condition]")).to_contain_text("36 мес.")
    d.locator("[data-apply-preview]").click()
    expect(d.locator("[data-edit-condition]")).to_contain_text("6 мес.")
    assert calls==[None,"preview","apply","apply"]
    d.locator("[data-voice]").click()
    expect(d.locator(".mf-voice-status")).to_contain_text("Доступен только текст")
    d.locator("[data-repeat]").click()
    expect(d.locator(".mf-voice-status")).to_contain_text("Доступен только текст")
    d.locator("[data-voice]").click()
    d.locator("#mr-fund-question").fill("Графики")
    d.locator("#mr-fund-question").press("Enter")
    plot=d.locator(".mf-plot:visible")
    expect(plot).to_contain_text("Значения равны")
    for i,word in [(1,"Разница 5"),(2,"нет данных"),(3,"Отдельные значения")]:
        d.locator(f"[data-plot='{i}']").click()
        expect(plot).to_contain_text(word)
        expect(plot.locator(".mf-track")).to_have_count(2 if i==1 else 0)
    p.goto(URL+"/compare?funds=191,152&criterion=fee&period=private")
    p.locator(".contest-share summary").click()
    expect(p.locator("[data-share-preview]")).to_contain_text("SUGB")
    p.evaluate("Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>window.copied=text}})")
    p.locator("[data-copy]").click()
    link=p.evaluate("window.copied")
    assert "private" not in link and "funds=" in link and "criterion=fee" in link
    print(calls,link,errors)
    assert not errors
    b.close()
