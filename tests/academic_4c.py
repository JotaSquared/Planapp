"""Ejecutar una vez sobre TESTIGO aislado después de Pytest."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

url = os.environ["BASE_URL"]
assert url == "http://127.0.0.1:18143"
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ["CHROMIUM"])
    p = browser.new_page()
    p.set_default_timeout(6000)
    p.on("dialog", lambda d: d.accept())
    p.goto(url)
    for k, v in dict(code="TESTIGO", login="admin", password=os.environ["WITNESS_PASSWORD"]).items():
        p.locator(f"[name={k}]").fill(v)

    def click(name):
        p.get_by_role("button", name=name, exact=True).first.click()

    click("Ingresar")
    p.locator("aside").get_by_title("Estudiantes").click()
    click("Crear estudiante")
    expect(p.get_by_role("button", name="Matricular", exact=True)).to_be_disabled()
    expect(p.get_by_text("No hay salones disponibles.", exact=False)).to_be_visible()
    headers = {"Cookie": "; ".join(c["name"]+"="+c["value"] for c in p.context.cookies()),
               "Content-Type": "application/json", "X-Planapp": "1"}

    def post(path, data, barrier=None):
        payload = json.dumps(dict(operation=str(uuid4()), **data)).encode()
        req = Request(url+"/api/v1/academic/"+path, data=payload, headers=headers)
        if barrier:
            barrier.wait(timeout=5)
        try:
            with urlopen(req, timeout=10) as response:
                return response.status
        except HTTPError as error:
            return error.code

    def race(path, data):
        barrier = Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: post(path, data, barrier), range(2)))
        assert sorted(results) == [200, 409], (path, results)

    race("rooms", dict(level=10, letter="C", capacity=1))
    for letter in ("A", "B"):
        assert post("rooms", dict(level=11, letter=letter)) == 200
    rooms = p.request.get(url+"/api/v1/academic").json()["rooms"]
    ids = {r["label"]: r["id"] for r in rooms}
    p.locator("aside").get_by_title("Inicio").click()
    p.locator("aside").get_by_title("Estudiantes").click()
    click("Crear estudiante")
    grade = p.locator("select[name=grade]")
    room = p.locator("select[name=room]")
    grade.select_option(label="Décimo")
    expect(room).to_have_value(ids["10C"])
    grade.select_option(label="Undécimo")
    expect(room).to_have_value("")
    expect(room.locator("option")).to_have_count(3)
    assert "10C" not in room.inner_text()
    data = dict(given_names="Sol", surnames="López", kind="TI", document="00045")
    race("students", dict(data, room=ids["11B"]))
    assert post("students", dict(data, room=ids["10C"], document="00046")) == 200
    p.locator("aside").get_by_title("Inicio").click()
    p.locator("aside").get_by_title("Estudiantes").click()
    click("Crear estudiante")
    expect(grade.locator("option")).to_have_count(2)
    assert "Décimo" not in grade.inner_text()
    for k in ("given_names", "surnames", "document"):
        p.locator(f"[name={k}]").fill(data[k])
    room.select_option(ids["11A"])
    click("Matricular")
    expect(p.get_by_text("Documento ya registrado.", exact=False)).to_be_visible()
    p.locator("[name=document]").fill("00047")
    click("Guardar y crear otro")
    expect(p.locator("[name=document]")).to_have_value("")
    students = p.request.get(url+"/api/v1/students").json()["students"]
    assert len(students) == 4
    print("OK bloqueo, filtros, cupos, homónimos, duplicados concurrentes de salón y documento, alta consecutiva")
    browser.close()
