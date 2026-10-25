import json

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


def paper(rank, group="recommended", **changes):
    item = {"id": f"https://openalex.org/W{rank}", "title": f"论文 {rank}", "year": 2025,
            "authors": ["Researcher"], "venue": "Journal", "doi": f"https://doi.org/10.1234/p{rank}",
            "source_url": f"https://openalex.org/W{rank}", "abstract": f"完整原始摘要 {rank}",
            "abstract_status": "available", "original_rank": rank,
            "raw_score": float(rank), "score": 0.9, "display_group": group,
            "rerank_rank": 13 - rank, "unscored_reason": None, "tokens_before": 600,
            "tokens_after": 512, "truncated": True, "passage_used": "评分采用片段", "input_ids": [1, 2]}
    item.update(changes)
    return item


def result(papers=None, query="fan noise", ranking_query="降低风机噪声"):
    items = papers if papers is not None else [paper(1)]
    return {"provider": "OpenAlex", "retrieved_at": "2026-10-20T01:00:00Z", "query": query,
            "ranking_query": ranking_query, "reported_total": 99, "upstream_count": len(items),
            "invalid_count": 0, "duplicate_count": 0, "papers": items,
            "rerank": {"status": "succeeded" if items else "not_applicable", "reason": None if items else "no_candidates",
                       "metadata": {"model": "BAAI/bge-reranker-v2-m3", "revision": "fixed", "device": "cuda", "dtype": "float16", "max_length": 512, "query_max_tokens": 192, "batch_size": 3, "duration_ms": 25} if items else None},
            "score_transform": "tanh_half_logit_v1",
            "thresholds": {"recommended": {"lower": 0, "upper": 1, "lower_inclusive": True, "upper_inclusive": True}, "supplementary": {"lower": -0.5, "upper": 0, "lower_inclusive": True, "upper_inclusive": False}, "below_threshold": {"lower": -1, "upper": -0.5, "lower_inclusive": True, "upper_inclusive": False}}}


def routes(page, responses):
    calls = {"status": 0, "search": [], "plans": []}

    def status(route):
        calls["status"] += 1
        route.fulfill(json={"status": "unavailable"})

    def search(route):
        body = route.request.post_data_json
        calls["search"].append(body)
        response = responses.pop(0)
        if callable(response):
            response(route)
        elif "error" in response:
            route.fulfill(status=502, json=response)
        else:
            response = dict(response, query=body["query"], ranking_query=body["ranking_query"])
            route.fulfill(json=response)

    page.route("**/api/retrieval-status", status)
    page.route("**/api/papers/search", search)
    return calls


def fill_search(page):
    page.get_by_label("技术问题", exact=True).fill("降低风机噪声")
    page.get_by_label("检索词", exact=True).fill("fan noise")


def download_search(page):
    with page.expect_download() as event:
        page.get_by_role("button", name="下载检索记录", exact=True).click()
    download = event.value
    assert download.suggested_filename.startswith("paper-search-")
    return json.loads(download.path().read_text(encoding="utf-8"))


