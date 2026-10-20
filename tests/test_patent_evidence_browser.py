"""Evidence card user flow; all content and provider responses synthetic."""
import copy
import hashlib
import json

import pytest
from playwright.sync_api import expect

from test_patent_smart_browser import install as install_smart, make_plan

pytestmark=pytest.mark.browser


def install(page, responses):
    calls=install_smart(page)
    calls['evidence']=[]
    source={}

    def fulltext(route):
        body=route.request.post_data_json
        calls['fulltext'].append(body)
        source.update({**body,'provider':'CNIPA重点产业专利信息服务平台',
            'source_url':'https://chinaip.cnipa.gov.cn/chinaip/index.html',
            'retrieved_at':'2026-10-20T12:01:00Z','title':'汽车下压力设计',
            'status':'partial','claims':[{'id':'cl0001','number':'0001','text':'合成权利要求明确记载控制结构。'}],
            'description':[],'missing_sections':['description'],'warnings':['说明书未返回']})
        route.fulfill(json=source)

    def evidence(route):
        body=route.request.post_data_json
        calls['evidence'].append(body)
        variant=responses.pop(0)
        manifest={key:source[key] for key in ('publication_number','title','status','claims','description')}
        digest=hashlib.sha256(json.dumps(manifest,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        assert body['expected_source_hash']==digest
        draft={'technical_points':[{'text':'模型提取的技术思路','citations':[
            {'section':'claims','paragraph_id':'cl0001','quote':'明确记载控制结构'}]}],
            'conditions':[],'limitations':[],
            'relevance':{'level':'unclear','text':'需要结合完整需求人工核对。','citations':[]},
            'open_questions':['实际工况是什么？']}
        if variant=='invalid':
            draft['technical_points'][0]['citations'][0]['quote']='原文不存在的句子'
        elif variant=='new':
            draft['technical_points'][0]['text']='第二版模型技术思路'
        payload={'schema_version':'patent-evidence-card/1.0',
            'publication_number':source['publication_number'],'title':source['title'],
            'model':'deepseek-flash','generated_at':'2026-10-20T12:02:00Z',
            'need_snapshot':body['need_snapshot'],'ranking_query':body['ranking_query'],
            'source_snapshot':dict(source,source_hash=digest),'model_draft':draft,
            'citation_check':{'status':'matched','citation_count':1},
            'usage':{'prompt_tokens':11,'completion_tokens':12,'total_tokens':23},
            'scope_note':'引用文字与位置已核对，内容及适用性待人工核对。'}
        route.fulfill(json=payload)

    page.route('**/api/patents/fulltext',fulltext)
    page.route('**/api/patents/evidence',evidence)
    return calls


def prepare(page):
    make_plan(page)
    page.get_by_role('button',name='多路检索并排序',exact=True).click()
    expect(page.locator('#patent-smart-status')).to_contain_text('完成')
    card=page.locator('#patent-smart-list .patent-smart-card').first
    card.get_by_role('button',name='读取中文全文',exact=True).click()
    expect(card).to_contain_text('说明书未返回')
    return card


def download(card,page):
    with page.expect_download() as event:
        card.get_by_role('button',name='下载证据卡',exact=True).click()
    return json.loads(event.value.path().read_text(encoding='utf-8'))


def test_evidence_card_uses_immutable_need_and_exact_source_quote(page,app_server):
    with app_server(key=False) as (url,_):
        calls=install(page,['valid'])
        page.goto(url)
        card=prepare(page)
        assert calls['evidence']==[]
        page.locator('#patent-smart-need').fill('新需求不应改变旧证据依据')
        card.get_by_role('button',name='生成专利证据卡',exact=True).click()
        expect(card.locator('.patent-evidence-panel')).to_contain_text('模型提取的技术思路')
        card.locator('.patent-evidence-citation summary').filter(has_text='查看原文：权利要求 cl0001').click()
        expect(card.locator('.patent-evidence-panel')).to_contain_text('合成权利要求明确记载控制结构。')
        card.get_by_label('证据卡人工备注',exact=True).fill('需要导师核对工况')
        data=download(card,page)
        assert data['schema_version']=='patent-evidence-card/1.0'
        assert data['run']['need_snapshot']=='下压力 汽车'
        assert data['review_notes']=='需要导师核对工况'
        assert len(calls['evidence'])==1
        assert calls['evidence'][0]['query']=='下压力'
        assert calls['evidence'][0]['position']==0
        assert data['run']['source_snapshot']['status']=='partial'
        for width in (390,1440):
            page.set_viewport_size({'width':width,'height':900})
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')


def test_invalid_regeneration_preserves_original_card_and_human_notes(page,app_server):
    with app_server(key=False) as (url,_):
        install(page,['valid','invalid'])
        page.goto(url)
        card=prepare(page)
        card.get_by_role('button',name='生成专利证据卡',exact=True).click()
        expect(card.locator('.patent-evidence-panel')).to_contain_text('模型提取的技术思路')
        card.get_by_label('证据卡人工备注',exact=True).fill('保留这条人工核对意见')
        before=download(card,page)
        card.get_by_role('button',name='生成专利证据卡',exact=True).click()
        card.get_by_role('button',name='确认重新生成证据卡',exact=True).click()
        expect(card.locator('.patent-evidence-error')).not_to_be_empty()
        after=download(card,page)
        assert after['run']==before['run']
        assert after['review_notes']==before['review_notes']


def test_valid_new_draft_waits_for_adoption_and_retains_old_run_history(page,app_server):
    with app_server(key=False) as (url,_):
        install(page,['valid','new'])
        page.goto(url)
        card=prepare(page)
        card.get_by_role('button',name='生成专利证据卡',exact=True).click()
        expect(card.locator('.patent-evidence-panel')).to_contain_text('模型提取的技术思路')
        old=download(card,page)
        card.get_by_role('button',name='生成专利证据卡',exact=True).click()
        card.get_by_role('button',name='确认重新生成证据卡',exact=True).click()
        expect(card.get_by_role('button',name='采用新证据卡',exact=True)).to_be_visible()
        pending=download(card,page)
        assert pending['run']==old['run']
        card.get_by_role('button',name='采用新证据卡',exact=True).click()
        adopted=download(card,page)
        assert adopted['run']['model_draft']['technical_points'][0]['text']=='第二版模型技术思路'
        assert len(adopted['history'])==1
        assert adopted['history'][0]['run']==old['run']
