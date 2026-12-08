"""Smoke test the built dashboard and demo consent flow in Chromium."""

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


def check_consent(page):
    page.get_by_role("link", name="Subjek & consent").click()
    workspace = page.get_by_role("region", name="Subjek & consent")
    expect(workspace.get_by_text("[DEMO]", exact=True)).to_be_visible()
    workspace.get_by_role("button", name="Masuk mode demo").click()
    workspace.get_by_role("button", name="Simpan subjek").click()
    expect(workspace.get_by_label("Nama lengkap")).to_have_attribute("aria-invalid", "true")
    expect(workspace.get_by_label("Email subjek")).to_have_attribute("aria-invalid", "true")
    workspace.get_by_label("Nama lengkap").fill("Subjek Rekaan")
    workspace.get_by_label("Email subjek").fill("rekaan@example.invalid")
    workspace.get_by_label("Handle (opsional)").fill("@rekaan")
    workspace.get_by_role("button", name="Simpan subjek").click()
    expect(workspace.get_by_text("Menunggu persetujuan", exact=True)).to_be_visible()
    workspace.get_by_role("button", name="Minta persetujuan").click()
    workspace.get_by_role("link", name="Buka halaman persetujuan demo").click()
    expect(page.get_by_role("heading", name="Persetujuan subjek")).to_be_visible()
    checkbox = page.get_by_role("checkbox", name="Saya sudah membaca")
    avatar = page.get_by_role("checkbox", name="Opsional:")
    expect(checkbox).not_to_be_checked()
    expect(avatar).not_to_be_checked()
    confirm = page.get_by_role("button", name="Konfirmasi persetujuan")
    expect(confirm).to_be_disabled()
    checkbox.check()
    avatar.check()
    confirm.click()
    expect(page.get_by_role("status")).to_have_text("Persetujuan aktif")
    withdrawal = page.get_by_role("link", name="Simpan tautan untuk menarik persetujuan")
    href = withdrawal.get_attribute("href")
    page.get_by_role("link", name="Kembali ke workspace").click()
    expect(workspace.get_by_text("Persetujuan aktif", exact=True)).to_be_visible()
    workspace.get_by_role("button", name="Buka Radar Akun").click()
    radar = page.get_by_role("region", name="Radar Akun")
    find = radar.get_by_role("button", name="Cari kandidat akun")
    find.click()
    expect(radar.get_by_role("status")).to_contain_text("Pemindaian selesai", timeout=15_000)
    expect(radar.get_by_role("rowheader", name="GitHub", exact=True).first).to_be_visible()
    expect(radar.get_by_role("rowheader", name="Gravatar", exact=True)).to_be_visible()
    expect(radar.get_by_text("Menunggu", exact=True).first).to_be_visible()
    count = radar.locator("tbody tr").count()
    find.click()
    expect(radar.get_by_role("status")).to_contain_text("Pemindaian selesai", timeout=15_000)
    expect(radar.locator("tbody tr")).to_have_count(count)
    expect(radar.get_by_role("link")).to_have_count(0)
    assert href
    page.goto(href)
    page.get_by_role("button", name="Minta tautan penarikan").click()
    page.get_by_role("link", name="Buka halaman penarikan demo").click()
    page.get_by_role("button", name="Tarik persetujuan", exact=True).click()
    expect(page.get_by_role("status")).to_have_text("Persetujuan ditarik")
    page.get_by_role("link", name="Kembali ke workspace").click()
    expect(workspace.get_by_text("Persetujuan ditarik", exact=True)).to_be_visible()
    expect(workspace.get_by_role("button", name="Buka Radar Akun")).to_have_count(0)
    workspace.get_by_role("button", name="Keluar").click()
    expect(workspace.get_by_role("button", name="Masuk mode demo")).to_be_visible()
    expect(workspace.get_by_text("Subjek Rekaan")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")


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
    check_consent(page)
    assert not errors, errors
    assert not external, external
    browser.close()
    print("PASS: dashboard desktop/ponsel, validasi, consent, Radar Akun, scan ulang, penarikan, logout, tanpa request eksternal")
