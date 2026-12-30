"""Bloque 4B. Requiere el servidor aislado iniciado con TESTIGO y cuenta global."""
import os
import re
import secrets
from pathlib import Path
from zipfile import ZipFile
from pypdf import PdfReader
from playwright.sync_api import expect, sync_playwright

url = os.environ["BASE_URL"]
assert url=="http://127.0.0.1:18142"
out=Path(os.environ["CAPTURES"])
out.mkdir(parents=True,exist_ok=True)
errors=[]


def new(path=""):
    p=browser.new_page(viewport=dict(width=1366,height=910))
    p.set_default_timeout(6000)
    p.on("pageerror",lambda e:errors.append(str(e)))
    p.on("dialog",lambda d:d.accept())
    p.goto(url+"/"+path)
    p.evaluate("navigator.serviceWorker.ready.then(()=>true)")
    return p


def click(label):
    p.get_by_role("button",name=label,exact=True).first.click()


def nav(label):
    p.locator("aside").get_by_title(label).click()


def fill(**data):
    for key,value in data.items():
        p.locator(f"[name={key}]").fill(value)


def submit(action="Guardar"):
    click(action)
    p.locator(".academic form").wait_for(state="detached")
    p.wait_for_timeout(280)


def activate(login,password):
    fill(code=code,login=login,password=password)
    click("Ingresar")
    click_wait=p.get_by_role("button",name="Activar cuenta")
    click_wait.wait_for()
    key=secrets.token_urlsafe(20)
    fill(password=key,repeat=key)
    click_wait.click()
    p.locator("aside").wait_for()


def capture(name):
    p.wait_for_timeout(180)
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"),name
    p.screenshot(path=out/(name+".png"),full_page=True)


def download(label,file):
    with p.expect_download() as download:
        click(label)
    download.value.save_as(out/file)
    return out/file


