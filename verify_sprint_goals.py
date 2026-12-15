"""Two independent goals on the real deterministic server, with simulated viewport shrink."""
from verify_sprint_ui import URL,open_widget,sync_playwright,expect
with sync_playwright() as pw:
    b=pw.chromium.launch(channel="chrome")
    p=b.new_page(viewport=dict(width=390,height=844),is_mobile=True,has_touch=True)
    p.goto(URL)
    p.evaluate("""sessionStorage.setItem("finmayak.contest.v2",JSON.stringify({forceOffline:true}))""")
    _,d=open_widget(p)
    d.get_by_role("button",name="Объясни по-простому").click()
    field=d.locator("#mr-fund-question")
    def ask(s):
        field.fill(s)
        field.press("Enter")
        expect(d.locator(".mr-fund-turn-state")).to_have_count(0)
    def state():
        return p.evaluate("JSON.parse(sessionStorage.getItem('finmayak.contest.v2')).agentState")
    ask("Две цели: квартира 500 000 ₽ на 5 лет и подушка 100 000 ₽ на 6 месяцев")
    if state()["active_goal"]!="home":
        d.locator("[data-switch-goal=home]").click()
    expect(d.locator("[data-switch-goal=home]")).to_be_disabled()
    ask("Готов к умеренным колебаниям")
    orig=state()
    assert orig["amount_rub"]==500000 and orig["horizon_months"]==60
    d.locator("[data-edit-condition]").click()
    d.locator("[data-new='12']").click()
    d.locator("[data-apply-preview]").click()
    expect(d.locator("[data-edit-condition]")).to_contain_text("12 мес.")
    assert state()["goals"]["reserve"]==orig["goals"]["reserve"]
    d.locator("[data-switch-goal=reserve]").click()
    expect(d.locator("[data-switch-goal=reserve]")).to_be_disabled()
    assert state()["amount_rub"]==100000 and state()["horizon_months"]==6
    assert state()["goals"]["home"]["horizon_months"]==12
    field.fill("Мой вопрос")
    p.evaluate("""() => {Object.defineProperty(visualViewport,'height',{value:460,configurable:true});
        visualViewport.dispatchEvent(new Event('resize'))}""")
    expect(d).to_have_attribute("data-keyboard","")
    rect=field.bounding_box()
    assert rect["y"]+rect["height"]<=460,rect
    expect(field).to_have_value("Мой вопрос")
    p.screenshot(path="reference/qa/sprint-keyboard.png")
    print("Independent profiles and viewport OK",rect)
    b.close()
