"""A recommended patent must precede downstream evidence/route tools in the real DOM."""
import pytest
from playwright.sync_api import expect

from test_patent_smart_browser import install
from test_patent_browser import patent, result as page_result


pytestmark = pytest.mark.browser


@pytest.mark.parametrize('width', [1440, 390])
def test_matching_patent_identity_and_score_follow_snapshot_before_downstream_tools(page, app_server, width):
    """Catches tool panels pushing a nonempty recommended list far below the summary."""
    with app_server(key=False, view=None) as (url, _):
        calls = install(page)
        page.set_viewport_size({'width': width, 'height': 900})
        page.goto(url + '/#patents')
        page.locator('#patent-smart-need').fill('降低汽车气动阻力')
        page.get_by_label('专利匹配需求', exact=True).fill('汽车下压力与气动设计')
        page.get_by_label('专利查询词 1', exact=True).fill('下压力')
        page.get_by_role('button', name='多路检索并排序', exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        expect(page.locator('#patent-smart-summary')).to_contain_text('推荐 1 条')
        card = page.locator('#patent-smart-list .patent-smart-card')
        expect(card).to_have_count(1)
        summary = card.locator(':scope > .result-disclosure > summary')
        expect(summary).to_be_visible()
        expect(summary).to_contain_text('汽车下压力设计 1')
        expect(summary).to_contain_text('展示分 0.7616')
        expect(summary).to_contain_text('公开号：CN100000000A')

        snapshot = page.locator('#patent-smart-snapshot').locator('..')
        positions = page.evaluate('''() => {
          const card = document.querySelector('#patent-smart-list .patent-smart-card');
          const snapshot = document.querySelector('#patent-smart-snapshot').parentElement;
          return {
            snapshotBottom: snapshot.getBoundingClientRect().bottom,
            cardTop: card.getBoundingClientRect().top,
            cardBottom: card.getBoundingClientRect().bottom,
            downstream: ['multi-patent-panel','candidate-routes-panel','industry-brief-panel']
              .map(id => document.getElementById(id).getBoundingClientRect().top)
          };
        }''')
        assert positions['snapshotBottom'] < positions['cardTop']
        assert positions['cardTop'] - positions['snapshotBottom'] < 350
        assert all(positions['cardBottom'] <= y for y in positions['downstream']), (
            'A matching patent must be readable before evidence comparison, routes or brief tools', positions)
        expect(snapshot).to_be_visible()

        # Moving real panels must preserve the existing card actions, without eager calls.
        assert calls['fulltext'] == []
        summary.click()
        card.get_by_role('button', name='读取中文全文', exact=True).click()
        expect(card.locator('.patent-fulltext')).to_be_visible()
        assert len(calls['fulltext']) == 1
        assert page.locator('#multi-patent-panel').count() == 1
        assert page.locator('#candidate-routes-panel').count() == 1
        assert page.locator('#industry-brief-panel').count() == 1
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')


@pytest.mark.parametrize('kind', ['all_low', 'unscored'])
@pytest.mark.parametrize('width', [1440, 390])
def test_empty_recommendations_offer_actual_candidates_and_open_the_populated_group(page, app_server, kind, width):
    """Catches nonempty low-score or unscored results being mistaken for no patents."""
    with app_server(key=False, view=None) as (url, _):
        calls = install(page, all_low=True)

        def search(route):
            body = route.request.post_data_json
            calls['search'].append(body)
            offset, count = (0, 10) if body['query'] == '工业网络' else (10, 4)
            items = [patent(i, publication_number=f'CN{100000000 + offset + i}A',
                            title=f'工业网络冗余结构 {offset + i + 1}',
                            abstract='' if kind == 'unscored' else '双链路冗余结构摘要') for i in range(count)]
            data = page_result(body, items)
            data.update(reported_total=count, reported_pages=1, upstream_count=count, has_next=False)
            route.fulfill(json=data)

        page.route('**/api/patents/search', search)
        page.set_viewport_size({'width': width, 'height': 900})
        page.goto(url + '/#patents')
        page.locator('#patent-smart-need').fill('工业网络通信故障恢复')
        page.get_by_label('专利匹配需求', exact=True).fill('industrial Ethernet redundancy')
        page.get_by_label('专利查询词 1', exact=True).fill('工业网络')
        page.get_by_label('专利查询词 2', exact=True).fill('链路冗余')
        page.get_by_role('button', name='多路检索并排序', exact=True).click()
        expect(page.locator('#patent-smart-status')).to_contain_text('完成')
        expect(page.locator('#patent-smart-summary')).to_contain_text('去重候选 14 条')
        expect(page.locator('#patent-smart-summary')).to_contain_text('推荐 0 条')
        entry = page.get_by_role('button', name='查看已有候选与分数', exact=True)
        expect(entry).to_be_visible()
        notice = entry.locator('..')
        expect(notice).to_contain_text('已有 14 条候选')
        if kind == 'all_low':
            expect(page.locator('#patent-smart-below')).not_to_have_attribute('open', '')
        entry.click()
        group = page.locator('#patent-smart-below' if kind == 'all_low' else '#patent-smart-unscored')
        if kind == 'all_low':
            expect(group).to_have_attribute('open', '')
        card = group.locator('.patent-smart-card').first
        visible_summary = card.locator(':scope > .result-disclosure > summary')
        expect(visible_summary).to_be_visible()
        expect(visible_summary).to_be_in_viewport()
        expect(card).to_contain_text('工业网络冗余结构 1')
        expect(visible_summary).to_contain_text('展示分 -0.9051' if kind == 'all_low' else '缺少可用摘要')
        positions = page.evaluate('''selector => {
          const card = document.querySelector(selector + ' .patent-smart-card');
          return {cardBottom:card.getBoundingClientRect().bottom,
            downstream:['multi-patent-panel','candidate-routes-panel','industry-brief-panel']
              .map(id=>document.getElementById(id).getBoundingClientRect().top)};
        }''', '#patent-smart-below' if kind == 'all_low' else '#patent-smart-unscored')
        assert all(positions['cardBottom'] <= y for y in positions['downstream'])
        assert calls['fulltext'] == []
        if kind == 'unscored':
            assert calls['rank'] == []
        assert page.locator('#patent-smart-list .patent-smart-card').count() == 0
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
