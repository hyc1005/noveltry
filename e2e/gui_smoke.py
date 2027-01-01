from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

from novel_engine.project import Project


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    book = Path.home() / "AppData" / "Local" / "Temp" / "noveltry-e2e"
    if book.exists():
        shutil.rmtree(book)
    book.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=book, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=book, check=True)
    subprocess.run(["git", "config", "user.name", "Noveltry E2E"], cwd=book, check=True)
    Project.init(book, "E2E 测试小说")

    env = dict(os.environ)
    env["NOVEL_FAKE"] = "1"
    server = subprocess.Popen(
        [sys.executable, "-m", "novel_engine", "--root", str(book), "gui", "--no-open", "--port", "8777"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(base_url="http://127.0.0.1:8777", timeout=1.0) as client:
            for _ in range(100):
                try:
                    if client.get("/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("GUI server did not start")

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto("http://127.0.0.1:8777", wait_until="networkidle")
            page.get_by_text("E2E 测试小说", exact=True).wait_for()
            page.locator("#command-trigger").click()
            page.locator("#command-search").fill("审计")
            assert page.locator("[data-command='chapter.audit']").is_visible()
            page.keyboard.press("Escape")
            page.locator("#agent-input").fill("帮我生成第1章并给出审计结果，不要提交")
            page.locator("#agent-form button[type='submit']").click()
            page.get_by_text("chapter.deslop：agent.action.completed", exact=True).first.wait_for(timeout=30000)
            page.get_by_role("button", name="章节创作", exact=True).click()
            page.get_by_role("button", name="接受初稿", exact=True).click()
            page.get_by_role("button", name="确认执行", exact=True).click()
            page.get_by_role("button", name="提交本章", exact=True).click()
            page.get_by_role("button", name="确认执行", exact=True).click()
            page.get_by_text("1 章", exact=True).wait_for(timeout=30000)
            assert (book / "chapters" / "0001.md").exists()
            assert not errors, errors
            browser.close()
        print("GUI E2E passed")
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    main()
