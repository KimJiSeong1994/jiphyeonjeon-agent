"""Optional local Chromium smoke check with the backend's development Playwright."""

import json
import sys

from playwright.sync_api import sync_playwright


def check() -> None:
    port, sid, token = json.load(sys.stdin)
    origin = f"http://127.0.0.1:{int(port)}"
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(10000)
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith(origin + "/")
                    else route.abort()
                ),
            )
            page.goto(origin + "/health")
            page.evaluate(
                """token => {
                localStorage.setItem("access_token",token);
                localStorage.setItem("username","author");
                localStorage.setItem("user_role","user");
            }""",
                token,
            )
            page.goto(origin + "/mypage?review=" + sid)
            page.get_by_role("tab", name="검증 근거", exact=True).click()
            rows = page.locator(".conv-report table tbody tr")
            rows.first.wait_for()
            assert rows.count() == 3
            assert "2쪽" in rows.first.inner_text() and "Baseline" in rows.first.inner_text()
            assert "반박" in rows.last.inner_text()
            assert "조건부 확인" in rows.first.inner_text()
            assert "데이터셋 local" in rows.first.inner_text()
            assert "예산 8k" in rows.first.inner_text()
            page.goto(origin + "/mypage?library=reviews")
            page.get_by_role("button", name="프로젝트", exact=True).click()
            page.get_by_text("Private pilot", exact=True).click()
            page.locator(".project-overview details > summary").click()
            notes = page.locator(".project-overview").inner_text()
            assert "Compare again" in notes and notes.count("trial-") == 1
            print("PASS: Chromium review evidence, contradiction and persisted project decision")
        finally:
            browser.close()


if __name__ == "__main__":
    check()
