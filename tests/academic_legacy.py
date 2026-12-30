"""Actualización de una demo sintética ya iniciada. Solo puerto aislado 18142."""
import os
import sys
from uuid import uuid4
from playwright.sync_api import sync_playwright

url=os.environ["BASE_URL"]
assert url=="http://127.0.0.1:18142"
with sync_playwright() as pw:
    api=pw.request.new_context(base_url=url+"/api/v1/",extra_http_headers={"X-Planapp":"1"})

    def get(path):
        response=api.get(path)
        assert response.ok,path
        return response.json()

    def save(path,**kw):
        result=api.post("academic/"+path,data=dict(operation=str(uuid4()),**kw))
        assert result.ok,(path,result.status)
        return result.json()

    assert api.post("auth/login",data=dict(code="CEDROS",login="admin",password=os.environ["DEMO_TEST_PASSWORD"])).ok
    before=get("dashboard")
    def report():
        b=next(b for b in before["books"] if b["label"]=="7A")
        return get(f"reports/{b['room']}/{b['year']}/{b['number']}")

    if "prepare" in sys.argv:
        assert len(before["books"])==9 and report()["total"]==3
        rooms=get("academic")["rooms"]
        for room in rooms:
            label=room["label"]
            assert label in ("7A","7B","8A")
            save("rooms",room=room["id"],level=int(label[0]))
        assert [(r["id"],r["label"]) for r in rooms]==[
            (r["id"],r["label"]) for r in get("academic")["rooms"]]
        grades=get("academic")["grades"]
        teacher=save("teachers",given_names="Emma",surnames="Paz",kind="CC",document="00700")
        save("subjects",name="Inglés",abbreviation="ING",grades=[g["id"] for g in grades],
             teacher=teacher["id"],rooms=[r["id"] for r in rooms])
        after=get("dashboard")
        assert {b["id"]:b for b in before["books"]}=={b["id"]:b for b in after["books"] if b["subject"]!="Inglés"}
        save("students",given_names="Nora",surnames="Cruz",kind="TI",document="00701",room=rooms[0]["id"])
    dashboard=get("dashboard")
    assert dashboard["counts"]==dict(teachers=2,students=25,classrooms=3,subjects=4,vacancies=0)
    books=dashboard["books"]
    assert len(books)==12 and sum(len(b["scores"]) for b in books)==124
    assert sum(len(b["activities"]) for b in books)==32
    assert all(not b["scores"] and not b["activities"] for b in books if b["subject"]=="Inglés")
    assert report()["total"]==4 and report()["pending_count"]==9
    print("CEDROS sintética · 4 materias, 12 planillas, 25 estudiantes, 32 actividades, 124 notas, 9 boletines pendientes en 7A")
