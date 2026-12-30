"""Compara el mismo lote en dos contextos Chromium. Solo datos ficticios."""

from playwright.sync_api import sync_playwright, expect
import os, json, time, statistics

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROMIUM"),
        args=["--no-sandbox"] if os.getenv("CI") else [],
    )
    data = []
    for latency in (0, 150):
        for edge in (False, True):
            ctx = browser.new_context()
            page = ctx.new_page()
            page.set_default_timeout(10000)
            page.on("dialog", lambda d: d.accept() if edge else d.dismiss())
            page.goto(os.getenv("BASE_URL", "http://127.0.0.1:8000"))
            for k, v in [
                ("code", "CEDROS"),
                ("login", "docente"),
                ("password", "PlanappDemo!27"),
            ]:
                page.locator("[name=" + k + "]").fill(v)
            page.get_by_text("Ingresar", exact=True).click()
            page.get_by_text("Álgebra · 7A", exact=True).click()
            cdp = ctx.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send(
                "Network.emulateNetworkConditions",
                dict(
                    offline=False,
                    latency=latency,
                    downloadThroughput=-1,
                    uploadThroughput=-1,
                ),
            )
            page.evaluate("""() => {
            window.sample={requests:0, sent:0, received:0}
            const original=window.fetch
            window.fetch=async (url,opts)=>{
                const res=await original(url,opts)
                if(String(url).includes('/api/v1/')){
                  sample.requests++
                  sample.sent+=new TextEncoder().encode(opts?.body||'').byteLength
                  sample.received+=(await res.clone().arrayBuffer()).byteLength
                }
                return res
            }
            }""")
            times = []
            for field in ["Taller", "Quiz", "Proyecto", "Examen"]:
                cell = page.get_by_label("Suárez Ortiz " + field)
                for val in ("2.65", "4.15"):
                    cell.fill(val.replace(".", ","))
                    start = time.perf_counter()
                    cell.press("Enter")
                    page.wait_for_function("([el,v])=>el.value===v",arg=[cell.element_handle(),val])
                    times.append(round((time.perf_counter() - start) * 1000, 1))
            if edge:
                page.get_by_text("Sincronizar ahora", exact=True).click()
                expect(page.get_by_text("Sincronizado", exact=True)).to_be_visible()
            data.append(
                dict(
                    mode="Edge" if edge else "Central",
                    latency_ms=latency,
                    edits=8,
                    median_ui_ms=round(statistics.median(times), 1),
                    samples=times,
                    **page.evaluate("window.sample"),
                )
            )
            ctx.close()
    print(json.dumps(data, indent=2))
