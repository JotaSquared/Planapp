"""Requiere la demo aislada, tests/reports_fixture.sql, Playwright y pypdf."""
import os
from uuid import uuid4
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect
from pypdf import PdfReader

out = Path(os.environ["CAPTURES"])
out.mkdir(parents=True, exist_ok=True)
url = os.environ["BASE_URL"]
if url not in ("http://127.0.0.1:18121","http://127.0.0.1:18131","http://127.0.0.1:18132"):
    raise RuntimeError("Reservado para la demo aislada")


def read(content):
    pages = PdfReader(BytesIO(content)).pages
    assert pages
    result = []
    for n, page in enumerate(pages, 1):
        assert (page.mediabox.width, page.mediabox.height) == (612, 936)
        text = page.extract_text()
        assert "BORRADOR — Calificaciones sujetas a modificaciones" in text
        assert "Boletín de calificaciones" in text and "Logros evaluados" in text
        assert "Planapp" not in text and "%" not in text
        result.append(text)
    return result


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    page = browser.new_page(viewport={"width":1366, "height":960})
    page.set_default_timeout(8000)
    page.on("pageerror", lambda e: print("ERROR", e))
    page.goto(url)
    for field, value in (("code","CEDROS"),("login","admin"),("password","PlanappDemo!27")):
        page.locator(f"[name={field}]").fill(value)
    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    def download(label, filename):
        with page.expect_download() as event:
            click(label)
        item = event.value
        assert "_Borrador." in item.suggested_filename
        item.save_as(out / filename)
        return (out / filename).read_bytes()

    def capture(name):
        page.wait_for_timeout(250)
        page.screenshot(path=out / (name+".png"),full_page=True)

    click("Ingresar")
    page.locator("aside").get_by_title("Calificaciones").click()
    card = page.locator(".rooms button").filter(has_text="Salón 7A")
    expect(card).to_contain_text("7 completos · 1 pendiente")
    capture("tarjetas")
    card.click()
    batch = "Generar boletines del salón"
    button = page.get_by_role("button",name=batch)
    expect(button).to_be_disabled()
    expect(page.locator(".report-head")).to_contain_text("Hay 1 estudiante con calificaciones pendientes.")
    expect(page.locator(".reports")).to_contain_text("equipos desconectados")
    rows = page.locator(".roster [role=row]").filter(has=page.locator("strong"))
    expect(rows).to_have_count(8)
    capture("estudiantes")
    search = page.get_by_label("Buscar estudiante", exact=True)
    filters = page.get_by_label("Filtrar estudiantes")
    filters.select_option("complete")
    expect(rows).to_have_count(7)
    expect(button).to_be_disabled()
    filters.select_option("pending")
    search.fill("suarez")
    expect(rows).to_have_count(1)
    expect(rows.get_by_role("button",name="Bloqueado")).to_be_disabled()
    click("Ciencias")
    panel=page.locator(".report-panel")
    for part in ["Docente","3 de 4","0,00","Examen","Pendiente"]:
        expect(panel).to_contain_text(part)
    capture("pendientes")
    click("Ver planilla")
    expect(page.locator("h1")).to_have_text("Ciencias · 7A")
    capture("ciencias")
    click("Volver")
    expect(search).to_have_value("suarez")
    expect(filters).to_have_value("pending")
    click("Cerrar")
    filters.select_option("")
    search.fill("sofia")
    expect(rows).to_contain_text("Pineda Uribe")
    with page.expect_response(lambda r: "preview=true" in r.url) as event:
        click("Generar")
    frame = page.locator("iframe")
    expect(frame).to_be_visible()
    assert frame.get_attribute("src").startswith("blob:")
    preview=read(event.value.body())
    page.wait_for_timeout(1000)
    page.screenshot(path=out / "vista-previa.png")
    individual = read(download("Descargar PDF","individual.pdf"))
    assert preview==individual and len(individual)==1 and "Página 1 de 1" in individual[0]
    assert "Suárez Ortiz" not in individual[0] and "Sofía" in individual[0]
    assert individual[0].count("Aplicar los conceptos del periodo")==8
    assert individual[0].count("Taller:")==3 and individual[0].count("Examen:")==3
    assert "1,11" not in individual[0] and "Laboratorio:" in individual[0]
    # ReportLab usa también el código 127 para la viñeta en WinAnsi.
    assert individual[0].replace("\x7f", "•").count("•")==12
    # Chrome sin interfaz puede cerrar el proceso al abrir el diálogo nativo.
    frame.evaluate("el => {el.contentWindow.print = () => el.dataset.printed='yes'}")
    with page.expect_response(lambda r: "preview=true" in r.url) as event:
        click("Imprimir")
    assert event.value.ok
    expect(frame).to_have_attribute("data-printed", "yes")
    expect(page.get_by_role("alert")).to_have_count(0)
    click("Cerrar vista previa")
    search.fill("")
    for width in (1366,768,390):
        page.set_viewport_size({"width":width,"height":860})
        for mode in ("Estudiantes","Asignaturas"):
            page.locator(".reports").get_by_role("button",name=mode,exact=True).click()
            expect(button).to_be_disabled()
            for theme in ("claro","oscuro"):
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                capture(f"{mode}-{width}-{theme}")
                click("Cambiar tema")
    page.set_viewport_size({"width":1366,"height":960})
    page.get_by_label("Buscar asignatura").fill("Ál")
    page.get_by_text("Álgebra · 7A",exact=True).click()
    click("Volver")
    expect(page.get_by_label("Buscar asignatura")).to_have_value("Ál")
    teacher=browser.new_context(extra_http_headers={"X-Planapp":"1"}).request
    api=url+"/api/v1/"
    assert teacher.post(api+"auth/login",data=dict(code="CEDROS",login="docente",password="PlanappDemo!27")).ok
    books=teacher.get(api+"dashboard").json()["books"]
    b=next(x for x in books if x["label"]=="7A" and x["subject"]=="Ciencias")
    act=next(a["id"] for a in b["activities"] if a["name"]=="Examen")
    en=next(s["id"] for s in b["students"] if s["last_name"]=="Suárez Ortiz")
    version=next((x["version"] for x in b["scores"] if x["activity"]==act and x["enrollment"]==en),0)
    added=teacher.post(api+"scores",data=dict(book=b["id"],activity=act,enrollment=en,version=version,
                                             value="0",operation=str(uuid4())))
    assert added.ok
    cell=added.json()
    try:
        click("Actualizar datos")
        expect(button).to_be_enabled()
        click(batch)
        capture("salon")
        group = read(download("Descargar PDF conjunto","salon.pdf"))
        assert len(group)==8 and group[5]==individual[0]
        with ZipFile(BytesIO(download("Descargar ZIP","salon.zip"))) as archive:
            assert len(set(archive.namelist()))==8
            for i,file in enumerate(archive.namelist()):
                assert read(archive.read(file))==[group[i]]
        click("Cerrar")
        page.locator(".reports").get_by_role("button",name="Estudiantes",exact=True).click()
        search.fill("suarez")
        click("Generar")
        expect(frame).to_be_visible()
    finally:
        assert teacher.delete(api+"scores/"+cell["id"], params=dict(version=cell["version"],operation=str(uuid4()))).ok
    with page.expect_response(lambda r: "preview=false" in r.url) as event:
        click("Descargar PDF")
    assert event.value.status==409
    expect(frame).to_have_count(0)
    expect(page.get_by_role("alert")).to_contain_text("Los datos cambiaron")
    expect(button).to_be_disabled()
    expect(rows.get_by_role("button",name="Bloqueado")).to_be_disabled()
    capture("invalidado")
    page.locator("nav button").click()
    page.get_by_text("Salón 8A",exact=True).click()
    page.get_by_role("button",name="Geometría · Sin configurar").first.click()
    expect(panel).to_contain_text("Sin configurar")
    expect(panel).not_to_contain_text("actividades calificadas")
    capture("sin-configurar")
    page.locator("nav button").click()
    page.get_by_text("Salón Prueba PDF",exact=True).click()
    page.get_by_role("button", name="Generar",exact=True).first.click()
    pages = read(download("Descargar PDF","multipagina.pdf"))
    assert len(pages)>1
    for i,t in enumerate(pages,1):
        assert f"Página {i} de {len(pages)}" in t
        assert ("Convivencia" in t)==(i==len(pages))
        assert "Muñoz Vélez" in t
    combined = " ".join(" ".join(pages).split())
    assert "Analiza <x> & compara" in combined
    for n in range(1,21):
        assert combined.count(f"Cierre {n}.")==1
    assert "Síntesis <A> & B" in combined
    click("Cerrar vista previa")
    click(batch)
    expect(panel).to_contain_text("Parcialmente disponible")
    capture("parcial")
    dialogs=[]
    def confirm(dialog):
        dialogs.append(dialog.message)
        if len(dialogs)==1:
            dialog.dismiss()
        else:
            dialog.accept()
    page.on("dialog",confirm)
    click("Descargar PDF conjunto")
    assert "Registro incompleto" in dialogs[0]
    assert read(download("Descargar PDF conjunto","parcial.pdf"))==pages*2
    with ZipFile(BytesIO(download("Descargar ZIP","parcial.zip"))) as archive:
        assert len(set(archive.namelist()))==2
        assert all(read(archive.read(file))==pages for file in archive.namelist())
    # Escenario de § 19.18 sobre una matrícula completa. Todas las escrituras
    # se hacen con los permisos de la cuenta docente del segundo perfil.
    if url.endswith((":18131",":18132")):
        book=next(x for x in teacher.get(api+"dashboard").json()["books"]
                  if x["label"]=="7A" and x["subject"]=="Ciencias")
        student=book["students"][0]["id"]
        for activity,value in zip(book["activities"],["5.00","4.50","4.00","2.00"]):
            cell=next(c for c in book["scores"] if c["enrollment"]==student and c["activity"]==activity["id"])
            body=dict(book=book["id"],activity=activity["id"],enrollment=student,
                      value=value,operation=str(uuid4()),version=cell["version"])
            assert teacher.patch(api+"scores/"+cell["id"],data=body).ok
        report=api+f"reports/{book['room']}/2026/2/students/{student}/pdf"

        def document(filename):
            response=page.request.post(report,headers={"X-Planapp":"1"})
            assert response.ok
            (out/filename).write_bytes(response.body())
            return " ".join(read(response.body())[0].split())

        assert "3,73" in document("antes.pdf")
        t=browser.new_page(viewport={"width":1366,"height":925})
        t.goto(url)
        t.on("dialog",lambda d:d.accept())
        for field,value in (("code","CEDROS"),("login","docente"),("password",os.environ["DEMO_TEST_PASSWORD"])):
            t.locator(f"[name={field}]").fill(value)

        def press(name):
            t.get_by_role("button",name=name,exact=True).click()

        press("Ingresar")
        t.locator("aside").get_by_title("Mis planillas").click()
        t.get_by_text("Ciencias · 7A",exact=True).click()
        press("Gestionar actividades")
        expect(t.get_by_label("Eliminar Taller",exact=True)).to_be_disabled()
        press("Editar Taller")
        t.locator("textarea").fill("Reconoce células vegetales.\nCompara estructuras.")
        press("Guardar cambios")
        expect(t.get_by_role("dialog")).to_contain_text("Texto actualizado")
        updated=document("logro-actualizado.pdf")
        assert "Reconoce células vegetales." in updated and "Compara estructuras." in updated and "3,73" in updated
        for name,value in zip(["Taller","Laboratorio","Exposición","Examen"],["15","20","25","40"]):
            t.get_by_label("Porcentaje "+name).fill(value)
        press("Previsualizar impacto")
        expect(t.locator(".impact-line").first).to_contain_text("3,73")
        expect(t.locator(".impact-line").first).to_contain_text("3,45")
        t.screenshot(path=out/"impacto.png")
        press("Confirmar y recalcular")
        expect(t.locator("tbody tr").first.locator(".final")).to_have_text("3.45")
        final=document("recalculado.pdf")
        assert "3,45" in final and "Reconoce células vegetales." in final
        t.reload()
        t.locator("aside").get_by_title("Mis planillas").click()
        t.get_by_text("Ciencias · 7A",exact=True).click()
        expect(t.locator("tbody tr").first.locator(".final")).to_have_text("3.45")
        t.screenshot(path=out/"planilla-recalculada.png")
        print("OK PDF actualizado, 3,73 a 3,45 y persistencia tras recargar")
    page.context.set_offline(True)
    expect(page.get_by_text("Sin conexión.",exact=False).first).to_be_visible()
    expect(page.locator(".reports")).to_have_count(0)
    print("OK: vista, 3 descargas, 8 PDF equivalentes, dos temas, retorno, cancelación, lote parcial y offline")
    print(len(pages),"páginas por estudiante de prueba",out)
    browser.close()