def test_groups_order_full_export_and_untrusted_text(page, app_server):
    attack = '<img src=x onerror="window.__paper_script=true">'
    papers = [paper(i) for i in range(1, 13)] + [
        paper(13, "supplementary", score=-0.000001, raw_score=-0.000002, title="边界补充"),
        paper(14, "below_threshold", score=-0.50001, raw_score=-1.2, title="低分隐藏论文"),
        paper(15, "unscored", score=None, raw_score=None, rerank_rank=None, abstract=None,
              abstract_status="missing", unscored_reason="missing_abstract", title=attack,
              authors=[attack], source_url="javascript:window.__paper_script=true", doi="javascript:window.__paper_script=true")]
    with app_server(key=False) as (url, _):
        calls = routes(page, [result(papers)])
        page.goto(url)
        fill_search(page)
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#recommended-list .paper-card")).to_have_count(10)
        expect(page.locator("#bge-note")).to_contain_text("本次重排成功")
        expect(page.locator("#recommended-list .paper-title").first).to_have_text("论文 12")
        page.get_by_role("button", name="展开其余推荐", exact=False).click()
        expect(page.locator("#recommended-list .paper-card")).to_have_count(12)
        page.get_by_label("推荐区顺序", exact=True).select_option("original")
        expect(page.locator("#recommended-list .paper-title").first).to_have_text("论文 1")
        assert page.locator("#supplementary-section").get_attribute("open") is None
        page.locator("#supplementary-section > summary").click()
        expect(page.locator("#supplementary-list .paper-title")).to_have_text("边界补充")
        expect(page.locator("#unscored-list .paper-title")).to_have_text(attack)
        assert "低分隐藏论文" not in page.locator("body").inner_text()
        assert page.evaluate("window.__paper_script === true") is False
        assert page.locator('a[href^="javascript:"]').count() == 0
        expect(page.locator("#recommended-list .paper-card").first).to_contain_text("评分仅使用标题与摘要的部分内容")
        assert "raw_score" not in page.locator("#recommended-list .paper-card").first.inner_text()
        page.locator("#recommended-list .paper-card > .result-disclosure > summary").first.click()
        page.locator("#recommended-list .score-details > summary").first.click()
        expect(page.locator("#recommended-list .paper-card").first).to_contain_text("原始模型分")
        exported = download_search(page)
        assert exported["schema_version"] == "paper-search/3.0"
        assert len(exported["papers"]) == 15
        assert exported["papers"][13]["title"] == "低分隐藏论文"
        assert exported["papers"][0]["abstract"] == "完整原始摘要 1"
        assert exported["score_transform"] == "tanh_half_logit_v1"
        assert exported["thresholds"]["supplementary"]["lower"] == -0.5
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert calls["status"] == 1


def test_failed_search_preserves_previous_snapshot_and_zero_results_replace_it(page, app_server):
    with app_server(key=False) as (url, _):
        routes(page, [result(), {"error": {"code": "upstream_error", "message": "数据库暂时不可用"}}, result([])])
        page.goto(url)
        fill_search(page)
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#retrieval-summary")).to_contain_text("1")
        page.get_by_label("技术问题", exact=True).fill("新需求")
        page.get_by_label("检索词", exact=True).fill("new query")
        expect(page.locator("#result-heading")).to_have_text("上次检索结果")
        page.locator("#retrieval-snapshot > summary").click()
        expect(page.locator("#retrieval-snapshot")).to_contain_text("降低风机噪声")
        expect(page.locator("#retrieval-snapshot")).to_contain_text("fan noise")
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#retrieval-status")).to_contain_text("数据库暂时不可用")
        old = download_search(page)
        assert old["query"] == "fan noise"
        assert old["demand_snapshot"]["problem"] == "降低风机噪声"
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#retrieval-summary")).to_contain_text("没有有效候选")
        empty = download_search(page)
        assert empty["papers"] == []
        assert empty["query"] == "new query"
        assert empty["demand_snapshot"]["problem"] == "新需求"


def test_plan_is_explicit_and_failure_preserves_manual_inputs_and_results(page, app_server):
    plans = [{"query": "fan acoustics", "explanation_zh": "围绕风机噪声组织关键词", "terms": [{"zh": "噪声", "en": "noise"}], "model": "deepseek-flash", "generated_at": "2026-10-20T00:00:00Z"}, {"error": {"message": "建议生成失败"}}]
    with app_server() as (url, _):
        calls = routes(page, [result()])

        def plan(route):
            calls["plans"].append(route.request.post_data_json)
            value = plans.pop(0)
            route.fulfill(status=502 if "error" in value else 200, json=value)

        page.route("**/api/search-plans", plan)
        page.goto(url)
        fill_search(page)
        page.get_by_role("button", name="添加待确认事项", exact=True).click()
        page.get_by_label("待确认事项 1", exact=True).fill("不应发送给建议模型")
        page.get_by_role("button", name="生成检索词", exact=True).click()
        expect(page.get_by_label("检索词", exact=True)).to_have_value("fan acoustics")
        expect(page.locator("#search-plan-details")).to_contain_text("围绕风机噪声")
        assert calls["search"] == []
        assert "open_questions" not in calls["plans"][0]
        page.get_by_label("本次匹配需求", exact=True).fill("人工匹配文本")
        page.get_by_label("技术问题", exact=True).fill("改变需求卡")
        expect(page.get_by_label("本次匹配需求", exact=True)).to_have_value("人工匹配文本")
        expect(page.locator("#ranking-review")).to_be_visible()
        expect(page.locator("#plan-review")).to_be_visible()
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#recommended-list .paper-card")).to_have_count(1)
        page.get_by_role("button", name="生成检索词", exact=True).click()
        expect(page.locator("#plan-status")).to_contain_text("建议生成失败")
        expect(page.get_by_label("检索词", exact=True)).to_have_value("fan acoustics")
        expect(page.locator("#recommended-list .paper-card")).to_have_count(1)
        exported = download_search(page)
        assert exported["query_origin"] == "model_assisted"
        assert exported["ranking_query_origin"] == "manual"
        assert exported["original_search_plan"]["query"] == "fan acoustics"


