"""Fixed-viewport shell and navigation regressions (entire Fin service)."""

import pytest
from fastapi.testclient import TestClient

from fin.persistence import SQLiteCashRepository
from fin.web import create_app


@pytest.mark.parametrize("area", ["home", "money", "assets", "due", "activity", "review"])
def test_shared_viewport_shell_on_all_areas(tmp_path, area):
    path = tmp_path / "fictional-fixed-workspace.sqlite3"
    with SQLiteCashRepository(path):
        pass
    with TestClient(create_app(path), base_url="http://localhost") as client:
        response = client.get(f"/bank?area={area}")
        css = client.get("/assets/workspace-layout.css")
        script = client.get("/assets/workspace-layout.js")
        boot = client.get("/assets/workspace-boot.js")

    assert response.status_code == 200
    assert css.status_code == script.status_code == boot.status_code == 200
    assert 'id="workspace-stage"' in response.text
    assert f"workspace-stage-{area}" in response.text
    assert 'href="/assets/workspace-layout.css"' in response.text
    assert '<script src="/assets/workspace-boot.js"></script>' in response.text
    assert response.text.index("workspace-boot.js") < response.text.index("workspace.css")
    assert 'document.documentElement.classList.add("fin-enhanced")' in boot.text
    assert 'src="/assets/workspace-layout.js"' in response.text
    assert 'id="workspace-main"' in response.text
    assert 'id="workspace-dialog"' in response.text


def test_home_uses_fixed_tabs_and_detail_areas_have_pageable_panels(tmp_path):
    path = tmp_path / "fictional-tabs.sqlite3"
    with SQLiteCashRepository(path):
        pass
    with TestClient(create_app(path), base_url="http://localhost") as client:
        home = client.get("/bank?area=home")
        money = client.get("/bank?area=money")
        css = client.get("/assets/workspace-layout.css").text
        js = client.get("/assets/workspace-layout.js").text

    assert home.status_code == money.status_code == 200
    for panel in ("balance", "tasks", "queue"):
        assert f'data-home-panel="{panel}"' in home.text
        assert f'data-home-tab="{panel}"' in home.text
    assert 'id="object-list"' in money.text
    assert 'class="inspector"' in money.text
    assert "overflow:hidden" in css
    assert "setupListPager" in js
    assert "setupInspectorPager" in js
    assert "setupMobilePanes" in js
    assert 'a[href^="/bank"]' in js
    assert "location.assign(url)" not in js
    assert "navigationError" in js
    assert "A hidden mobile inspector has no measurable height until shown." in js
    assert 'history.pushState(null, "", url)' in js
    assert "new MutationObserver(initializeStage)" in js
