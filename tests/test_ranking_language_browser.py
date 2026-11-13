"""Language diagnostics use frozen score inputs, never rewrite results or call translation."""
import math

import pytest
from playwright.sync_api import expect

from test_retrieval_browser import paper, result, routes, download_search

pytestmark = pytest.mark.browser


@pytest.mark.parametrize('query,title,abstract', [
    ('motor cooling structure optimization', '电机冷却结构优化',
     '通过设计冷却风道与风扇降低工业电机连续运行时的温升。'),
    ('工业电机冷却结构优化', 'Cooling structure optimization for industrial motors',
     'A cooling fan and ventilation ducts reduce the operating temperature of an industrial motor.'),
])
def test_paper_language_warning_uses_saved_query_and_keeps_real_scores(page, app_server, query, title, abstract):
    raw = -1.4189453125
    candidate = paper(1, 'below_threshold', title=title, abstract=abstract,
                      raw_score=raw, score=math.tanh(raw / 2), rerank_rank=1)
    with app_server(key=False) as (url, _):
        calls = routes(page, [result([candidate])])
        page.goto(url)
        page.get_by_label('检索词', exact=True).fill('motor cooling')
        page.get_by_label('本次匹配需求', exact=True).fill(query)
        page.get_by_role('button', name='检索并排序', exact=True).click()
        warning = page.locator('#paper-language-warning')
        expect(warning).to_be_visible()
        expect(warning).to_contain_text('中文')
        expect(warning).to_contain_text('英文')
        # Editing the next input does not relabel already scored records.
        page.get_by_label('本次匹配需求', exact=True).fill(title)
        expect(warning).to_be_visible()
        exported = download_search(page)
        assert exported['ranking_query'] == query
        assert exported['papers'][0]['raw_score'] == raw
        assert exported['papers'][0]['display_group'] == 'below_threshold'
        assert len(calls['search']) == 1
        assert not calls['plans']


def test_paper_same_script_does_not_show_language_warning(page, app_server):
    with app_server(key=False) as (url, _):
        routes(page, [result([paper(1, title='工业电机冷却结构', abstract='改善电机连续运行时的散热。')])])
        page.goto(url)
        page.get_by_label('检索词', exact=True).fill('motor cooling')
        page.get_by_label('本次匹配需求', exact=True).fill('工业电机冷却结构')
        page.get_by_role('button', name='检索并排序', exact=True).click()
        expect(page.locator('#recommended-list .paper-card')).to_have_count(1)
        expect(page.locator('#paper-language-warning')).to_be_hidden()
