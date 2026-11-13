"""Production workbench navigation, without network or model calls."""
import json
from pathlib import Path

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
FIXTURE = json.loads((Path(__file__).parent / 'fixtures/technical-workspace-synthetic.json').read_text(encoding='utf-8'))


def test_inflight_mock_generation_survives_step_changes_without_unlocking_or_duplicate_calls(page, app_server):
    with app_server(key=True, delay=1, view=None) as (url, calls):
        page.goto(url)
        go(page, 'demand')
        page.get_by_label('原始需求描述', exact=True).fill('降低设备噪声至低于60分贝。')
        page.get_by_role('button', name='AI 整理需求', exact=True).click()
        expect(page.locator('#generate')).to_have_attribute('aria-busy', 'true')
        go(page, 'search')
        expect(page.locator('#search-query')).to_be_disabled()
        go(page, 'demand')
        expect(page.locator('#problem')).to_have_value('降低设备噪声')
        expect(page.locator('#generate')).to_have_attribute('aria-busy', 'false')
        assert len(calls) == 1


def go(page, target):
    page.locator(f'a[data-workbench-page="{target}"]').click()


def test_default_entry_is_overview_and_navigation_keeps_unsaved_demand_and_business_state(page, app_server):
    with app_server(key=False, view=None) as (url, calls):
        posts = []
        page.on('request', lambda request: posts.append(request.url) if request.method == 'POST' else None)
        page.goto(url)
        expect(page.locator('[data-workbench-view="overview"]')).to_be_visible()
        expect(page.get_by_label('技术问题', exact=True)).not_to_be_visible()
        expect(page.locator('a[data-workbench-page="overview"]')).to_have_attribute('aria-current', 'page')
        go(page, 'demand')
        page.get_by_label('技术问题', exact=True).fill('保持跨页输入：海水设备耐腐蚀')
        page.get_by_label('原始需求描述', exact=True).fill('已有原始输入，尚未运行模型。')
        expect(page.locator('#replace-confirm')).not_to_be_visible()
        go(page, 'search')
        expect(page.locator('[data-workbench-source="paper"]')).to_be_visible()
        expect(page.locator('[data-workbench-source="patent"]')).not_to_be_visible()
        page.locator('[data-workbench-search="patent"]').click()
        expect(page.locator('[data-workbench-source="patent"]')).to_be_visible()
        page.locator('[data-workbench-search="paper"]').click()
        expect(page.locator('[data-workbench-source="paper"]')).to_be_visible()
        go(page, 'analysis')
        go(page, 'brief')
        go(page, 'demand')
        expect(page.get_by_label('技术问题', exact=True)).to_have_value('保持跨页输入：海水设备耐腐蚀')
        expect(page.get_by_label('原始需求描述', exact=True)).to_have_value('已有原始输入，尚未运行模型。')
        expect(page.locator('#replace-confirm')).not_to_be_visible()
        expect(page.locator('#generate')).to_be_disabled()
        assert not posts and not calls


def test_source_selection_opens_analysis_and_rebuilt_technical_parts_keep_current_page(page, app_server):
    with app_server(key=False, view=None) as (url, calls):
        page.goto(url)
        go(page, 'brief')
        source = {key: value for key, value in FIXTURE['analyses'][0]['source_snapshot'].items() if key != 'source_hash'}
        page.evaluate('source => document.dispatchEvent(new CustomEvent("technical-source-selected", {detail: source}))', source)
        expect(page.locator('a[data-workbench-page="analysis"]')).to_have_attribute('aria-current', 'page')
        expect(page.locator('[data-workbench-part="analysis"]').first).to_be_visible()
        for part in page.locator('[data-workbench-part="brief"]').all():
            expect(part).not_to_be_visible()
        page.locator('#technical-workspace-panel').get_by_role('button', name='添加人工条件', exact=True).click()
        for part in page.locator('[data-workbench-part="brief"]').all():
            expect(part).not_to_be_visible()
        go(page, 'brief')
        expect(page.locator('[data-workbench-part="brief"]').first).to_be_visible()
        for part in page.locator('[data-workbench-part="analysis"]').all():
            expect(part).not_to_be_visible()
        assert not calls


def test_explicit_continuous_mode_keeps_all_owned_parts_after_source_selection(page, app_server):
    with app_server(key=False) as (url, calls):
        page.goto(url)
        source = {key: value for key, value in FIXTURE['analyses'][0]['source_snapshot'].items() if key != 'source_hash'}
        page.evaluate('source => document.dispatchEvent(new CustomEvent("technical-source-selected", {detail: source}))', source)
        expect(page.locator('a[data-workbench-page="all"]')).to_have_attribute('aria-current', 'page')
        expect(page.get_by_label('技术问题', exact=True)).to_be_visible()
        expect(page.locator('[data-workbench-source="paper"]')).to_be_visible()
        expect(page.locator('[data-workbench-source="patent"]')).to_be_visible()
        for part in page.locator('[data-workbench-part]').all():
            expect(part).to_be_visible()
        assert not calls


