from __future__ import annotations

from tests.a_share_mcp_test_helpers import *  # noqa: F403,F401


class AShareMCPPromptTests(unittest.TestCase):
    def test_build_professional_research_report_wraps_prompt_chaining_chief_text(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()
            step3_output = build_mock_step3_output()
            chief_text = build_mock_step3_report_text()

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                if "基本面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("基本面分析师"), "error_text": ""}
                if "估值/同业分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("估值/同业分析师"), "error_text": ""}
                if "预期差/事件分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("预期差/事件分析师"), "error_text": ""}
                if "交易面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("交易面分析师"), "error_text": ""}
                raise AssertionError("unexpected prompt: {}".format(prompt))

            with patch.object(client, "_build_professional_research_context", return_value=context_payload), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                side_effect=fake_call_finance_llm,
            ), patch(
                "finance.a_share_mcp.runtime.run_chief_report_chain",
                return_value={
                    "step1_input": {"基本面分析师": {"headline": "h1"}},
                    "step1_output": build_mock_step1_output(dominant_direction="mixed"),
                    "step2_input": {"conflict_summary": {"dominant_direction": "mixed"}},
                    "step2_output": build_mock_step2_output(),
                    "step3_input": {"resolution": build_mock_step2_output()},
                    "step3_output": step3_output,
                },
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        self.assertEqual(report["status"], MCP_STATUS_OK)
        self.assertEqual(report["chief_report"]["writer_mode"], "llm")
        self.assertEqual(report["chief_report"]["generation_mode"], "prompt_chaining")
        self.assertEqual(report["chief_report"]["report_text"], chief_text)
        self.assertEqual(report["chief_report"]["report_title"], step3_output["report_title"])
        self.assertEqual(report["chief_report"]["executive_bullets"], step3_output["executive_bullets"])
        self.assertEqual(report["chief_report"]["core_debate"], step3_output["core_debate"])
        self.assertEqual(
            [section["title"] for section in report["chief_report"]["sections"]],
            ["核心结论", "预期差", "盈利分析", "估值定位", "交易结构", "风险与验证点"],
        )
        self.assertIn("盈利收缩、现金流弱化与估值溢价", report["chief_report"]["sections"][0]["body"])
        self.assertIn("利润规模、经营现金流和销量节奏", report["chief_report"]["sections"][-1]["body"])
        self.assertEqual(report["render_payload"]["chief_report_block"]["report_text"], chief_text)
        self.assertEqual(report["render_payload"]["chief_report_block"]["report_title"], step3_output["report_title"])
        self.assertEqual(report["render_payload"]["chief_report_block"]["executive_bullets"], step3_output["executive_bullets"])
        self.assertEqual(report["render_payload"]["chief_report_block"]["core_debate"], step3_output["core_debate"])
        self.assertEqual(report["professional_research_debug"]["chief_chain"]["step1_output"]["dominant_direction"], "mixed")
        self.assertEqual(report["professional_research_debug"]["chief_raw_llm_text"], chief_text)

    def test_build_professional_research_report_falls_back_when_prompt_chaining_chief_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            client = AShareMCPClient(config=build_config_for_tempdir(tempdir))
            context_payload = build_professional_research_context()

            def fake_call_finance_llm(prompt: str) -> dict[str, object]:
                if "基本面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("基本面分析师"), "error_text": ""}
                if "估值/同业分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("估值/同业分析师"), "error_text": ""}
                if "预期差/事件分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("预期差/事件分析师"), "error_text": ""}
                if "交易面分析师" in prompt:
                    return {"success": True, "answer": build_analyst_writer_answer("交易面分析师"), "error_text": ""}
                raise AssertionError("unexpected prompt: {}".format(prompt))

            with patch.object(client, "_build_professional_research_context", return_value=context_payload), patch(
                "finance.a_share_mcp.runtime.call_finance_llm",
                side_effect=fake_call_finance_llm,
            ), patch(
                "finance.a_share_mcp.runtime.run_chief_report_chain",
                side_effect=RuntimeError("drafting failed"),
            ):
                report = client.build_professional_research_report("比亚迪", "002594")

        self.assertEqual(report["status"], MCP_STATUS_PARTIAL)
        self.assertEqual(report["chief_report"]["writer_mode"], "fallback")
        self.assertEqual(report["chief_report"]["generation_mode"], "fallback_template")
        self.assertEqual(
            [section["title"] for section in report["chief_report"]["sections"]],
            ["核心结论", "预期差", "盈利分析", "估值定位", "交易结构", "风险与验证点"],
        )
        self.assertTrue(report["chief_report"]["report_text"].startswith(report["chief_report"]["summary"]))
        self.assertEqual(report["professional_research_debug"]["chief_chain"]["step_name"], "unknown")
        self.assertIn("drafting failed", report["professional_research_debug"]["chief_chain"]["error_text"])

    def test_event_notice_extraction_prompt_uses_active_industry_judgment_rules(self) -> None:
        prompt = _build_event_notice_extraction_prompt(
            "比亚迪:2026年3月产销快报",
            "2026-04-02",
            "月度经营情况",
            "新能源汽车销量300,222辆，同比下降30.01%。",
        )

        self.assertIn("不要求公告里显式写明市场预期", prompt)
        self.assertIn("基于以下行业常识主动判断", prompt)
        self.assertIn("产销快报：同比增速 > 行业增速 → 超预期；同比大幅负增长 → 低于预期", prompt)
        self.assertIn("利润分配：分红率大幅低于往年 → 负面信号；高于往年 → 正面信号", prompt)
        self.assertIn("业绩数据：利润/营收同比负增长且幅度超过10% → 低于预期", prompt)
        self.assertIn("重大融资/增发：视规模和用途判断", prompt)
        self.assertIn("战略性公告（技术发布、市场扩张）：通常为中性偏正面", prompt)
        self.assertIn("如果真的完全无法判断（如纯程序性公告），才输出“无法判断”", prompt)
        self.assertIn("当公告同时包含运营亮点和财务下滑数据时", prompt)
        self.assertIn("expectation_signal 应以财务结果为主要判断依据", prompt)
        self.assertIn("运营亮点作为缓释因素在 key_events 里体现", prompt)
        self.assertIn("不得因运营亮点而将整体判断标注为“超预期”", prompt)

    def test_build_chief_analyst_prompt_stays_compact_for_golden_case(self) -> None:
        context_payload = build_professional_research_context()
        analyst_data_packages = _derive_professional_analyst_data_packages(context_payload)
        analyst_outputs = [
            json.loads(build_analyst_writer_answer("基本面分析师")),
            json.loads(build_analyst_writer_answer("估值/同业分析师")),
            json.loads(build_analyst_writer_answer("预期差/事件分析师")),
            json.loads(build_analyst_writer_answer("交易面分析师")),
        ]

        prompt = _build_chief_analyst_prompt(context_payload, analyst_outputs, analyst_data_packages)

        self.assertLess(len(prompt), 9000)
        self.assertNotIn("body_paragraphs", prompt)
        self.assertNotIn("chief_input_digest", prompt)
        self.assertIn("交易结构必须用真实量价/技术信号判断对主线的支持、削弱或暂未确认", prompt)
        self.assertNotIn("交易结构验证必须用真实量价/技术信号验证主线", prompt)

    def test_expectation_event_analyst_prompt_requires_explicit_unchanged_expectation_judgment_when_no_new_signal(self) -> None:
        context_payload = build_professional_research_context()
        event_package = _derive_professional_analyst_data_packages(context_payload)["预期差/事件分析师"]

        prompt = _build_professional_analyst_prompt("预期差/事件分析师", event_package)

        self.assertIn("若本窗口没有新增预告或重大事件", prompt)
        self.assertIn("预期维持不变", prompt)
        self.assertIn("不得写无法判断", prompt)

    def test_all_analyst_prompts_force_evidence_judgment_conclusion_closure(self) -> None:
        context_payload = build_professional_research_context()
        analyst_packages = _derive_professional_analyst_data_packages(context_payload)

        for analyst_role, data_package in analyst_packages.items():
            prompt = _build_professional_analyst_prompt(analyst_role, data_package)

            self.assertIn('"core_profile_sentence": str', prompt)
            self.assertIn("关键变化 + 经营/估值/预期/交易机制 + 结论", prompt)
            self.assertIn("core_profile_sentence 必须是一句可被总稿直接引用的核心画像句", prompt)
            self.assertIn("关键证据 -> 判断 -> 研究含义/验证边界", prompt)
            self.assertIn("先提炼一个能被总稿直接引用的核心画像", prompt)
            self.assertIn("不要覆盖式摘要、不要平均罗列所有指标", prompt)
            self.assertIn("只放能改变结论权重的硬证据", prompt)
            self.assertIn("会推翻本维度主判断的可观察条件", prompt)

    def test_event_analyst_prompt_uses_weighted_signal_chain_and_validation_rules(self) -> None:
        context_payload = build_professional_research_context()
        event_package = _derive_professional_analyst_data_packages(context_payload)["预期差/事件分析师"]

        prompt = _build_professional_analyst_prompt("预期差/事件分析师", event_package)

        self.assertIn("综合所有公告信号，整体事件信号方向是超预期、符合预期还是低于预期？", prompt)
        self.assertIn("若无明确一致预期基准，只能把它表述为事件信号方向", prompt)
        self.assertIn("哪条公告对经营叙事或预期验证压力最关键？为什么它比其他公告更重要？", prompt)
        self.assertIn("多条信号之间是孤立的还是有内在逻辑链？如果有，请描述信号之间的因果或递进关系。", prompt)
        self.assertIn("若公告或致辞实际提供管理层叙事材料", prompt)
        self.assertIn("负面信号中是否存在对冲因素？这些对冲因素是中长期逻辑还是短期利润修复的依据？", prompt)
        self.assertIn("后续最关键验证窗口是什么？请给出情景A和情景B，以及每个情景下市场将如何重新解读当前信号、对估值产生什么影响。", prompt)
        self.assertIn("资本配置决策（分红/回购）的变化幅度是否与利润变化幅度匹配？如果分红降幅远超利润降幅，额外的差距说明了什么？", prompt)
        self.assertIn("12. 分析深度要求：", prompt)
        self.assertIn("信号加权：不得平等对待所有公告。", prompt)
        self.assertIn("第一优先级：前瞻经营数据（产销快报、业绩预告）", prompt)
        self.assertIn("第二优先级：已实现财务数据（年报、半年报）", prompt)
        self.assertIn("第三优先级：资本配置决策（分红、回购、增发）", prompt)
        self.assertIn("第四优先级：战略性公告（技术发布、市场扩张）", prompt)
        self.assertIn("忽略：程序性公告（担保额度、委托理财、关联交易例行披露）", prompt)
        self.assertIn("逻辑链构建：当多条信号指向同一方向时，必须判断它们之间是否存在因果或递进关系", prompt)
        self.assertIn("叙事分析：只有公告或致辞文本实际提供叙事材料时", prompt)
        self.assertIn("对冲因素：必须单独列出与主要预期差方向相反的信号", prompt)
        self.assertIn("验证窗口：必须指出后续最关键的一个验证事件或数据", prompt)
        self.assertIn("行业通识：只能用于解释原有预期锚或定价叙事", prompt)
        self.assertIn("不得补充行业平均增速、价格战程度、规模效应、成本控制、费用刚性、高端化、产品结构等具体经营归因", prompt)
        self.assertIn("不得把\"数据有限\"或\"需继续跟踪\"作为主结论。", prompt)
        self.assertIn("不得写“低于市场预期/超出市场预期/市场一致预期”", prompt)
        self.assertIn("正面/负面经营信号", prompt)
        self.assertIn("只有公告或致辞文本实际提供叙事材料时", prompt)
        self.assertIn("【示例一：逻辑链构建】", prompt)
        self.assertIn("【示例二：叙事分析】", prompt)
        self.assertIn("【示例三：对冲因素评估】", prompt)
        self.assertIn("【示例四：验证窗口】", prompt)

    def test_event_analyst_prompt_uses_expectation_anchor_and_gap_type_rules(self) -> None:
        context_payload = build_professional_research_context()
        event_package = _derive_professional_analyst_data_packages(context_payload)["预期差/事件分析师"]

        prompt = _build_professional_analyst_prompt("预期差/事件分析师", event_package)

        self.assertIn("打破了哪一个预期锚", event_package["role_objective"])
        self.assertIn(
            "预期差性质是方向差、幅度差、时间点差还是叙事差？为什么？",
            event_package["must_answer"],
        )
        self.assertIn("13. 预期锚与预期差性质规则：", prompt)
        self.assertIn("先判断原有预期锚", prompt)
        self.assertNotIn("市场原本押注的预期锚", prompt)
        self.assertIn("销量增长、利润韧性、现金流质量、股东回报、技术/全球化叙事", prompt)
        self.assertIn("方向差、幅度差、时间点差、叙事差", prompt)
        self.assertIn("如果只有一份公告，也不能写成孤立公告摘要", prompt)
        self.assertIn("收入下滑确认需求压力，利润降幅更深确认盈利弹性恶化，现金流降幅进一步验证利润质量承压", prompt)
        self.assertIn("对冲因素必须区分中长期竞争力与短期盈利修复", prompt)
        self.assertIn("最关键验证窗口必须给出 A/B 情景", prompt)
        self.assertIn("不要写“第一优先级”“第二优先级”“高优先级公告”“最高权重公告”等内部排序标签", prompt)
        self.assertIn("不要把成本费用端压力、成本端、费用端、成本控制、费用刚性、规模效应、行业平均增速、高端化、产品结构变化、资本化政策调整写成事实", prompt)
        self.assertIn("没有管理层叙事材料时，直接省略叙事段，不要写“无法分析叙事重心”", prompt)
        self.assertIn("不要用“基于数据包约束”“数据包未提供”“字段缺失”“请裁决”“建议后续补充”这类工程协作口吻", prompt)
        self.assertIn("不要在风险提示里引入资本化政策调整、产品结构变化等输入未支持的新假设", prompt)
        self.assertIn("JSON 输出所有字段都禁止出现这些词", prompt)
        self.assertIn("JSON 字符串内部不得使用英文双引号", prompt)
        self.assertIn("后续验证窗口必须只选一个具体事件或数据", prompt)
        self.assertIn("这组信号的预期差不在于利润承压这个方向，而在于承压幅度", prompt)
        self.assertIn("出口、高端品牌、技术平台通常只能作为中长期对冲", prompt)

    def test_event_analyst_prompt_forces_signal_selection_and_single_validation_window(self) -> None:
        context_payload = build_professional_research_context()
        event_package = _derive_professional_analyst_data_packages(context_payload)["预期差/事件分析师"]

        prompt = _build_professional_analyst_prompt("预期差/事件分析师", event_package)

        self.assertIn("14. 信号取舍与核心矛盾压缩规则：", prompt)
        self.assertIn("先从所有事件中选择 2-3 个最关键信号", prompt)
        self.assertIn("每个信号只保留一个最能改变预期的核心矛盾", prompt)
        self.assertIn("必须压缩成一句核心矛盾句", prompt)
        self.assertIn("原有叙事仍在", prompt)
        self.assertIn("但", prompt)
        self.assertIn("若只有一份公告，则从公告内部选择 2-3 个指标作为信号", prompt)
        self.assertIn("只选择一个最关键验证窗口", prompt)
        self.assertIn("不要并列写“月度销量快报或半年报”", prompt)
        self.assertIn("第一段写核心矛盾，第二段写传导链，第三段写唯一验证窗口与 A/B 情景", prompt)
        self.assertIn("量的故事仍在继续，但利润和现金兑现能力正在脱锚", prompt)
        self.assertIn("不得编造市场可能预期的具体百分比区间", prompt)
        self.assertIn("没有一致预期基准时，只能用“幅度明显超出原有利润韧性叙事”表达", prompt)
        self.assertIn("不得写“超预期大幅下滑”“远超市场既有共识”", prompt)
        self.assertIn("没有一致预期基准时，标题和正文不得写“大幅低于预期”“市场此前押注”“市场原先押注”“市场仍预期”“早于市场预期”“慢于预期”", prompt)
        self.assertIn("A/B 情景不得编造具体百分比阈值", prompt)
        self.assertIn("风险提示不得新增宏观政策、新能源补贴或政策救市假设", prompt)
        self.assertIn("未提供分红或回购事实时，直接省略资本配置", prompt)
        self.assertIn("不得写“尚未披露”“需后续验证”或假设分红降幅", prompt)
        self.assertIn("不得把价格战、费用前置写成事实归因", prompt)
        self.assertIn("A/B 情景不得写“超过40%以上”“维持50%以上”等伪阈值", prompt)
        self.assertIn("不得写“投资者应重点关注”", prompt)

    def test_trading_analyst_prompt_does_not_force_internal_field_names_into_public_text(self) -> None:
        context_payload = build_professional_research_context()
        trading_package = _derive_professional_analyst_data_packages(context_payload)["交易面分析师"]

        prompt = _build_professional_analyst_prompt("交易面分析师", trading_package)

        self.assertNotIn("signal_snapshot.forecast_count", prompt)
        self.assertIn("不得在公开文本中直接出现 signal_snapshot", prompt)

    def test_trading_analyst_prompt_uses_phase_volume_and_scenario_rules(self) -> None:
        context_payload = build_professional_research_context()
        trading_package = _derive_professional_analyst_data_packages(context_payload)["交易面分析师"]

        prompt = _build_professional_analyst_prompt("交易面分析师", trading_package)

        self.assertIn("根据 price_series 的完整数据（从第一条记录开始），将整个窗口划分为 2-3 个阶段，每个阶段的核心量价特征是什么？", prompt)
        self.assertIn("上涨日均量 vs 下跌日均量各是多少？两者差距说明了什么？剔除极端放量日后结论是否改变？", prompt)
        self.assertIn("当前价格相对 ma20 和 ma60 的位置关系如何？若仅有当前 ma20/ma60，不得推断均线斜率或金叉。", prompt)
        self.assertIn("MACD 和 RSI 的当前读数分别指向什么含义？两者是否一致？", prompt)
        self.assertIn("从价格行为中归纳出当前关键支撑位和阻力位，说明每个价位的来源依据。", prompt)
        self.assertIn("给出情景A（向上突破）和情景B（向下破位）各自的触发条件，包括具体的量价门槛；不得自行补充政策、订单、业绩等非交易触发因素。", prompt)
        self.assertIn("12. 分析深度要求：", prompt)
        self.assertIn("阶段划分：必须将 price_series 按量价行为特征划分为 2-3 个阶段", prompt)
        self.assertIn("量价分析：必须分别计算上涨日和下跌日的平均成交量并对比", prompt)
        self.assertIn("若存在极端放量日（单日成交量超过前一日 2 倍以上）", prompt)
        self.assertIn("关键价位：必须从价格行为中归纳支撑位和阻力位", prompt)
        self.assertIn("情景分析：必须给出两种情景（向上突破/向下破位）", prompt)
        self.assertIn("不得自行补充政策、订单、业绩、催化等非交易触发因素", prompt)
        self.assertIn("量能中枢：必须计算并比较各阶段的日均成交量", prompt)
        self.assertIn("行业通识：均线系统、MACD、RSI 的标准解读可基于技术分析通识补充", prompt)
        self.assertIn("不得把\"方向不明\"或\"需要观察\"作为主结论。", prompt)
        self.assertIn("支持、削弱或暂未确认", prompt)
        self.assertNotIn("交易结构是否验证前述主线？", prompt)
        self.assertIn("禁止写“技术面验证基本面已经成立”", prompt)
        self.assertIn("【示例一：阶段划分与量价分析】", prompt)
        self.assertIn("【示例二：量价背离分析】", prompt)
        self.assertIn("【示例三：情景分析】", prompt)
        self.assertIn("13. 交易画像写作范式：", prompt)
        self.assertIn("headline 和 thesis 必须先给出一个 6-12 字交易画像", prompt)
        self.assertIn("趋势状态 + 量能状态 + 方向状态", prompt)
        self.assertIn("弱反弹、窄震荡", prompt)
        self.assertIn("短期方向选择的临界状态", prompt)
        self.assertIn("正文按固定顺序收束：三阶段价格结构 -> 量能中枢与上涨/下跌日对比 -> 均线和 MACD/RSI -> 关键价位 -> A/B 情景", prompt)
        self.assertIn("交易面分析不是技术指标摘要，而是交易结构复盘", prompt)
        self.assertIn("必须先判断当前属于哪种交易结构，再用阶段、量能、均线、指标和价位证明它", prompt)
        self.assertIn("正文必须围绕一个核心画像展开，不得平均覆盖所有指标", prompt)
        self.assertIn("阶段名称优先使用交易行为语言，例如“放量冲高失败”“缩量探底”“温和反弹与方向犹豫”", prompt)
        self.assertIn("当 price_series 覆盖约 20 个交易日时，默认拆成三个阶段", prompt)
        self.assertIn("除非数据少于 12 个交易日，才允许降为 2 阶段", prompt)
        self.assertIn("每阶段必须包含起止日期、阶段均量、关键高低点、量价结论", prompt)
        self.assertIn("必须回答反弹量能是否恢复到冲高前水平", prompt)
        self.assertIn("同时给出含极端日和剔除极端日后的常态化量能结论", prompt)
        self.assertIn("结论必须写成交易语言", prompt)
        self.assertIn("反弹未吸引增量资金参与", prompt)
        self.assertIn("量能中枢下移，反弹可靠性不足", prompt)
        self.assertIn("MACD 和 RSI 不能只报读数，必须解释它们共同指向的状态", prompt)
        self.assertIn("若 MACD 转负但绝对值很小，写成“弱死叉”", prompt)
        self.assertIn("若 RSI 在 50-60，写成“中性偏暖但无方向确认”", prompt)
        self.assertIn("若二者不一致，必须写“方向悬而未决/弱平衡”", prompt)
        self.assertIn("关键价位必须形成价位图谱", prompt)
        self.assertIn("强阻力、短期阻力、多空分水岭、短期支撑、强支撑", prompt)
        self.assertIn("说明最新收盘价相对多空分水岭和上下关键位的空间", prompt)
        self.assertIn("A/B 情景只能使用量价和技术指标触发", prompt)
        self.assertIn("不得写产销数据、政策催化、业绩不及预期、订单或行业政策作为触发条件", prompt)
        self.assertNotIn("需要新的公开信息被市场确认", prompt)
        self.assertIn("不得把“方向不明”作为结论，必须改写为“方向选择悬而未决，但关键触发条件清晰”", prompt)
        self.assertIn("body_paragraphs 第一段第一句必须先下结构判定", prompt)
        self.assertIn("当前交易结构=具体画像；对前述主线=支持/削弱/暂未确认；核心原因=量价行为", prompt)
        self.assertIn("实际输出要写成自然研报句，不得保留等号占位格式", prompt)
        self.assertIn("缺少均线历史序列时，不得写“均线向上/向下”“金叉形成”“走平趋缓”", prompt)
        self.assertIn("只能写“收盘价高于 ma20/ma60、ma20 高于 ma60，价格位置修复”", prompt)
        self.assertIn("A/B 情景的成交量门槛必须说明来源", prompt)
        self.assertIn("阶段均量、上涨/下跌日均量、常态化量能或剔除极端日后的均量", prompt)
        self.assertIn("price_series.volume 的单位是股；换算成万股必须除以 10000", prompt)
        self.assertIn("60434947 股约为 6043 万股，不得写成 604 万股", prompt)
        self.assertIn("chief_analyst_memo 只能写一条内部裁决提示", prompt)
        self.assertIn("主线关系", prompt)
        self.assertIn("终稿层级", prompt)
        self.assertIn("不得写资金面、行业催化、政策、订单、业绩、加仓、仓位、买入、卖出", prompt)

    def test_trading_output_normalization_keeps_memo_when_it_contains_repairable_advice_terms(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "交易面分析师",
                "headline": "震荡反弹、量能分化、方向悬而未决",
                "thesis": "当前交易结构对进一步上行主线暂未确认。",
                "body_paragraphs": [
                    "当前交易结构呈现三阶段演化，交易结构暂未确认前述主线。",
                    "上涨日量能优势主要由极端放量日贡献，量能中枢下移。",
                ],
                "evidence_items": [
                    "上涨日均量高于下跌日均量。",
                    "MACD弱死叉，RSI中性偏暖。",
                    "强阻力位于105.5元附近。",
                ],
                "risk_notes": ["若跌破101.9元且成交量放大，则反弹结构转弱。"],
                "chief_analyst_memo": "本维度判断交易结构暂未确认方向，量能分化与MACD弱死叉构成制约；建议结合资金面与行业催化再定，目前不宜单独作为加仓依据。",
            },
            "交易面分析师",
        )

        memo = normalized["chief_analyst_memo"]
        self.assertIn("交易结构暂未确认方向", memo)
        self.assertIn("不应单独作为主线证据", memo)
        self.assertNotIn("行业催化", memo)
        self.assertNotIn("加仓", memo)

    def test_fundamental_output_normalization_repairs_catalyst_metaphor_without_fallback(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "基本面分析师",
                "headline": "利润率与现金流同步承压",
                "core_profile_sentence": "净利率下滑与现金流覆盖不足叠加，高杠杆放大ROE收缩风险。",
                "thesis": "净利率收窄和现金流回落同步发生，高杠杆从ROE助推器转为风险放大器。",
                "body_paragraphs": [
                    "净利率下滑削弱利润弹性，经营现金流对净利润覆盖不足，说明账面利润的现金含金量下降。",
                    "高权益乘数放大ROE波动，一旦净利率或现金流继续下滑，高杠杆将从ROE放大器转为亏损的催化剂。",
                ],
                "evidence_items": [
                    "净利率连续收窄。",
                    "经营现金流对净利润覆盖不足。",
                    "权益乘数处于高位。",
                ],
                "risk_notes": ["若后续经营现金流回升并覆盖净利润，则现金流承压判断需要下修。"],
                "chief_analyst_memo": "基本面主线是利润率与现金流同步掉队，高杠杆放大ROE收缩风险。",
            },
            "基本面分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertNotIn("催化", public_text)
        self.assertIn("风险放大器", public_text)
        self.assertTrue(_professional_analyst_output_is_usable("基本面分析师", normalized, {}))

    def test_fundamental_analyst_prompt_prioritizes_core_thesis_rule_12(self) -> None:
        context_payload = build_professional_research_context()
        fundamental_package = _derive_professional_analyst_data_packages(context_payload)["基本面分析师"]

        prompt = _build_professional_analyst_prompt("基本面分析师", fundamental_package)

        self.assertIn("12. 写作范式：主线优先，而不是逐项答题。", prompt)
        self.assertIn("先判断本期最重要的经营画像", prompt)
        self.assertIn("每个维度必须给出一句解释性 punchline", prompt)
        self.assertIn("不要为了覆盖所有字段而稀释判断", prompt)
        self.assertIn("不要把异常阈值、字段校验或内部质检写进公开文本", prompt)

    def test_fundamental_analyst_prompt_uses_deeper_question_set_and_rule_13(self) -> None:
        context_payload = build_professional_research_context()
        fundamental_package = _derive_professional_analyst_data_packages(context_payload)["基本面分析师"]

        prompt = _build_professional_analyst_prompt("基本面分析师", fundamental_package)

        self.assertIn("先提炼一个核心判断，不要平均覆盖所有字段", prompt)
        self.assertIn("把数字翻译成业务语言", prompt)
        self.assertIn("用杜邦分解判断 ROE 的真正发动机", prompt)
        self.assertIn("只抓影响主线的矛盾，不追求覆盖所有小噪声", prompt)
        self.assertIn("没有负债明细时不要断言具体负债结构", prompt)
        self.assertIn("结尾必须给出一句可被总稿引用的经营画像短句", prompt)
        self.assertIn("13. 分析深度要求：", prompt)
        self.assertIn("杜邦分解必须实际执行乘法验证", prompt)
        self.assertIn("每段末尾必须有一句", prompt)
        self.assertIn("重点是解释ROE的主引擎", prompt)
        self.assertIn("不得在只有单期低于 1 时写“持续低于 1”", prompt)
        self.assertIn("risk_notes 必须写成主线失效或需要验证的反证条件", prompt)
        self.assertIn("利润率让步换规模，现金流充沛撑杠杆", prompt)
        self.assertIn("【高质量表达示例】", prompt)
        self.assertIn("14. 数据来源分层规则：", prompt)
        self.assertIn("财务数字、具体比率、趋势方向、公司事实：必须严格来自数据包", prompt)
        self.assertIn("财务含义、经营逻辑、行业背景：允许基于模型训练知识补充", prompt)
        self.assertIn("不得把行业通识包装成公司披露事实", prompt)
        self.assertIn("15. 经营画像压缩规则：", prompt)
        self.assertIn("关键变化 + 经营机制 + 结构后果", prompt)
        self.assertIn("headline 和 thesis 不能只是", prompt)
        self.assertIn("净利率下台阶、现金流掉队，高杠杆从 ROE 放大器转为风险放大器", prompt)
        self.assertIn("每 1 元账面利润只回收 0.70 元现金", prompt)
        self.assertNotIn("对于比亚迪", prompt)

    def test_valuation_analyst_prompt_uses_deeper_question_set_and_depth_rules(self) -> None:
        context_payload = build_professional_research_context()
        valuation_package = _derive_professional_analyst_data_packages(context_payload)["估值/同业分析师"]

        prompt = _build_professional_analyst_prompt("估值/同业分析师", valuation_package)

        self.assertIn("用 latest_pe_ttm、pe_ttm_3y_position、pe_ttm_3y_high、pe_ttm_3y_low、pe_ttm_3y_median", prompt)
        self.assertIn("用 derived_valuation 中系统预先计算的同业 PE/PB 中位数", prompt)
        self.assertIn("对每家同业分别计算 PB/ROE 比值并横向对比", prompt)
        self.assertIn("用 derived_valuation.implied_net_profit_yi 与 profit_reference.latest_net_profit_yi", prompt)
        self.assertIn("若 growth_data 缺失，禁止在公开正文里说“数据包未提供”", prompt)
        self.assertIn("12. 分析深度要求：", prompt)
        self.assertIn("历史估值分位必须引用 briefing 里的 pe_ttm_3y_position、pe_ttm_3y_high、pe_ttm_3y_low、pe_ttm_3y_median 字段", prompt)
        self.assertIn("同业 PE/PB 中位数、相对溢价/折价百分比必须直接使用 derived_valuation 字段", prompt)
        self.assertIn("PB/ROE 比值必须对每家同业逐一计算并列出数字", prompt)
        self.assertIn("市场隐含净利润必须使用 derived_valuation.implied_net_profit_yi", prompt)
        self.assertIn("港股新能源同业估值区间", prompt)
        self.assertIn("【示例段落一】", prompt)
        self.assertIn("【示例段落二】", prompt)
        self.assertIn("【示例段落三】", prompt)
        self.assertIn("13. 数据来源分层规则：", prompt)
        self.assertIn("估值数字、PE/PB/ROE具体数值：必须严格来自数据包，不得自行补充。", prompt)
        self.assertIn("垂直整合型企业账面净资产低估实际资产价值", prompt)
        self.assertIn("必须在正文中明确标注\"基于行业通识\"字样", prompt)
        self.assertIn("同一段内 PE/PB/中位数/溢价口径必须来自同一 data_package", prompt)
        self.assertIn("禁止在公开文本里写 growth_data.net_profit_yoy、roe_avg、数据包未提供", prompt)
        self.assertIn("14. 定价假设压缩规则：", prompt)
        self.assertIn("核心矛盾必须写成“历史低分位是否等于便宜，还是盈利下修后的估值陷阱”", prompt)
        self.assertIn("headline 和 thesis 必须写成“历史定位 + 横向锚定 + 定价假设”", prompt)
        self.assertIn("纵向低分位不等于便宜", prompt)
        self.assertIn("横向仍有溢价", prompt)
        self.assertIn("公开正文不得出现 pe_ttm_3y_position、derived_valuation.implied_net_profit_yi、profit_reference.latest_net_profit_yi", prompt)
        self.assertIn("估值底，还是估值陷阱", prompt)
        self.assertNotIn("PE 29x", prompt)
        self.assertNotIn("PB 4.16x", prompt)
        self.assertNotIn("337.6", prompt)
        self.assertNotIn("-18.82", prompt)
        self.assertNotIn("Wind", prompt)
        self.assertNotIn("口径？", prompt)
        self.assertNotIn("must_answer", prompt)

    def test_valuation_analyst_prompt_omits_missing_implied_profit_fact(self) -> None:
        context_payload = build_professional_research_context()
        valuation_package = _derive_professional_analyst_data_packages(context_payload)["估值/同业分析师"]
        valuation_package["derived_valuation"] = {
            **valuation_package["derived_valuation"],
            "implied_net_profit_yuan": None,
            "implied_net_profit_yi": None,
        }
        valuation_package["profit_reference"] = {
            "latest_period": "",
            "latest_net_profit_yuan": None,
            "latest_net_profit_yi": None,
            "annualized_net_profit_yi": None,
            "annualization_note": "",
        }

        prompt = _build_professional_analyst_prompt("估值/同业分析师", valuation_package)

        self.assertNotIn("PE反推隐含净利润约 未返回", prompt)
        self.assertIn("不要写“数据包未提供”“系统未返回”“字段缺失”", prompt)

    def test_expectation_analyst_output_normalization_removes_prompt_residue_and_unsupported_market_anchor_phrasing(self) -> None:
        normalized = _normalize_professional_analyst_output(
            {
                "analyst_role": "预期差/事件分析师",
                "headline": "利润韧性预期锚被一季报打破",
                "thesis": "利润和现金流承压。",
                "body_paragraphs": [
                    "这组数据打破了市场此前基于销量增长假设备下的利润韧性预期锚。预期差性质并非方向差（收入下滑已被部分预期），而是幅度差。脱锚程度超出市场根据历史表现所作出的惯性判断。",
                    "若半年报利润降幅明显收窄、经营现金流回升，则当前一季报可被重新解读为短期价格战和费用前置的阶段性扰动。",
                ],
                "evidence_items": [],
                "risk_notes": ["若2026年二季度销量进一步下滑，收入降幅扩大将加快乐利润萎缩速度。"],
                "chief_analyst_memo": "后续唯一的验证窗口是半年报，需按A/B情景做方向性预测，不要设定具体阈值。",
            },
            "预期差/事件分析师",
        )

        public_text = json.dumps(normalized, ensure_ascii=False)
        self.assertIn("原有基于销量增长假设的利润韧性叙事", public_text)
        self.assertIn("预期差性质不是单纯方向差，而是幅度差", public_text)
        self.assertIn("原有叙事框架", public_text)
        self.assertIn("短期阶段性扰动", public_text)
        self.assertIn("加剧利润萎缩速度", public_text)
        self.assertIn("A/B 情景应围绕利润降幅与现金流方向展开", public_text)
        self.assertNotIn("市场此前基于", public_text)
        self.assertNotIn("假设备下", public_text)
        self.assertNotIn("收入下滑已被部分预期", public_text)
        self.assertNotIn("市场根据历史表现", public_text)
        self.assertNotIn("价格战", public_text)
        self.assertNotIn("费用前置", public_text)
        self.assertNotIn("加快乐", public_text)
        self.assertNotIn("不要设定具体阈值", public_text)
