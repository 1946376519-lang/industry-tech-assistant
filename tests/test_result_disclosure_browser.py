"""Default closed results keep the existing workflow and do not perform requests."""
from pathlib import Path
import pytest
from playwright.sync_api import expect
from test_retrieval_browser import paper,result,routes,fill_search,download_search

pytestmark=pytest.mark.browser


def test_papers_default_closed_keyboard_sort_more_and_new_search(page,app_server):
    papers=[paper(i) for i in range(1,13)]+[
        paper(13,'supplementary',score=-0.1),
        paper(14,'unscored',score=None,raw_score=None,abstract=None,abstract_status='missing')]
    with app_server(key=False) as (url,_):
        calls=routes(page,[result(papers),{'error':{'code':'upstream_error','message':'模拟数据库失败'}},result(papers)])
        page.goto(url);fill_search(page)
        page.get_by_role('button',name='检索并排序',exact=True).click()
        cards=page.locator('#recommended-list .paper-card')
        expect(cards).to_have_count(10)
        expect(cards.locator(':scope > .result-disclosure:not([open])')).to_have_count(10)
        expect(cards.first.locator('.paper-title')).to_be_visible()
        expect(cards.first.locator('.paper-score')).to_be_visible()
        expect(cards.first.locator('.result-body')).to_be_hidden()
        qa=Path(__file__).resolve().parents[1]/'outputs/result-collapse-2026-10-24'
        qa.mkdir(parents=True,exist_ok=True)
        page.locator('#recommended-section').screenshot(path=str(qa/'papers-collapsed.png'))
        page.locator('#supplementary-section>summary').click()
        expect(page.locator('#supplementary-list .result-body')).to_be_hidden()
        expect(page.locator('#unscored-list .result-body')).to_be_hidden()
        chosen=page.locator('.paper-card[data-paper-id="https://openalex.org/W12"]')
        chosen.locator(':scope > .result-disclosure > summary').focus()
        chosen.locator(':scope > .result-disclosure > summary').press('Enter')
        expect(chosen.locator('.result-body')).to_be_visible()
        expect(chosen.locator('.paper-links')).to_be_visible()
        assert len(calls['search'])==1 and calls['plans']==[]
        page.get_by_label('推荐区顺序',exact=True).select_option('original')
        page.get_by_role('button',name='展开其余推荐',exact=False).click()
        expect(chosen.locator('.result-body')).to_be_visible()
        expect(page.locator('.paper-card[data-paper-id="https://openalex.org/W1"] .result-body')).to_be_hidden()
        assert download_search(page)['papers']==papers
        for width in (390,1440):
            page.set_viewport_size({'width':width,'height':900})
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
        page.get_by_role('button',name='检索并排序',exact=True).click()
        expect(page.locator('#retrieval-status')).to_contain_text('模拟数据库失败')
        page.get_by_label('推荐区顺序',exact=True).select_option('bge')
        expect(chosen.locator('.result-body')).to_be_visible()
        page.get_by_role('button',name='检索并排序',exact=True).click()
        expect(cards.locator(':scope > .result-disclosure[open]')).to_have_count(0)
        assert len(calls['search'])==3


def test_fast_open_then_rerender_keeps_selected_id_not_position(page,app_server):
    with app_server(key=False) as (url,_):
        calls=routes(page,[result([paper(1),paper(2)])])
        page.goto(url);fill_search(page)
        page.get_by_role('button',name='检索并排序',exact=True).click()
        expect(page.locator('#recommended-list .paper-card')).to_have_count(2)
        # Trigger rerender before the asynchronous native toggle event is delivered.
        page.evaluate("""()=>{
          document.querySelector('[data-paper-id="https://openalex.org/W2"]>.result-disclosure').open=true;
          const order=document.querySelector('#recommended-order');order.value='original';order.dispatchEvent(new Event('change'));
        }""")
        expect(page.locator('[data-paper-id="https://openalex.org/W2"] .result-body')).to_be_visible()
        expect(page.locator('[data-paper-id="https://openalex.org/W1"] .result-body')).to_be_hidden()
        assert len(calls['search'])==1
