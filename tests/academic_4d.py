"""Escenario de § 19.22 en dos instituciones sintéticas con vacantes previas."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import re
import secrets
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

URL = os.environ["BASE_URL"]
assert URL == "http://127.0.0.1:18144"
API = URL + "/api/v1/"
OUT = Path(os.environ["CAPTURES"])
OUT.mkdir(parents=True, exist_ok=True)
NAME = "Ciencias Sociales"
HEADERS = {"X-Planapp": "1"}


def click(p, name):
    p.get_by_role("button", name=name, exact=True).first.click()


def nav(p, name):
    p.locator("aside").get_by_title(name).click()


def login(p, code, user, password, activate=False):
    for k, v in dict(code=code, login=user, password=password).items():
        p.locator(f"[name={k}]").fill(v)
    click(p, "Ingresar")
    if activate:
        password = secrets.token_hex(18) + "Tb8"
        p.locator("[name=repeat]").wait_for()
        for k in ("password", "repeat"):
            p.locator(f"[name={k}]").fill(password)
        click(p, "Activar cuenta")
    p.locator("aside").wait_for()
    return password


def page(browser):
    p = browser.new_page(viewport=dict(width=1366, height=910))
    p.set_default_timeout(10000)
    p.on("dialog", lambda dialog: dialog.accept())
    p.goto(URL)
    p.evaluate("navigator.serviceWorker.ready.then(()=>true)")
    return p


def get(p, path):
    r = p.request.get(API + path)
    assert r.ok, (path, r.status)
    return r.json()


def write(p, path, status=200, **data):
    r = p.request.post(API + "academic/" + path, headers=HEADERS,
                       data=dict(operation=str(uuid4()), **data))
    assert r.status == status, (path, r.status)
    return r.json()


def books(p):
    return {b["label"]: b for b in get(p, "dashboard")["books"] if b["subject"] == NAME}


def manage(p, coverage, name=NAME):
    nav(p, "Asignaturas")
    row = p.locator(".subjects tbody tr").filter(has_text=name)
    expect(row).to_have_count(1)
    expect(row).to_contain_text(coverage)
    row.get_by_role("button", name="Gestionar "+name, exact=True).click()
    expect(p.locator(".academic h2")).to_have_text("Gestionar · " + name)


def choose(p, label, staff):
    p.get_by_label("Profesor responsable de " + label).select_option(staff["id"])


def save(p, coverage, name=NAME):
    click(p, "Guardar asignaciones")
    expect(p.locator(".academic tbody tr").filter(has_text=name)).to_contain_text(coverage)
    expect(p.get_by_text("Asignaciones guardadas correctamente.")).to_be_visible()
    assert not re.search(r"[a-f0-9]{8}-[a-f0-9]{4}-", p.locator(".academic").inner_text())


def profile(p, staff, labels):
    nav(p, "Docentes")
    p.locator("button.subject").filter(has_text=staff["login"]).click()
    assigned = p.locator(".academic .line").filter(has_text=NAME)
    expect(assigned).to_have_count(len(labels))
    for label in labels:
        expect(assigned.filter(has_text=label)).to_have_count(1)
    nav(p, "Inicio")


def verify_teacher(p, labels, forbidden):
    nav(p, "Inicio")
    expect(p.locator("button.subject h2").filter(has_text=NAME)).to_have_count(1)
    nav(p, "Mis asignaturas")
    p.locator("button.subject").filter(has_text=NAME).click()
    expect(p.locator(".listbutton")).to_have_count(len(labels))
    for label in labels:
        expect(p.get_by_text(NAME+" · "+label, exact=True)).to_be_visible()
    assert set(books(p)) == set(labels)
    assert get(p, "gradebooks/" + books(p)[labels[0]]["id"])
    assert p.request.get(API+"gradebooks/"+forbidden).status == 404
    assert p.request.post(API+"activities", headers=HEADERS,
        data=dict(book=forbidden, name="Actividad", weight=100, goal="Ejemplo")).status == 404
    p.get_by_text(NAME+" · "+labels[0], exact=True).click()
    expect(p.get_by_role("dialog")).to_be_visible()
    click(p, "Cancelar")
    click(p, "Volver")


def scenario(browser, code, foreign):
    admin = page(browser)
    key = os.environ["DEMO_TEST_PASSWORD" if code == "CEDROS" else "WITNESS_PASSWORD"]
    login(admin, code, "admin", key)
    before = get(admin, "dashboard")["books"]
    staff = [write(admin, "teachers", given_names=n, surnames=s, kind="CC", document=d)
             for n, s, d in [("Martha","Rodríguez","10001"),("John","Pérez","10002")]]
    martha, john = staff
    nav(admin, "Asignaturas")
    click(admin, "Crear asignatura")
    admin.locator("[name=name]").fill(NAME)
    admin.locator("[name=abbreviation]").fill("CS")
    for grade in ("Séptimo", "Octavo"):
        admin.get_by_label(grade).check()
    expect(admin.locator(".included")).to_contain_text("7A, 7B, 8A")
    assert not admin.locator(".academic form select").count()
    click(admin, "Crear asignatura")
    expect(admin.locator(".academic h2")).to_have_text("Gestionar · "+NAME)
    expect(admin.locator(".academic form .pill").first).to_contain_text("0 de 3")
    initial = books(admin)
    assert set(initial) == {"7A","7B","8A"}
    assert all(x["teacher_name"] == "Sin docente" for x in initial.values())
    click(admin, "Cancelar")
    manage(admin, "0 de 3")
    print(code, "1 OK creación y salida sin asignar", flush=True)
    choose(admin, "7A", martha)
    choose(admin, "7B", john)
    for width in (390, 768, 1366):
        admin.set_viewport_size(dict(width=width,height=910))
        assert admin.evaluate("document.documentElement.scrollWidth <= innerWidth")
        admin.screenshot(path=OUT/f"{code}-gestion-{width}.png", full_page=True)
    save(admin, "2 de 3")
    expect(admin.locator(".subjects tr").filter(has_text=NAME)).to_contain_text("2 de 3")
    profile(admin, martha, ["7A"])
    profile(admin, john, ["7B"])
    print(code, "2 OK gestión parcial y perfiles", flush=True)
    users = []
    for t, own, other in [(martha,"7A","7B"),(john,"7B","7A")]:
        p = page(browser)
        password = login(p, code, t["login"], t["temporary"], True)
        verify_teacher(p, [own], initial[other]["id"])
        users.append((p, t["login"], password, own, initial[other]["id"]))
    print(code, "3 OK panel, planillas y rechazos cruzados de lectura y escritura", flush=True)
    for p, user, pwd, own, forbidden in users:
        p.reload()
        verify_teacher(p, [own], forbidden)
        nav(p, "Cerrar sesión")
        login(p, code, user, pwd)
        verify_teacher(p, [own], forbidden)
    admin.reload()
    login(admin, code, "admin", key)
    profile(admin, martha, ["7A"])
    profile(admin, john, ["7B"])
    print(code, "4 OK recarga y reingreso", flush=True)
    manage(admin, "2 de 3")
    choose(admin, "8A", martha)
    save(admin, "3 de 3")
    manage(admin, "3 de 3")
    assert not admin.locator(".academic form select").count()
    verify_teacher(users[0][0], ["7A","8A"], initial["7B"]["id"])
    verify_teacher(users[1][0], ["7B"], initial["7A"]["id"])
    assert {k:v["id"] for k,v in books(admin).items()} == {k:v["id"] for k,v in initial.items()}
    for i, (p, _, _, own, _) in enumerate(users):
        response = p.request.post(API+"activities", headers=HEADERS,
            data=dict(book=initial[own]["id"], name="Taller "+own, weight=40+i, goal="Prueba"))
        assert response.status == 201, response.status
    for label, weight in [("7A",40),("7B",41)]:
        acts = get(admin, "activities?book_id="+initial[label]["id"])
        assert len(acts)==1 and acts[0]["name"]=="Taller "+label and float(acts[0]["weight"])==weight
    assert not get(admin, "activities?book_id="+initial["8A"]["id"])
    profile(admin, martha, ["7A","8A"])
    print(code, "5 OK 3 de 3, mismas planillas", flush=True)
    subject, = [s["id"] for s in get(admin,"academic")["subjects"] if s["name"] == NAME]
    write(admin,"assignments",409,subject=subject,
          assignments=[dict(room=initial["7A"]["room"], teacher=john["id"])])
    assert books(admin)["7A"]["teacher"] == martha["id"]
    print(code, "6 OK sustitución rechazada", flush=True)
    nav(admin,"Salones")
    click(admin,"Crear salón")
    admin.locator("[name=level]").select_option(label="Séptimo")
    expect(admin.get_by_label("Código del salón")).to_have_value("7C")
    click(admin,"Guardar")
    admin.locator(".academic form").wait_for(state="detached")
    manage(admin,"3 de 4")
    new = books(admin)["7C"]
    assert not new["teacher"] and not new["activities"] and not new["scores"]
    assert {k:v["teacher"] for k,v in books(admin).items()} == {
        "7A":martha["id"],"7B":john["id"],"8A":martha["id"],"7C":None}
    print(code, "7 OK 7C vacante", flush=True)
    click(admin,"Cancelar")
    manage(admin,"0 de 3","Vacante anterior")
    choose(admin,"7A",martha)
    save(admin,"1 de 3","Vacante anterior")
    after = get(admin,"dashboard")["books"]
    assert len([x for x in after if x["subject"]==NAME]) == 4
    by_id = {b["id"]: b for b in after}
    for old in before:
        if old["subject"] != "Vacante anterior":
            actual = by_id[old["id"]]
            for field in old:
                if field == "scores":
                    def ordered(b):
                        return sorted(b[field], key=lambda row: row["id"])
                    assert ordered(actual) == ordered(old), field
                else:
                    assert actual[field] == old[field], (old["subject"], field)
    if foreign:
        write(admin,"assignments",404,subject=subject,
              assignments=[dict(room=new["room"],teacher=foreign)])
    barrier = Barrier(2)
    cookie = "; ".join(c["name"]+"="+c["value"] for c in admin.context.cookies())

    def compete(t):
        payload = dict(operation=str(uuid4()), subject=subject,
                       assignments=[dict(room=new["room"],teacher=t["id"])])
        req = Request(API+"academic/assignments", data=json.dumps(payload).encode(),
                      headers={**HEADERS, "Content-Type":"application/json", "Cookie":cookie})
        barrier.wait(timeout=5)
        try:
            with urlopen(req, timeout=10) as response:
                return response.status
        except HTTPError as error:
            return error.code

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(compete, staff))
    assert sorted(results) == [200,409], results
    winner = staff[results.index(200)]["id"]
    assert books(admin)["7C"]["teacher"] == winner
    assert books(admin)["7C"]["id"] == new["id"]
    print(code, "8 OK concurrencia 200/409, vacante previa e historial", flush=True)
    return martha["id"]


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ["CHROMIUM"])
    previous = scenario(browser, "TESTIGO", None)
    scenario(browser, "CEDROS", previous)
    browser.close()
