"""§ 19.23. Ejecutar una sola vez sobre la muestra aislada en 18145."""
import os
import secrets
from pathlib import Path
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

URL = os.environ["BASE_URL"]
assert URL == "http://127.0.0.1:18145"
API = URL + "/api/v1/"
OUT = Path(os.environ["CAPTURES"])
OUT.mkdir(parents=True, exist_ok=True)


def click(page, name):
    page.get_by_role("button", name=name, exact=True).first.click()


def nav(page, name):
    page.locator("aside").get_by_title(name).click()


def login(page, code, user, key):
    for field, value in dict(code=code, login=user, password=key).items():
        page.locator(f"[name={field}]").fill(value)
    click(page, "Ingresar")


def get(page, path):
    response = page.request.get(API + path)
    assert response.ok, (path, response.status)
    return response.json()


def write(page, path, **data):
    response = page.request.post(API+"academic/"+path, headers={"X-Planapp":"1"},
                                 data=dict(operation=str(uuid4()), **data))
    assert response.ok, (path, response.status)
    return response.json()


def scenario(browser, code):
    decisions = []
    def new():
        p = browser.new_page(viewport={"width":1366,"height":900})
        p.set_default_timeout(9000)
        p.on("dialog", lambda d: d.dismiss() if decisions and not decisions.pop(0) else d.accept())
        p.goto(URL)
        p.evaluate("navigator.serviceWorker.ready.then(()=>true)")
        return p

    admin = new()
    login(admin, code, "admin", os.environ["DEMO_TEST_PASSWORD" if code=="CEDROS" else "WITNESS_PASSWORD"])
    admin.locator("aside").wait_for()
    original = get(admin,"dashboard")["books"]
    room = write(admin,"rooms",level=1,letter="A")["id"]
    write(admin,"rooms",level=1,letter="B")
    teacher = write(admin,"teachers",given_names="Martha",surnames="Rodríguez",kind="CC",document="00451")
    for name, doc in [("Alba","0101"),("Bravo","0102")]:
        write(admin,"students",given_names="Ana",surnames=name,document=doc,kind="TI",room=room)
    nav(admin,"Asignaturas")
    click(admin,"Crear asignatura")
    admin.locator("[name=name]").fill("Sociales")
    admin.locator("[name=abbreviation]").fill("SOC")
    admin.get_by_label("Primero",exact=True).check()
    for w in (390,768,1366):
        admin.set_viewport_size({"width":w,"height":900})
        assert admin.locator(".grade-help").evaluate(
            "el=>parseFloat(getComputedStyle(el).marginTop)===14 && el.getBoundingClientRect().top-el.previousElementSibling.getBoundingClientRect().bottom>=12")
        assert admin.evaluate("document.documentElement.scrollWidth<=innerWidth")
        admin.screenshot(path=OUT/f"{code}-alta-{w}.png",full_page=True)
    click(admin,"Crear asignatura")
    title = admin.get_by_text("Gestionar · Sociales",exact=True)
    expect(title).to_be_visible()
    row = admin.locator(".subjects tbody tr").filter(has_text="Sociales")
    def manage():
        row.get_by_role("button",name="Gestionar Sociales").click()
        expect(title).to_be_visible()
    click(admin,"Cancelar")
    expect(row).to_contain_text("0 de 2")
    manage()
    nav(admin,"Asignaturas")
    expect(row).to_be_visible()
    manage()
    choice = admin.get_by_label("Profesor responsable de 1A")
    choice.select_option(teacher["id"])
    decisions.append(False)
    nav(admin,"Asignaturas")
    assert not decisions
    expect(choice).to_have_value(teacher["id"])
    nav(admin,"Asignaturas")
    manage()
    expect(choice).to_have_value("")
    choice.select_option(teacher["id"])
    admin.route("**/academic/assignments",lambda route:route.fulfill(
        status=409,json={"detail":"Prueba de rechazo"}),times=1)
    click(admin,"Guardar asignaciones")
    expect(admin.get_by_role("alert")).to_contain_text("Prueba de rechazo")
    expect(choice).to_have_value(teacher["id"])
    click(admin,"Guardar asignaciones")
    expect(row).to_contain_text("1 de 2")
    expect(admin.get_by_text("Asignaciones guardadas correctamente.",exact=True)).to_be_visible()
    manage()
    admin.get_by_label("Profesor responsable de 1B").select_option(teacher["id"])
    click(admin,"Guardar asignaciones")
    expect(row).to_contain_text("2 de 2")
    print(code,"8 OK márgenes, menú, cancelación, error y reintento, cobertura",flush=True)

    p = new()
    login(p,code,teacher["login"],teacher["temporary"])
    password = secrets.token_hex(16)+"Ab7"
    p.locator("[name=repeat]").wait_for()
    for k in ("password","repeat"):
        p.locator(f"[name={k}]").fill(password)
    click(p,"Activar cuenta")
    dialog = p.get_by_role("dialog")
    def sheet(label="1A"):
        nav(p,"Mis planillas")
        p.get_by_text("Sociales · "+label,exact=True).click()
        p.locator(".gridwrap").wait_for()

    def current():
        return next(b for b in get(admin,"dashboard")["books"] if b["room"]==room and b["subject"]=="Sociales")

    def add(name, amount):
        click(p,"Nueva actividad")
        dialog.get_by_label("Nombre",exact=True).fill(name)
        dialog.get_by_label("Porcentaje",exact=True).fill(amount)
        dialog.get_by_label("Logro evaluado").fill("Interpreta mapas.")
        click(p,"Añadir borrador")
        dialog.get_by_label("Porcentaje "+name).wait_for()

    def publish():
        click(p,"Guardar actividades")
        expect(dialog).to_have_count(0)

    def mark(label, value):
        cell = p.get_by_label(label,exact=True)
        cell.fill(str(value))
        cell.press("Enter")
        expect(cell).to_have_value(f"{float(value):.2f}")

    def sync():
        click(p,"Sincronizar ahora")
        expect(p.get_by_text("Sincronizado",exact=True)).to_be_visible()

    sheet()
    expect(dialog).to_be_visible()
    click(p,"Cancelar")
    expect(dialog).to_have_count(0)
    expect(p.locator(".weight-progress")).to_have_text("Sin configurar")
    click(p,"Volver")
    sheet()
    expect(dialog).to_be_visible()
    print(code,"1 OK apertura, cancelación y reingreso",flush=True)
    add("Taller","10")
    assert not current()["activities"]
    publish()
    expect(p.locator(".weight-progress")).to_contain_text("10 % asignado · 90 % pendiente")
    mark("Alba Taller",4)
    sync()
    assert current()["students"][0]["total"] is None
    p.reload()
    sheet()
    expect(p.get_by_label("Alba Taller")).to_have_value("4.00")
    expect(dialog).to_have_count(0)
    print(code,"2 OK 10 %, sin definitiva y persistencia",flush=True)

    click(p,"Gestionar actividades")
    dialog.get_by_label("Porcentaje Taller").fill("20")
    add("Exposición","15")
    publish()
    mark("Alba Exposición",3)
    mark("Bravo Taller",5)
    sync()
    p.context.set_offline(True)
    expect(p.get_by_role("button",name="Gestionar actividades")).to_be_disabled()
    mark("Bravo Exposición",4)
    expect(p.locator(".notice")).to_contain_text("Guardado localmente")
    p.reload()
    sheet()
    expect(p.get_by_label("Bravo Exposición")).to_have_value("4.00")
    expect(p.get_by_role("button",name="Gestionar actividades")).to_be_disabled()
    click(p,"Volver")
    sheet("1B")
    expect(dialog).to_have_count(0)
    click(p,"Volver")
    sheet()
    with p.expect_response(lambda r:r.url.endswith("/sync")) as sent:
        p.context.set_offline(False)
    assert len(sent.value.json())==1 and sent.value.json()[0].get("score")
    expect(p.get_by_text("Sincronizado",exact=True)).to_be_visible()
    b = current()
    assert len(b["scores"]) == 4 and all(s["total"] is None and not s["complete"] for s in b["students"])
    assert len({(x["activity"],x["enrollment"]) for x in b["scores"]})==4
    print(code,"7 OK edición parcial offline, recarga y sincronización única",flush=True)

    path = f"reports/{room}/{b['year']}/{b['number']}"
    expect(p.locator(".weight-progress")).to_contain_text("35 % asignado · 65 % pendiente")
    expect(p.locator(".summary")).to_contain_text("Avance 100 %")
    expect(p.locator(".summary")).to_contain_text("Configuración parcial")
    expect(p.locator("tbody .final")).to_have_text(["—","—"])
    expect(p.locator("#final-help")).to_be_visible()
    p.screenshot(path=OUT/f"{code}-35.png",full_page=True)
    click(p,"Volver")
    expect(p.locator(".listbutton").filter(has_text="Sociales · 1A")).to_contain_text("Configuración parcial · Avance de notas 100 %")
    nav(p,"Inicio")
    expect(p.locator("button.subject")).to_contain_text("Configuración parcial")
    nav(p,"Cerrar sesión")
    login(p,code,teacher["login"],password)
    sheet()
    expect(p.get_by_label("Bravo Exposición")).to_have_value("4.00")
    nav(admin,"Calificaciones")
    admin.get_by_text("Salón 1A",exact=True).click()
    expect(admin.get_by_role("button",name="Generar boletines del salón")).to_be_disabled()
    expect(admin.get_by_text("Sociales tiene porcentajes pendientes de configurar.",exact=True).first).to_be_visible()
    assert not get(admin,path)["batch_allowed"]
    print(code,"3 OK 35 % con 100 % de notas, panel y bloqueo",flush=True)
    click(p,"Gestionar actividades")
    add("Examen","65")
    publish()
    expect(p.locator("tbody .final")).to_have_text(["1.25","1.60"])
    assert not get(admin,path)["batch_allowed"]
    mark("Alba Examen",5)
    mark("Bravo Examen",4)
    sync()
    assert get(admin,path)["batch_allowed"]
    expect(p.locator("tbody .final")).to_have_text(["4.50","4.20"])
    print(code,"4 OK recálculo y requisitos de emisión",flush=True)

    def scores():
        return sorted(current()["scores"],key=lambda x:x["id"])
    original_scores = scores()
    click(p,"Gestionar actividades")
    exam = dialog.get_by_label("Porcentaje Examen")
    exam.fill("45")
    click(p,"Guardar actividades")
    expect(dialog).to_contain_text("Las actividades suman el 80 %")
    expect(dialog).to_contain_text("Diferencia no disponible")
    click(p,"Cancelar")
    click(p,"Cancelar")
    expect(p.locator("tbody .final")).to_have_text(["4.50","4.20"])
    assert scores()==original_scores and get(admin,path)["batch_allowed"]
    click(p,"Gestionar actividades")
    exam.fill("45")
    click(p,"Guardar actividades")
    click(p,"Guardar cambios")
    expect(p.locator("tbody .final")).to_have_text(["—","—"])
    assert scores()==original_scores and not get(admin,path)["batch_allowed"]
    click(p,"Gestionar actividades")
    exam.fill("65")
    publish()
    expect(p.locator("tbody .final")).to_have_text(["4.50","4.20"])
    assert scores()==original_scores and get(admin,path)["batch_allowed"]
    print(code,"5 OK 100 → 80 → 100, seis registros idénticos",flush=True)
    click(p,"Gestionar actividades")
    for value, valid in [("0",False),("0,01",True),("64.99",True),("65",True),
                         ("65.01",False),("80",False),("-1",False),("0.001",False)]:
        exam.fill(value)
        assert dialog.get_by_role("button",name="Guardar actividades").is_enabled()==valid,value
    exam.fill("80")
    click(p,"Recalcular Examen")
    expect(exam).to_have_value("65.00")
    click(p,"Cancelar")
    print(code,"6 OK límites y Recalcular",flush=True)
    saved = {x["id"]:x for x in get(admin,"dashboard")["books"]}
    for old in original:
        new = saved[old["id"]]
        for item in (old,new):
            item["scores"].sort(key=lambda x:x["id"])
        assert old == new
    print(code,"9 OK planillas preexistentes idénticas",flush=True)
    admin.close()
    p.close()


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ["CHROMIUM"])
    for code in ("TESTIGO","CEDROS"):
        scenario(browser,code)
    browser.close()
