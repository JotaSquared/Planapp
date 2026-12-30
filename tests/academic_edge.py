"""LAB aislado. Ejecutar al terminar global_browser.py, una vez por muestra."""
import os
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright

url = os.environ["BASE_URL"]
assert url == "http://127.0.0.1:18142"
with sync_playwright() as pw:
    admin = pw.request.new_context(base_url=url+"/api/v1/", extra_http_headers={"X-Planapp": "1"})
    credentials = dict(code="LAB", login="admin", password=os.environ["WITNESS_PASSWORD"])
    assert admin.post("auth/login",data=credentials).ok

    def write(path, **data):
        response = admin.post("academic/"+path, data=dict(operation=str(uuid4()), **data))
        assert response.ok, path

    catalog = admin.get("academic").json()
    room = catalog["rooms"][0]
    if not room["grade"]:
        write("rooms", room=room["id"], level=6)
    grade = admin.get("academic").json()["grades"][0]["id"]
    browser = pw.chromium.launch(executable_path=os.environ["CHROMIUM"])
    p = browser.new_page()
    p.set_default_timeout(7000)
    p.on("dialog",lambda d:d.accept())
    p.goto(url)
    p.evaluate("navigator.serviceWorker.ready.then(()=>true)")
    for key,value in dict(credentials,login="teacher").items():
        p.locator(f"[name={key}]").fill(value)
    p.get_by_text("Ingresar",exact=True).click()
    p.locator("aside").get_by_title("Mis planillas").click()
    p.get_by_text("Historia · 6A",exact=True).click()
    cell=p.get_by_label("Ficticia Taller 40")
    value="3.70" if cell.input_value()!="3.70" else "4.10"
    p.context.set_offline(True)
    p.get_by_text("Sin conexión",exact=True).wait_for()
    cell.fill(value)
    cell.press("Enter")
    expect(p.locator(".notice")).to_contain_text("Guardado localmente")
    write("students",given_names="Rosa",surnames="Nueva",kind="TI",document="0067",room=room["id"])
    write("subjects",name="Arte",abbreviation="ART",grades=[grade],rooms=[room["id"]],
          teacher=catalog["teachers"][0]["id"])
    with p.expect_response(lambda r:r.url.endswith("/sync")) as sent:
        p.context.set_offline(False)
    assert sent.value.json()[0].get("score")
    expect(cell).to_have_value(value)
    expect(p.get_by_label("Nueva Taller 40")).to_have_value("")
    p.get_by_role("button",name="Volver",exact=True).click()
    p.get_by_text("Arte · 6A",exact=True).wait_for()
    history=next(b for b in admin.get("dashboard").json()["books"] if b["subject"]=="Historia")
    assert len(history["scores"])==2 and len(history["students"])==2
    assert any(float(x["value"])==float(value) for x in history["scores"])
    print("OK nota pendiente, matrícula sin notas, asignatura recibida al reconectar y control central")
    browser.close()
