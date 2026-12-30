"""FB-014. Sirve frontend/dist en memoria con respuestas simuladas y sin backend."""
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

dist = Path(os.getenv("PLANAPP_DIST", Path(__file__).resolve().parents[1] / "frontend" / "dist"))
out = Path(os.environ["CAPTURES"])
out.mkdir(parents=True, exist_ok=True)
names = ["Taller", "Laboratorio", "Exposición", "Examen"]
acts = [dict(id=str(i), name=name, weight=w, goal="Prueba", draft=False, protected=False)
        for i, (name, w) in enumerate(zip(names, ["20", "25", "25", "30"]))]
book = dict(id="b", subject="Ciencias", label="7B", year=2026, number=2, editable=True,
            cutoff="2099-01-01T00:00:00Z", activities=acts, students=[], scores=[])
user = dict(id="t", role="teacher", school="Demo", name="Docente")
responses = {
    "/api/v1/auth/login": user,
    "/api/v1/dashboard": dict(user=user, books=[book]),
    "/api/v1/gradebooks/b/weights": dict(revision=1, activities=acts, draft=None),
}
requests = []


def intercept(route):
    from urllib.parse import urlparse
    path = urlparse(route.request.url).path
    if path.startswith("/api/"):
        requests.append(path)
        if path in responses:
            return route.fulfill(json=responses[path])
        return route.abort()
    file = (dist / (path.lstrip("/") or "index.html")).resolve()
    if file.is_relative_to(dist) and file.is_file():
        return route.fulfill(path=file)
    route.abort()


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = browser.new_page(service_workers="block", viewport={"width":1366,"height":930})
    page.set_default_timeout(4500)
    page.route("**/*", intercept)
    page.on("dialog", lambda d: d.dismiss())
    page.goto("http://localhost:18144/")
    for key in ["code","login","password"]:
        page.locator(f"[name={key}]").fill("simulado")
    page.get_by_text("Ingresar", exact=True).click()
    page.get_by_text("Ciencias · 7B", exact=True).click()
    page.get_by_text("Gestionar actividades", exact=True).click()
    fields = [page.get_by_label("Porcentaje " + n) for n in names]
    button = page.get_by_role("button", name="Recalcular Taller", exact=True)
    hint = page.get_by_role("tooltip").filter(visible=True)
    warning = page.locator(".weight-line").first.locator(".weight-warning")
    expect(button).to_be_disabled()
    requests.clear()
    for total, selected, expected in [(85,20,35),(95,20,25),(100,20,None),(110,20,10),
                                      (115,20,5),(115,10,None),(115,15,None)]:
        initial = [str(selected),"25","25",str(total-selected-50)]
        for field, value in zip(fields,initial):
            field.fill(value)
        if expected is None:
            expect(button).to_be_disabled()
            if total > 100:
                expect(warning).to_have_text("No es posible recalcular esta actividad porque su porcentaje es insuficiente para compensar el exceso.")
            else:
                expect(warning).to_have_count(0)
        else:
            button.click()
            initial[0] = f"{expected:.2f}"
            expect(button).to_be_disabled()
            expect(page.get_by_text("Previsualizar impacto")).to_be_enabled()
        assert [f.input_value() for f in fields] == initial
        print(total, selected, "OK")
    page.screenshot(path=out/"exceso.png")
    fields[-1].fill("15,25")
    button.focus()
    expect(hint).to_have_text("Ajusta el porcentaje de esta actividad para que el total sea del 100 %, sin modificar las demás.")
    button.press("Escape")
    expect(hint).to_have_count(0)
    for width in (1366,390):
        page.set_viewport_size({"width":width,"height":900})
        page.mouse.move(1,1)
        button.hover()
        expect(hint).to_be_visible()
        assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
        page.screenshot(path=out/f"recalcular-{width}.png")
    button.click()
    expect(fields[0]).to_have_value("34.75")
    assert not requests, requests
    print("OK decimales, teclado, tooltip y cero peticiones al recalcular")
    browser.close()
