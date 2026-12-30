"""Playwright 4A. Solo proyecto aislado con TESTIGO y LAB."""
import os
import secrets
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

url = os.environ["BASE_URL"]
assert url in ("http://127.0.0.1:18141","http://127.0.0.1:18142")
out = Path(os.environ["CAPTURES"])
out.mkdir(exist_ok=True, parents=True)
errors = []


def button(label):
    return page.get_by_role("button",name=label,exact=True)


def fill(**fields):
    for name, value in fields.items():
        page.locator(f"input[name={name}]").fill(value)


def nav(name):
    page.locator("aside").get_by_title(name).click()


def widths(name):
    for width in (390,768,1366):
        page.set_viewport_size(dict(width=width,height=900))
        for theme in ("claro","oscuro"):
            page.wait_for_timeout(120)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (name,width)
            page.screenshot(path=out/f"{name}-{width}-{theme}.png",full_page=True)
            button("Cambiar tema").click()


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ["CHROMIUM"])
    page = browser.new_page(viewport=dict(width=1366,height=900))
    page.on("dialog", lambda d:d.accept())
    page.on("pageerror",lambda exc:errors.append(str(exc)))
    page.set_default_timeout(6500)
    page.goto(url+"/superadmin")
    page.evaluate("navigator.serviceWorker.ready.then(()=>true)")
    fill(email="root@example.test",password=os.environ["ROOT_PASSWORD"])
    button("Ingresar").click()
    expect(page.locator(".role")).to_have_text("Superusuario")
    page.reload()
    button("Consultar instituciones").click()
    page.get_by_label("Buscar institución").fill("TESTIGO")
    expect(page.locator("main button.card")).to_have_count(1)
    page.get_by_label("Buscar institución").fill("")
    page.get_by_label("Clasificación").select_option("test")
    button("Crear institución").click()
    widths("alta")
    fill(name="Academia del Río",given_names="Elena",surnames="Ejemplo",login="admin",
         password=os.environ["ROOT_PASSWORD"])
    button("Confirmar").click()
    dd=page.locator("dd")
    expect(dd).to_have_count(4)
    code, temporary=dd.nth(1).inner_text(),dd.last.inner_text()
    assert len(temporary)==16
    assert temporary not in page.evaluate("JSON.stringify([localStorage,sessionStorage])")
    button("Cerrar entrega").click()
    button("Crear administrador").wait_for()
    assert temporary not in page.locator("body").inner_text()
    widths("detalle")
    button("Crear administrador").click()
    fill(given_names="Luis",surnames="Ejemplo",login="segundo",password=os.environ["ROOT_PASSWORD"])
    def lost(route):
        assert route.fetch().status==201
        route.abort()
    page.route("**/admins",lost,times=1)
    button("Confirmar").click()
    expect(page.get_by_role("alert")).to_contain_text("Operación confirmada")
    expect(page.locator("article")).to_have_count(2)
    nav("Cerrar sesión")
    button("Ingresar").wait_for()
    print("OK acceso global, recarga, búsqueda, alta, entrega, respuesta perdida, temas y anchos")
    page.goto(url)
    fill(code=code,login="admin",password=temporary)
    button("Ingresar").click()
    button("Activar cuenta").wait_for()
    password=secrets.token_urlsafe(20)
    fill(password=password,repeat=password)
    button("Activar cuenta").click()
    page.get_by_text("Configuración inicial").wait_for()
    page.get_by_text("Entorno de pruebas").wait_for()
    widths("inicio")
    nav("Estudiantes")
    page.get_by_text("Aún no hay estudiantes registrados.").wait_for()
    nav("Calificaciones")
    page.get_by_text("No hay planillas disponibles.").wait_for()
    nav("Cerrar sesión")
    fill(code=code,login="admin",password=password)
    button("Ingresar").click()
    page.get_by_text("Configuración inicial").wait_for()
    nav("Cerrar sesión")
    print("OK activación, guía y vistas sin datos, nueva clave")
    fill(code="LAB",login="teacher",password=os.environ["WITNESS_PASSWORD"])
    button("Ingresar").click()
    page.get_by_text("Historia · 6A",exact=True).first.click()
    button("Gestionar actividades").click()
    page.get_by_label("Porcentaje Taller 40").fill("35")
    button("Recalcular Taller 60").click()
    button("Previsualizar impacto").click()
    expect(page.get_by_role("dialog")).to_contain_text("Propuesta")
    page.reload()
    page.get_by_text("Historia · 6A",exact=True).first.click()
    first=page.locator(".cell").first
    new="4.20" if first.input_value()!="4.20" else "3.80"
    page.context.set_offline(True)
    page.get_by_text("Sin conexión",exact=True).wait_for()
    first.fill(new)
    first.press("Enter")
    expect(page.locator(".notice")).to_contain_text("Guardado localmente")
    page.reload()
    page.get_by_text("Historia · 6A",exact=True).first.click()
    expect(first).to_have_value(new)
    page.context.set_offline(False)
    expect(page.get_by_text("Sincronizado",exact=True)).to_be_visible()
    button("Volver").click()
    nav("Cerrar sesión")
    fill(code="LAB",login="admin",password=os.environ["WITNESS_PASSWORD"])
    button("Ingresar").click()
    nav("Calificaciones")
    page.get_by_text("Salón 6A",exact=True).click()
    page.locator(".reports").get_by_role("button",name="Asignaturas",exact=True).click()
    page.get_by_text("Historia · 6A",exact=True).click()
    expect(first).to_have_value(new)
    expect(first).to_be_disabled()
    assert not errors,errors
    print("OK actividades, vista previa, Edge, recarga offline, sincronización y lectura administrativa")
    browser.close()
