import sys, os
from playwright.sync_api import sync_playwright
T, OUT = sys.argv[1], sys.argv[2]
senha = open(os.path.join(T, "senha.txt")).read().strip()
B = "http://localhost:8081"
with sync_playwright() as p:
    br = p.chromium.launch(channel="chrome")
    pg = br.new_page(viewport={"width": 1280, "height": 1500}, device_scale_factor=2)
    pg.goto(B + "/login"); pg.fill("[name=usuario]", "agencia.exemplo"); pg.fill("[name=senha]", senha); pg.click("button[type=submit]")
    pg.wait_for_url("**/enquadramento"); pg.wait_for_timeout(3000)
    pg.click('[data-b="DO1"]'); pg.wait_for_timeout(2000)
    pg.locator("#curve").evaluate("e=>e.closest('section').scrollIntoView()"); pg.wait_for_timeout(800)
    pg.locator("#curve").evaluate("e=>e.closest('section').id||(e.closest('section').id='curveSec')")
    pg.locator("section:has(#curve)").screenshot(path=os.path.join(OUT, "cap_curva.png"))
    pg.locator("#mapSec").scroll_into_view_if_needed(); pg.wait_for_timeout(9000)
    pg.select_option("#mSel", "DO1-46"); pg.wait_for_timeout(5000)
    pg.locator("#mapSec").screenshot(path=os.path.join(OUT, "cap_mapa.png"))
    pg.evaluate("""()=>{const x=document.createElement('button');x.dataset.a='DO1-abrecampo-CU';document.body.append(x);x.click();x.remove()}""")
    pg.wait_for_timeout(1500)
    pg.fill("#rt", "Declaração da Prefeitura de Abre Campo e relatório técnico do prestador, com ART.")
    pg.fill("#rete", pg.input_value("#rete") or "ETE Abre Campo")
    pg.fill("#rcol", "70"); pg.fill("#rtra", "25"); pg.evaluate("document.activeElement.blur()"); pg.wait_for_timeout(300)
    pg.locator("#rf").screenshot(path=os.path.join(OUT, "cap_comprovacao.png"))
    br.close()
print("ok")