def test_search_locks_related_controls_but_old_downloads_remain_available(page, app_server):
    pending = []
    with app_server() as (url, _):
        routes(page, [result(), lambda route: pending.append(route)])
        page.goto(url)
        fill_search(page)
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#recommended-list .paper-card")).to_have_count(1)
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.get_by_label("技术问题", exact=True)).to_be_disabled()
        expect(page.get_by_label("检索词", exact=True)).to_be_disabled()
        expect(page.get_by_label("本次匹配需求", exact=True)).to_be_disabled()
        expect(page.get_by_role("button", name="AI 整理需求", exact=True)).to_be_disabled()
        expect(page.get_by_role("button", name="生成检索词", exact=True)).to_be_disabled()
        assert len(download_search(page)["papers"]) == 1
        pending[0].fulfill(json=result([]))
        expect(page.get_by_label("技术问题", exact=True)).to_be_enabled()


def test_timeout_releases_controls_and_late_response_cannot_replace_next_result(page, app_server):
    pending = []
    with app_server(key=False) as (url, _):
        routes(page, [lambda route: pending.append(route), result([paper(2)])])
        page.clock.install()
        page.goto(url)
        fill_search(page)
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.get_by_label("检索词", exact=True)).to_be_disabled()
        page.clock.fast_forward(611000)
        expect(page.locator("#retrieval-status")).to_contain_text("超时")
        expect(page.get_by_label("检索词", exact=True)).to_be_enabled()
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#recommended-list .paper-title")).to_have_text("论文 2")
        pending[0].fulfill(json=result([paper(1)]))
        expect(page.locator("#recommended-list .paper-title")).to_have_text("论文 2")


def test_no_recommendations_are_filled_with_negative_scores_and_failed_rerank_stays_unscored(page, app_server):
    negative = result([paper(1, "supplementary", title="补充材料", score=-0.5, raw_score=-1.09),
                       paper(2, "below_threshold", title="隐藏材料", score=-0.6, raw_score=-1.38)])
    failed = result([paper(3, "unscored", title="保留未评分材料", score=None, raw_score=None, rerank_rank=None,
                           truncated=None, tokens_before=None, tokens_after=None, passage_used=None,
                           input_ids=None, unscored_reason="query_too_long")])
    failed["rerank"] = {"status": "failed", "reason": None, "error": {"code": "query_too_long", "message": "匹配需求超过192 tokens，请缩短后主动重试。候选已保留。"}, "metadata": None}
    with app_server(key=False) as (url, _):
        routes(page, [negative, failed])
        page.goto(url)
        fill_search(page)
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#recommended-list .paper-card")).to_have_count(0)
        expect(page.locator("#recommended-list")).to_contain_text("暂无推荐区论文")
        assert "隐藏材料" not in page.locator("body").inner_text()
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#rerank-summary")).to_contain_text("已检索、未重排")
        expect(page.locator("#unscored-list .paper-title")).to_have_text("保留未评分材料")
        assert page.locator(".paper-score").count() == 0
        exported = download_search(page)
        assert exported["rerank"]["metadata"] is None
        assert exported["papers"][0]["raw_score"] is None


