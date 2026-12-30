"""Solo para el proyecto aislado del bloque 3. Escribe en Ciencias 7B."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

url = os.environ["BASE_URL"]
if url not in ("http://127.0.0.1:18131","http://127.0.0.1:18132"):
    raise RuntimeError("Revisar el destino de pruebas.")
out = Path(os.environ["CAPTURES"])
out.mkdir(exist_ok=True, parents=True)


def button(page, label):
    return page.get_by_role("button", name=label, exact=True)


def login(browser, name):
    page = browser.new_page(viewport={"width":1366,"height":910})
    page.set_default_timeout(6500)
    page.on("dialog",lambda d:d.accept())
    page.on("pageerror",lambda e:print("ERROR",e))
    page.goto(url)
    for field,value in (("code","CEDROS"),("login",name),("password",os.environ["DEMO_TEST_PASSWORD"])):
        page.locator(f"[name={field}]").fill(value)
    button(page,"Ingresar").click()
    expect(page.locator("header .avatar")).to_have_text("AD" if name=="admin" else "DO")
    return page


def capture(page,name):
    page.wait_for_timeout(150)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.screenshot(path=out/(name+".png"),full_page=True)


def open_science(page):
    page.locator("aside").get_by_title("Mis planillas").click()
    page.get_by_text("Ciencias · 7B",exact=True).click()


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ["CHROMIUM"])
    admin=login(browser,"admin")
    admin.locator("aside").get_by_title("Estudiantes").click()
    expect(admin.locator(".rooms button")).to_have_count(3)
    capture(admin,"directorio")
    search=admin.get_by_label("Buscar estudiante")
    search.fill("SOFIA")
    admin.get_by_text("Salón 7A",exact=True).click()
    expect(admin.locator(".person")).to_have_count(1)
    admin.get_by_label("Buscar en el salón").fill("")
    expect(admin.locator(".person")).to_have_count(8)
    capture(admin,"directorio-7A")
    button(admin,"Por salón").click()
    expect(search).to_have_value("SOFIA")
    search.fill("")
    button(admin,"Todos los estudiantes").click()
    expect(admin.locator(".person")).to_have_count(24)
    admin.get_by_label("Salón",exact=True).select_option(label="7B")
    admin.get_by_label("Estado",exact=True).select_option(label="Matriculado")
    expect(admin.locator(".person")).to_have_count(8)
    for width in (1366,768,390):
        admin.set_viewport_size({"width":width,"height":850})
        for theme in ("claro","oscuro"):
            capture(admin,f"directorio-{width}-{theme}")
            button(admin,"Cambiar tema").click()
    print("OK directorio, filtros, regreso y temas")
    a,b=login(browser,"docente"),login(browser,"docente")
    open_science(a)
    open_science(b)
    manage="Gestionar actividades"
    button(b,manage).click()
    dialog=b.get_by_role("dialog")
    preview=button(b,"Previsualizar impacto")
    exam=b.get_by_label("Porcentaje Examen")
    exam.fill("10")
    expect(preview).to_be_enabled()
    expect(dialog).to_contain_text("Falta asignar 20,00")
    button(b,"Guardar borrador").click()
    expect(dialog).to_contain_text("Borrador guardado")
    button(b,"Cancelar").click()
    b.reload()
    open_science(b)
    button(b,manage).click()
    expect(exam).to_have_value("10.00")
    exam.fill("40")
    expect(dialog).to_contain_text("Excede el total en 10,00")
    button(b,"Recalcular Examen").click()
    expect(exam).to_have_value("30.00")
    button(b,"Distribuir equitativamente").click()
    expect(exam).to_have_value("25.00")
    button(b,"Nueva actividad").click()
    b.get_by_label("Nombre",exact=True).fill("Práctica adicional")
    b.get_by_label("Porcentaje",exact=True).fill("10,00")
    area=dialog.locator("textarea")
    area.fill("x"*1001)
    expect(dialog).to_contain_text("1000 / 1000")
    area.fill("Primera línea\nSegunda línea")
    capture(b,"logro")
    button(b,"Añadir borrador").click()
    button(b,"Editar Práctica adicional").click()
    expect(area).to_have_value("Primera línea\nSegunda línea")
    button(b,"Cancelar").click()
    button(b,"Eliminar Práctica adicional").click()
    expect(dialog).to_contain_text("Borrador eliminado")
    a.context.set_offline(True)
    expect(button(a,manage)).to_be_disabled()
    entry=a.get_by_label("Arbeláez Torres Taller")
    entry.fill("5")
    entry.press("Enter")
    expect(a.locator(".notice")).to_contain_text("Guardado localmente")
    capture(a,"edge-pendiente")
    for name,n in zip(["Taller","Laboratorio","Exposición","Examen"],["15,00","20.00","25","40"]):
        b.get_by_label("Porcentaje "+name).fill(n)
    for width in (390,768,1366):
        b.set_viewport_size({"width":width,"height":880})
        assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")
        capture(b,f"pesos-{width}")
    preview.click()
    expect(b.locator(".impact-line")).to_have_count(8)
    button(b,"Cancelar").click()
    preview.click()
    button(b,"Confirmar y recalcular").click()
    expect(dialog).to_have_count(0)
    expect(b.locator("thead")).to_contain_text("15 %")
    a.context.set_offline(False)
    expect(a.get_by_text("Sincronizado",exact=True)).to_be_visible()
    expect(a.locator("thead")).to_contain_text("15 %")
    expect(entry).to_have_value("5.00")
    expect(a.locator("tbody tr").first.locator(".final")).to_have_text("0.75")
    capture(a,"edge-actualizado")
    books=a.request.get(url+"/api/v1/dashboard").json()["books"]
    central=next(x for x in books if x["subject"]=="Ciencias" and x["label"]=="7B")
    scores=[s for s in central["scores"] if s["enrollment"]==central["students"][0]["id"]
            and s["activity"]==central["activities"][0]["id"]]
    assert len(scores)==1 and float(scores[0]["value"])==5
    assert central["students"][0]["total"]==0.75
    print("OK logro, borrador, cancelación, pesos y dos perfiles Edge con 5,00 al 15 %")
    browser.close()

