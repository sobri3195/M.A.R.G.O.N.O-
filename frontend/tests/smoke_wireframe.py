"""Smoke test the built demo with Playwright and an installed Chromium."""

import os
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


BASE_URL = os.getenv("MARGONO_URL", "http://127.0.0.1:4173")
CHROMIUM = os.getenv("MARGONO_CHROMIUM", "/usr/bin/chromium")
FEATURES = ("Radar Akun", "Jejak Konsisten", "Jam Hidup Digital", "Interest Cloud", "Passport Ringkas")


def check_layout(page, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(BASE_URL)
    expect(page.get_by_role("heading", name="Ringkasan jejak digital.")).to_be_visible()
    expect(page.locator(".topbar").get_by_text("[DEMO]", exact=True)).to_be_visible()
    for feature in FEATURES:
        expect(page.get_by_role("heading", name=feature, exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    assert page.locator(".activity-row").count() == 7
    assert page.locator(".activity-row button").count() == 7 * 24


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=CHROMIUM)
    page = browser.new_page(reduced_motion="reduce")
    errors, external = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "request",
        lambda request: external.append(request.url)
        if urlsplit(request.url).netloc != urlsplit(BASE_URL).netloc
        else None,
    )
    check_layout(page, 1440)
    radar = page.get_by_role("region", name="Radar Akun")
    expect(radar.locator("tbody tr")).to_have_count(5)
    radar.get_by_label("Filter status").select_option("PENDING")
    expect(radar.locator("tbody tr")).to_have_count(1)
    expect(radar.get_by_role("rowheader", name="TT TikTok")).to_be_visible()
    radar.get_by_label("Filter status").select_option("ALL")
    radar.get_by_role("button", name="Kemiripan").click()
    expect(radar.locator("tbody tr").first).to_contain_text("Reddit")
    page.get_by_role("button", name="Sel, 20.00 WIB, 10 posting").click()
    expect(page.locator(".heat-footer")).to_contain_text("Sel 20.00 WIB · 10 posting")
    page.get_by_role("button", name="Desain", exact=True).click()
    expect(page.get_by_role("button", name="Desain", exact=True)).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Buka pratinjau").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_text("Akun terverifikasi")).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    check_layout(page, 390)
    assert not errors, errors
    assert not external, external
    browser.close()
    print("PASS: 5 fitur, interaksi demo, layout desktop/ponsel, tanpa request eksternal")
