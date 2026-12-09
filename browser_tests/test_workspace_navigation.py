"""Chromium regression coverage for the fixed Fin workspace."""

import os
import socket
from threading import Thread
from time import sleep

import pytest
from playwright.sync_api import expect, sync_playwright
from uvicorn import Config, Server

from fin.persistence import SQLiteCashRepository
from fin.web import create_app


@pytest.fixture
def workspace_url(tmp_path):
    path = tmp_path / "fictional-browser-workspace.sqlite3"
    with SQLiteCashRepository(path):
        pass
    with socket.create_server(("127.0.0.1", 0)) as listener:
        host, port = listener.getsockname()
        server = Server(Config(create_app(path), log_level="warning", ws="none"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                if not thread.is_alive():
                    pytest.fail("Fin stopped before the browser test could connect")
                sleep(0.025)
            else:
                pytest.fail("Fin did not start within five seconds")
            yield f"http://{host}:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=5)


def test_repeated_section_switches_keep_the_same_document(workspace_url):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("FIN_BROWSER_EXECUTABLE")
        )
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            document_requests = []

            def record_document(request):
                if request.resource_type == "document":
                    document_requests.append(request.url)

            page.on("request", record_document)
            page.goto(f"{workspace_url}/bank?area=money&as_of=2026-01-15")
            page.evaluate(
                """() => {
                    window.originalWorkspaceShell = [
                        document.querySelector(".topbar"),
                        document.querySelector(".rail"),
                        document.querySelector("#workspace-date"),
                    ];
                }"""
            )

            def check_section(area):
                expect(page.locator("#workspace-stage")).to_have_attribute("data-area", area)
                assert len(document_requests) == 1, (
                    f"Unexpected document loads: {document_requests}"
                )
                assert page.evaluate(
                    """() => window.originalWorkspaceShell?.every((node, index) =>
                        node === document.querySelector([".topbar", ".rail", "#workspace-date"][index])
                    )"""
                )

            rail = page.locator(".rail-nav")
            for area in ("home", "money", "assets", "due", "activity", "review", "money"):
                rail.locator(f'a[href*="area={area}&"]').click()
                check_section(area)
                expect(page.locator("#workspace-date")).to_have_value("2026-01-15")

            page.locator("header .logo").click()
            check_section("home")
            page.go_back()
            check_section("money")
            expect(page.locator("#workspace-date")).to_have_value("2026-01-15")
        finally:
            browser.close()
