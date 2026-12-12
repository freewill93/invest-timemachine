#!/usr/bin/env python3
"""앱인토스 콘솔 등록용 세로형 스크린샷(636×1048 PNG) 4장 생성.
dist/를 그대로 서빙해 실제 번들 화면을 담는다. 사용: python3 tools/store-shots.py
"""
import os
import threading
import functools
import http.server
import socketserver
from pathlib import Path

os.environ.setdefault("LD_LIBRARY_PATH", "/workspace/.tools/sysroot/usr/lib/x86_64-linux-gnu")
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
OUT = ROOT.parents[1] / "downloads"          # /workspace/downloads
PORT = 8139
W, H = 636, 1048
OUT.mkdir(parents=True, exist_ok=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


socketserver.TCPServer.allow_reuse_address = True
httpd = socketserver.TCPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(DIST)))
threading.Thread(target=httpd.serve_forever, daemon=True).start()

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
    page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="networkidle")
    page.wait_for_timeout(600)
    page.screenshot(path=str(OUT / "retire-fit-store-01-chat.png"))
    print("01 chat", W, H)

    page.click("#f-skip")
    page.wait_for_timeout(900)
    page.screenshot(path=str(OUT / "retire-fit-store-02-result.png"))
    print("02 result")

    page.click('.seg-item[data-tab="etf"]')
    page.wait_for_timeout(600)
    page.screenshot(path=str(OUT / "retire-fit-store-03-etf.png"))
    print("03 etf")

    page.click('.seg-item[data-tab="lab"]')
    page.wait_for_timeout(500)
    page.screenshot(path=str(OUT / "retire-fit-store-04-lab.png"))
    print("04 lab")

    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    print("636px 폭 오버플로:", overflow)
    browser.close()
httpd.shutdown()