with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ["CHROMIUM"])
    p=new("superadmin")
    fill(email="root@example.test",password=os.environ["ROOT_PASSWORD"])
    click("Ingresar")
    click("Crear institución")
    fill(name="Colegio Nueva Esperanza",given_names="Ana",surnames="Test",login="admin",
         password=os.environ["ROOT_PASSWORD"])
    click("Confirmar")
    dd=p.locator("dd")
    code,temporary=dd.nth(1).inner_text(),dd.last.inner_text()
    click("Cerrar entrega")
    nav("Cerrar sesión")
    p=new()
    activate("admin",temporary)
    admin=p
    nav("Salones")
    for room in ["7A","7B"]:
        click("Crear salón")
        fill(capacity="4")
        p.locator("[name=level]").select_option(label="Séptimo")
        expect(p.get_by_label("Código del salón")).to_have_value(room)
        expect(p.locator("[name=letter]")).to_have_value(room[1])
        assert "AA" in p.locator("[name=letter]").inner_text()
        submit()
    nav("Docentes")
    keys=[]
    for i,given in enumerate(["Carlos","Camila"]):
        click("Crear docente")
        fill(given_names=given,surnames="Pérez",document="000"+str(i))
        submit()
        dd=p.locator(".academic dd")
        keys.append((dd.nth(3).inner_text(),dd.last.inner_text()))
        assert keys[-1][0]==("cperez" if not i else "cperez2")
        click("Cerrar entrega")
    print("OK alta global, activación administrativa, dos salones y dos docentes",flush=True)
    nav("Estudiantes")
    for i in range(6):
        click("Crear estudiante")
        fill(given_names=["Mar","Luis","Diana","Pedro","Sara","Julia"][i],surnames="Prueba",document=f"00{i+10}")
        assert not p.locator("form input[type=checkbox]").count()
        expect(p.locator("select[name=grade] option:checked")).to_have_text("Séptimo")
        p.locator("select[name=room]").select_option(index=1+i//3)
        submit("Matricular")
    capture("estudiantes")
    nav("Asignaturas")
    for i,subject in enumerate(["Matemáticas","Ciencias"]):
        click("Crear asignatura")
        fill(name=subject,abbreviation=["MAT","CIE"][i])
        p.get_by_label("Séptimo").check()
        assert not p.locator(".academic form select").count()
        click("Crear asignatura")
        for label in ("7A","7B"):
            p.get_by_label("Profesor responsable de "+label).select_option(
                label=["Carlos Pérez · cperez","Camila Pérez · cperez2"][i])
        click("Guardar asignaciones")
        expect(p.locator(".academic tbody tr").filter(has_text=subject)).to_contain_text("2 de 2")
    assert not re.search(r"[a-f0-9]{8}-[a-f0-9]{4}-",p.locator(".academic").inner_text())
    click("Gestionar Ciencias")
    assert "Reemplazar" not in p.locator(".academic").inner_text()
    assert not re.search(r"[a-f0-9]{8}-[a-f0-9]{4}-",p.locator(".academic").inner_text())
    nav("Docentes")
    p.locator(".academic button.subject").first.click()
    expect(p.get_by_role("button",name="Desactivar",exact=True)).to_be_disabled()
    nav("Asignaturas")
    for w in (390,768,1366):
        p.set_viewport_size(dict(width=w,height=900))
        capture(f"materias-{w}")
        click("Cambiar tema")
        capture(f"materias-{w}-oscuro")
        click("Cambiar tema")
    nav("Calificaciones")
    p.get_by_text("Salón 7A",exact=True).click()
    batch="Generar boletines del salón"
    expect(p.get_by_role("button",name=batch)).to_be_disabled()
    capture("bloqueo")
    print("OK seis matrículas, dos materias, bloqueo de boletines",flush=True)
    for i,subject in enumerate(["Matemáticas","Ciencias"]):
        p=new()
        activate(*keys[i])
        for room in ("7A","7B"):
            def sheet():
                nav("Mis planillas")
                p.get_by_text(subject+" · "+room,exact=True).click()
            sheet()
            p.get_by_role("dialog").wait_for()
            click("Nueva actividad")
            dialog=p.get_by_role("dialog")
            dialog.get_by_label("Nombre").fill("Taller")
            dialog.get_by_label("Porcentaje").fill("100")
            dialog.get_by_label("Logro evaluado").fill("Interpreta la actividad.")
            click("Añadir borrador")
            click("Guardar actividades")
            cells=p.locator(".cell")
            expect(cells).to_have_count(3)
            for j in range(3):
                if i==j==0 and room=="7A":
                    p.context.set_offline(True)
                    p.get_by_text("Sin conexión",exact=True).wait_for()
                    cells.first.fill("4.20")
                    cells.first.press("Enter")
                    expect(p.locator(".notice")).to_contain_text("Guardado localmente")
                    p.reload()
                    sheet()
                    expect(cells.first).to_have_value("4.20")
                    capture("offline")
                    p.context.set_offline(False)
                    expect(p.get_by_text("Sincronizado",exact=True)).to_be_visible()
                else:
                    cells.nth(j).fill("4.50")
                    cells.nth(j).press("Enter")
                p.wait_for_timeout(220)
            with p.expect_response(lambda r:r.url.endswith("/sync")) as res:
                click("Volver")
            assert res.value.ok and all(x.get("score") for x in res.value.json())
    print("OK cuatro planillas, actividades, doce notas, Edge y sincronización",flush=True)
    p=admin
    nav("Inicio")
    nav("Calificaciones")
    p.get_by_text("Salón 7A",exact=True).click()
    expect(p.get_by_role("button",name=batch)).to_be_enabled()
    capture("boletines")
    click("Generar")
    p.locator("iframe").wait_for()
    pdf=PdfReader(download("Descargar PDF","estudiante.pdf"))
    assert len(pdf.pages)==1 and "Séptimo" in pdf.pages[0].extract_text()
    click("Cerrar vista previa")
    click(batch)
    assert len(PdfReader(download("Descargar PDF conjunto","salon.pdf")).pages)==3
    with ZipFile(download("Descargar ZIP","salon.zip")) as z:
        assert len(z.namelist())==3
    assert not errors,errors
    print("OK boletín individual, PDF de tres páginas y ZIP de tres archivos",code)
    browser.close()
