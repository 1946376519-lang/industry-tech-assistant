"""Patent result disclosure behavior against synthetic HTTP fixtures."""
from pathlib import Path
import pytest
from playwright.sync_api import expect

from test_patent_browser import install_routes, patent, result
from test_patent_smart_browser import install as install_smart, make_plan

pytestmark = pytest.mark.browser


@pytest.mark.parametrize('kind', ['basic', 'smart'])
def test_patent_cards_expand_locally_and_keep_the_selected_card_open_after_fulltext(page, app_server, kind):
    """Catches eager detail/API work and lost disclosure state during card replacement."""
    with app_server(key=False) as (url, _):
        calls = install_routes(page) if kind == 'basic' else install_smart(page)
        if kind == 'smart':
            def two_candidates(route):
                body = route.request.post_data_json
                calls['search'].append(body)
                route.fulfill(json=result(body, [patent(0), patent(1)]))
            page.route('**/api/patents/search', two_candidates)
        page.goto(url)
        if kind == 'basic':
            page.locator('#patent-query').fill('电机散热')
            page.locator('#search-patents').click()
            host = page.locator('#patent-list')
            expect(host.locator('.patent-card')).to_have_count(10)
        else:
            make_plan(page)
            page.get_by_role('button', name='多路检索并排序', exact=True).click()
            host = page.locator('#patent-smart-list')
            expect(page.locator('#patent-smart-status')).to_contain_text('完成')
            expect(host.locator('.patent-card')).to_have_count(2)

        cards = host.locator('.patent-card')
        first, second = cards.nth(0), cards.nth(1)
        outer = first.locator(':scope > details.result-disclosure')
        expect(outer).to_have_count(1)
        assert host.locator('details.result-disclosure').evaluate_all('(items) => items.every(item => !item.open)')
        summary = outer.locator(':scope > summary')
        expect(summary).to_be_visible()
        expect(summary).to_contain_text('公开号：CN100000000A')
        expect(summary.locator('h4')).to_be_visible()
        load = first.get_by_role('button', name='读取中文全文', exact=True)
        expect(load).to_be_hidden()
        qa=Path(__file__).resolve().parents[1]/'outputs/result-collapse-2026-10-24'
        qa.mkdir(parents=True,exist_ok=True)
        host.screenshot(path=str(qa/f'{kind}-patents-collapsed.png'))
        before = {key: len(value) for key, value in calls.items()}

        summary.focus()
        summary.press('Enter')
        expect(outer).to_have_attribute('open', '')
        expect(load).to_be_visible()
        summary.press('Space')
        expect(outer).not_to_have_attribute('open', '')
        summary.click()
        expect(load).to_be_visible()
        assert {key: len(value) for key, value in calls.items()} == before

        load.click()
        expect(first.locator('.patent-fulltext')).to_be_visible()
        assert len(calls['fulltext']) == 1
        expect(first.locator(':scope > details.result-disclosure')).to_have_attribute('open', '')
        expect(second.locator(':scope > details.result-disclosure')).not_to_have_attribute('open', '')
        expect(second.get_by_role('button', name='读取中文全文', exact=True)).to_be_hidden()

        if kind == 'basic':
            page.locator('#patent-next').click()
            expect(page.locator('#patent-page-status')).to_contain_text('第 2 页')
            expect(host.locator('.result-disclosure[open]')).to_have_count(0)
            page.locator('#patent-prev').click()
            expect(page.locator('#patent-page-status')).to_contain_text('第 1 页')
        else:
            page.locator('#patent-smart-more').click()
            expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        expect(first.locator(':scope > details.result-disclosure')).to_have_attribute('open', '')
        expect(second.locator(':scope > details.result-disclosure')).not_to_have_attribute('open', '')
        assert len(calls['fulltext']) == 1

        # Reusing the same publication keys in a new search starts a new view.
        if kind == 'basic':
            page.locator('#search-patents').click()
            expect(page.locator('#patent-status')).to_contain_text('已接收第 1 页')
        else:
            page.get_by_role('button', name='多路检索并排序', exact=True).click()
            expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        expect(first.locator(':scope > details.result-disclosure')).not_to_have_attribute('open', '')
        assert len(calls['fulltext']) == 1