def test_long_enterprise_problem_is_preserved_and_long_manual_ranking_requires_shortening(page, app_server):
    with app_server(key=False) as (url, _):
        calls = routes(page, [result()])
        page.goto(url)
        page.get_by_label("技术问题", exact=True).fill("甲" * 601)
        page.get_by_label("检索词", exact=True).fill("noise")
        expect(page.get_by_label("技术问题", exact=True)).to_have_value("甲" * 601)
        expect(page.get_by_label("本次匹配需求", exact=True)).to_have_value("noise")
        page.get_by_label("本次匹配需求", exact=True).fill("甲" * 601)
        expect(page.get_by_label("本次匹配需求", exact=True)).to_have_value("甲" * 601)
        expect(page.locator("#ranking-limit")).to_be_visible()
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#retrieval-status")).to_contain_text("600")
        assert calls["search"] == []
        page.get_by_label("本次匹配需求", exact=True).fill("降低噪声")
        page.get_by_label("检索词", exact=True).fill("甲" * 201)
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#retrieval-status")).to_contain_text("200")
        assert calls["search"] == []


def test_abstract_and_local_failure_reasons_are_explained_in_chinese(page, app_server):
    reasons = [("missing", "来源未提供摘要"), ("empty", "来源摘要为空"),
               ("invalid_index", "摘要索引无法可靠重建"), ("too_large", "摘要超过可处理上限"),
               ("not_ready", "本地 BGE 服务未就绪"), ("busy", "本地 BGE 正在处理其他任务"),
               ("query_too_long", "匹配需求超过模型 token 上限"), ("timeout", "本地重排超时"),
               ("out_of_memory", "本地模型显存不足"), ("inference_failed", "本地模型评分失败"),
               ("invalid_response", "本地重排结果未通过完整性检查"), ("invalid_input", "本地重排输入未通过校验")]
    papers = [paper(index, "unscored", title=f"未评分材料 {index}", score=None, raw_score=None, rerank_rank=None,
                    abstract_status=code if index < 5 else "available", abstract=None if index < 5 else "原始摘要",
                    truncated=None, tokens_before=None, tokens_after=None, passage_used=None,
                    input_ids=None, unscored_reason=code) for index, (code, _) in enumerate(reasons, 1)]
    response = result(papers)
    response["rerank"] = {"status": "failed", "error": {"code": "invalid_response", "message": "评分失败，候选已保留"}, "metadata": None}
    with app_server(key=False) as (url, _):
        routes(page, [response])
        page.goto(url)
        fill_search(page)
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#unscored-list .paper-card")).to_have_count(len(reasons))
        for index, (_, label) in enumerate(reasons):
            expect(page.locator("#unscored-list .paper-card").nth(index)).to_contain_text(f"未评分原因：{label}")


def test_model_metadata_is_collapsed_and_export_keeps_precise_duration(page, app_server):
    response = result()
    revision = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
    response["rerank"]["metadata"].update(revision=revision, duration_ms=570.537499967)
    with app_server(key=False) as (url, _):
        routes(page, [response])
        page.goto(url)
        fill_search(page)
        page.get_by_role("button", name="检索并排序", exact=True).click()
        expect(page.locator("#rerank-summary")).to_have_text("本次 BGE 重排成功。")
        details = page.locator("#rerank-runtime-details")
        expect(details).to_be_visible()
        assert details.get_attribute("open") is None
        assert revision not in page.locator("body").inner_text()
        details.locator("summary").click()
        expect(details).to_contain_text(revision)
        expect(details).to_contain_text("cuda")
        expect(details).to_contain_text("float16")
        expect(details).to_contain_text("570.5 ms")
        expect(details).to_contain_text("512")
        expect(details).to_contain_text("192")
        exported = download_search(page)
        assert exported["rerank"]["metadata"]["duration_ms"] == 570.537499967


def test_standard_doi_links_preserve_one_layer_of_url_encoding(page, app_server):
    dois = ["https://doi.org/10.1234/fan%23noise", "https://doi.org/10.1234/fan%3Fnoise", "https://doi.org/10.1234/fan%25noise"]
    papers = [paper(index, doi=doi) for index, doi in enumerate(dois, 1)] + [paper(4, doi="javascript:window.__unsafe_doi=true")]
    with app_server(key=False) as (url, _):
        routes(page, [result(papers)])
        page.goto(url)
        fill_search(page)
        page.get_by_role("button", name="检索并排序", exact=True).click()
        links = page.locator('#recommended-list a[href^="https://doi.org/"]')
        expect(links).to_have_count(3)
        assert {link.get_attribute("href") for link in links.all()} == set(dois)
        assert page.locator('a[href^="javascript:"]').count() == 0
        assert page.evaluate("window.__unsafe_doi === true") is False
