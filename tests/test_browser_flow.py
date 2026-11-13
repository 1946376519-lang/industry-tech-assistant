import json

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SOURCE = "降低设备噪声至低于60分贝。"


def download_card(page):
    with page.expect_download() as event:
        page.get_by_role("button", name="下载 JSON", exact=True).click()
    download = event.value
    assert download.suggested_filename.startswith("demand-card-")
    return json.loads(download.path().read_text(encoding="utf-8"))


def test_manual_download_without_key(page, app_server):
    with app_server(key=False) as (url, calls):
        page.goto(url)
        expect(page.get_by_role("button", name="AI 整理需求", exact=True)).to_be_disabled()
        page.get_by_label("技术问题", exact=True).fill("降低设备噪声")
        page.get_by_role("button", name="添加目标", exact=True).click()
        page.get_by_label("目标 1", exact=True).fill("低于60分贝")
        exported = download_card(page)
        assert exported["mode"] == "manual"
        assert exported["model_run"] is None
        assert exported["current_draft"]["goals"][0] == {"text": "低于60分贝", "source_quote": None, "origin": "manual"}
        assert calls == []


def test_ai_confirmation_edit_lock_and_original_snapshot(page, app_server):
    with app_server(delay=1.5) as (url, calls):
        page.goto(url)
        page.get_by_label("技术问题", exact=True).fill("原有技术问题")
        page.get_by_label("原始需求描述", exact=True).fill(SOURCE)
        page.get_by_role("button", name="AI 整理需求", exact=True).click()
        expect(page.get_by_text("整理成功将替换当前需求卡", exact=False)).to_be_visible()
        page.get_by_role("button", name="取消", exact=True).click()
        assert calls == []
        page.get_by_role("button", name="AI 整理需求", exact=True).click()
        page.get_by_role("button", name="确认整理并替换", exact=True).click()
        expect(page.get_by_label("技术问题", exact=True)).to_be_disabled()
        expect(page.get_by_label("原始需求描述", exact=True)).to_be_disabled()
        expect(page.get_by_role("button", name="AI 整理需求", exact=True)).to_be_disabled()
        assert download_card(page)["current_draft"]["problem"] == "原有技术问题"
        expect(page.get_by_label("技术问题", exact=True)).to_have_value("降低设备噪声")
        assert len(calls) == 1
        page.get_by_label("目标 1", exact=True).fill("低于55分贝")
        page.get_by_label("原始需求描述", exact=True).fill("换一个需求描述")
        exported = download_card(page)
        assert exported["input_text"] == "换一个需求描述"
        assert exported["model_run"]["source_text"] == SOURCE
        assert exported["model_run"]["model_draft"]["goals"][0]["text"] == "低于60分贝"
        assert exported["current_draft"]["goals"][0]["origin"] == "manual"
        assert exported["current_draft"]["goals"][0]["source_quote"] is None
        assert exported["edited_by_user"] is True


@pytest.mark.parametrize("behavior", ["error", "invalid"])
def test_failed_generation_preserves_card(page, app_server, behavior):
    with app_server(behavior=behavior) as (url, calls):
        page.goto(url)
        page.get_by_label("技术问题", exact=True).fill("原有技术问题")
        page.get_by_label("原始需求描述", exact=True).fill(SOURCE)
        page.get_by_role("button", name="AI 整理需求", exact=True).click()
        page.get_by_role("button", name="确认整理并替换", exact=True).click()
        expect(page.locator("#generation-status")).to_have_class("status error")
        assert page.get_by_label("技术问题", exact=True).input_value() == "原有技术问题"
        exported = download_card(page)
        assert exported["current_draft"]["problem"] == "原有技术问题"
        assert exported["model_run"] is None
        assert "test-only-key" not in page.locator("body").inner_text()
        assert len(calls) == 1


def test_untrusted_text_is_not_executed(page, app_server):
    text = '<script>window.__executed = true</script><img src=x onerror="window.__executed = true">'
    with app_server(behavior="untrusted") as (url, calls):
        page.goto(url)
        page.get_by_label("原始需求描述", exact=True).fill(text)
        page.get_by_role("button", name="AI 整理需求", exact=True).click()
        expect(page.get_by_label("技术问题", exact=True)).to_have_value("降低设备噪声")
        expect(page.locator(".quote")).to_contain_text(text)
        assert page.get_by_label("目标 1", exact=True).input_value() == text
        assert page.evaluate("window.__executed === true") is False
        assert len(calls) == 1


def test_ai_questions_do_not_claim_manual_authorship(page, app_server):
    with app_server() as (url, calls):
        page.goto(url)
        page.get_by_label("原始需求描述", exact=True).fill(SOURCE)
        page.get_by_role("button", name="AI 整理需求", exact=True).click()
        expect(page.get_by_label("技术问题", exact=True)).to_have_value("降低设备噪声")
        meta = page.locator('[data-field="open_questions"] .entry-meta')
        expect(meta).to_have_text("待确认建议 · 请核对")
        assert "人工填写" not in meta.inner_text()


@pytest.mark.parametrize("text", ["   ", "甲" * 6001], ids=["blank", "too_long"])
def test_invalid_input_never_starts_generation(page, app_server, text):
    with app_server() as (url, calls):
        page.goto(url)
        page.get_by_label("原始需求描述", exact=True).fill(text)
        page.get_by_role("button", name="AI 整理需求", exact=True).click()
        expect(page.locator("#generation-status")).to_have_class("status error")
        assert calls == []


def test_blank_card_cannot_download_and_example_only_fills_description(page, app_server):
    with app_server(key=False) as (url, calls):
        page.goto(url)
        page.get_by_role("button", name="下载 JSON", exact=True).click()
        expect(page.locator("#download-status")).to_contain_text("技术问题")
        page.get_by_role("button", name="填入示例", exact=True).click()
        assert page.get_by_label("原始需求描述", exact=True).input_value()
        assert page.get_by_label("技术问题", exact=True).input_value() == ""
        assert calls == []