def test_legacy_deep_links_reveal_and_scroll_the_correct_source_and_public_all_mode(page, app_server):
    with app_server(key=False, view=None) as (url, calls):
        page.goto(url + '/#patent-smart-heading')
        expect(page.locator('#patent-smart-heading')).to_be_visible()
        expect(page.locator('[data-workbench-source="paper"]')).not_to_be_visible()
        expect(page.locator('a[data-workbench-page="search"]')).to_have_attribute('aria-current', 'page')
        page.wait_for_function('document.querySelector("#patent-smart-heading").getBoundingClientRect().top < innerHeight')
        page.evaluate('location.hash = "candidate-routes-panel"')
        expect(page.locator('[data-workbench-source="patent"]')).to_be_visible()
        page.evaluate('location.hash = "recommended-heading"')
        expect(page.locator('[data-workbench-source="paper"]')).to_be_visible()
        go(page, 'all')
        expect(page.locator('[data-workbench-source="paper"]')).to_be_visible()
        expect(page.locator('[data-workbench-source="patent"]')).to_be_visible()
        expect(page.get_by_label('技术问题', exact=True)).to_be_visible()
        expect(page.locator('#retrieval-results')).not_to_be_visible()
        expect(page.locator('#patent-smart-results')).not_to_be_visible()
        assert not calls


def test_summary_uses_actual_problem_text_and_long_untrusted_input_stays_literal(page, app_server):
    with app_server(key=False, view=None) as (url, calls):
        page.goto(url)
        go(page, 'demand')
        value = '<img src=x onerror="window.workbenchInjected=true">' + '长技术条件' * 100
        page.get_by_label('技术问题', exact=True).fill(value)
        go(page, 'overview')
        expect(page.locator('[data-workbench-summary="problem"]')).to_have_text(value)
        expect(page.locator('[data-workbench-summary="materialCount"]')).to_have_text('0')
        assert page.locator('[data-workbench-summary="problem"] img').count() == 0
        assert page.evaluate('window.workbenchInjected === undefined')
        assert not calls


def test_narrow_menu_is_keyboard_operable_and_long_content_does_not_overflow(page, app_server):
    with app_server(key=False, view=None) as (url, calls):
        page.set_viewport_size({'width': 390, 'height': 844})
        page.goto(url)
        toggle = page.locator('#workbench-menu-toggle')
        toggle.click()
        expect(toggle).to_have_attribute('aria-expanded', 'true')
        expect(page.locator('#workbench-menu-backdrop')).to_be_visible()
        page.keyboard.press('Escape')
        expect(toggle).to_have_attribute('aria-expanded', 'false')
        page.keyboard.press('Shift+Tab')
        expect(page.locator('.workbench-skip')).to_be_focused()
        page.keyboard.press('Tab')
        expect(toggle).to_be_focused()
        toggle.press('Enter')
        go(page, 'demand')
        expect(toggle).to_have_attribute('aria-expanded', 'false')
        expect(page.locator('#workbench-main')).to_be_focused()
        page.get_by_label('技术问题', exact=True).fill('https://example.invalid/' + 'x' * 550)
        toggle.click()
        go(page, 'overview')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert not calls


def test_step_navigation_starts_at_top_but_business_refresh_preserves_scroll(page, app_server):
    with app_server(key=False, view=None) as (url, calls):
        page.set_viewport_size({'width': 1200, 'height': 600})
        page.goto(url)
        go(page, 'search')
        page.evaluate('scrollTo(0, document.documentElement.scrollHeight)')
        page.wait_for_function('scrollY > 200')
        go(page, 'overview')
        page.wait_for_function('scrollY === 0')
        page.evaluate('scrollTo(0, 150)')
        page.wait_for_function('scrollY === 150')
        page.evaluate('document.dispatchEvent(new Event("workbench-state-updated"))')
        assert page.evaluate('scrollY') == 150
        assert not calls


def test_keyboard_skip_link_focuses_current_main_without_changing_the_step(page, app_server):
    with app_server(key=False, view=None) as (url, calls):
        page.goto(url)
        go(page, 'demand')
        page.locator('.workbench-skip').focus()
        page.locator('.workbench-skip').press('Enter')
        expect(page.get_by_label('技术问题', exact=True)).to_be_visible()
        expect(page.locator('#workbench-main')).to_be_focused()
        assert page.evaluate('location.hash') == '#demand'
        assert not calls
