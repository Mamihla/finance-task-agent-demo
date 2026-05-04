from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from finance.chief_report_chain import (
    ChiefReportChainError,
    _build_conflict_input,
    _build_conflict_prompt,
    _build_drafting_prompt,
    _build_resolution_prompt,
    _filter_resolution_analyst_outputs,
    _find_unsupported_forward_operating_data_labels,
    _call_kimi_chief_llm,
    generate_chief_report,
    run_chief_report_chain,
)


def build_mock_analyst_outputs() -> dict[str, dict[str, object]]:
    return {
        "基本面分析师": {
            "analyst_role": "基本面分析师",
            "reported_analyst_role": "基本面分析师",
            "headline": "headline-fundamental",
            "core_profile_sentence": "profile-fundamental",
            "thesis": "thesis-fundamental",
            "evidence_items": ["evidence-fundamental"],
            "risk_notes": ["risk-fundamental"],
            "chief_analyst_memo": "memo-fundamental",
            "body_paragraphs": ["body-a", "body-b"],
            "writer_mode": "llm",
            "debug_payload": {"role": "fundamental"},
        },
        "估值/同业分析师": {
            "analyst_role": "估值/同业分析师",
            "reported_analyst_role": "估值/同业分析师",
            "headline": "headline-valuation",
            "core_profile_sentence": "profile-valuation",
            "thesis": "thesis-valuation",
            "evidence_items": ["evidence-valuation"],
            "risk_notes": ["risk-valuation"],
            "chief_analyst_memo": "memo-valuation",
            "body_paragraphs": ["body-a", "body-b"],
            "writer_mode": "llm",
            "debug_payload": {"role": "valuation"},
        },
        "预期差/事件分析师": {
            "analyst_role": "预期差/事件分析师",
            "reported_analyst_role": "预期差/事件分析师",
            "headline": "headline-event",
            "core_profile_sentence": "profile-event",
            "thesis": "thesis-event",
            "evidence_items": ["evidence-event"],
            "risk_notes": ["risk-event"],
            "chief_analyst_memo": "memo-event",
            "body_paragraphs": ["body-a", "body-b"],
            "writer_mode": "llm",
            "debug_payload": {"role": "event"},
        },
        "交易面分析师": {
            "analyst_role": "交易面分析师",
            "reported_analyst_role": "交易面分析师",
            "headline": "headline-trading",
            "core_profile_sentence": "profile-trading",
            "thesis": "thesis-trading",
            "evidence_items": ["evidence-trading"],
            "risk_notes": ["risk-trading"],
            "chief_analyst_memo": "memo-trading",
            "body_paragraphs": ["body-a", "body-b"],
            "writer_mode": "llm",
            "debug_payload": {"role": "trading"},
        },
    }


def build_mock_step3_output() -> dict[str, object]:
    return {
        "report_title": "盈利兑现驱动龙头溢价再定价",
        "final_report_markdown": (
            "# 比亚迪：盈利收缩与验证压力\n\n"
            "## 摘要\n"
            "- 盈利与现金流信号共同转弱，估值溢价需要重新验证。\n"
            "- 交易结构尚未确认基本面反转，后续验证窗口集中在下一期财报。\n\n"
            "## 核心争议\n"
            "多方主张龙头溢价仍有质量支撑；空方主张盈利收缩和现金流弱化已经改变定价基础；"
            "裁决倾向先下修反转权重；验证窗口是下一期利润与经营现金流。\n\n"
            "## 一、核心判断：盈利收缩与验证压力\n"
            "比亚迪当前的关键矛盾不是静态估值是否便宜，而是盈利收缩、现金流弱化与估值溢价能否同时成立。"
            "已实现财务数据显示利润弹性承压，交易结构又没有给出强确认，因此主稿应把反转预期写成待验证假设。\n\n"
            "## 二、预期差：反转假设待验证\n"
            "预期差的关键不在于寻找单点催化，而在于当前估值是否仍隐含利润触底和经营改善。"
            "若后续数据只能证明压力延续，所谓反转预期就会从正向催化变成估值回落的来源。\n\n"
            "## 三、业绩与现金流：盈利质量承压\n"
            "营业表现和现金兑现之间的张力是本轮判断的核心。即使部分比率仍有支撑，若利润规模和经营现金流方向转弱，"
            "高杠杆对 ROE 的放大作用就会从优势变量变成风险变量。\n\n"
            "## 四、估值与同业：溢价仍需兑现\n"
            "估值章节不能只说历史分位偏低，而要同时说明相对同业的溢价和该溢价隐含的利润触底假设。"
            "若后续利润和现金流不能验证触底，当前估值就不是低位修复，而是下行周期中的溢价等待。\n\n"
            "## 五、交易结构：弱反弹尚未确认主线\n"
            "交易结构只能作为验证层，不能替代基本面判断。若反弹缺少量能配合，价格行为更像弱修复而不是趋势反转确认。\n\n"
            "## 六、风险与验证窗口\n"
            "后续最关键的验证点是下一期财报中的利润规模、经营现金流和销量节奏。若三者不能同步改善，"
            "总稿主线应继续偏向盈利承压和估值溢价收缩。"
        ),
        "executive_bullets": [
            "盈利质量与现金兑现同步改善，支撑龙头溢价继续存在。",
            "同业溢价需要后续利润兑现和交易结构共同验证。",
        ],
        "core_debate": (
            "多方主张盈利质量与现金兑现改善可支撑同业溢价，正面证据是收入增速和现金回收同步改善；"
            "空方主张利润规模收缩会削弱兑现基础，反方证据是事件分析师提示利润压力；"
            "裁决倾向采纳盈利质量主线但保留估值验证折扣；"
            "验证窗口是下一期财报的利润规模和经营现金流指标。"
        ),
        "sections": {
            "executive_conclusion": "核心结论第一句。核心结论第二句。",
            "expectation_gap": "预期差第一句。预期差第二句。",
            "earnings_analysis": (
                "盈利质量判断：收入增速与现金兑现同步改善，说明主业盈利仍能支撑核心结论。"
                "机制解释在于费用率稳定和回款节奏改善共同释放利润弹性，但仍需观察后续利润规模是否继续兑现。"
            ),
            "valuation_positioning": (
                "估值校准：当前历史分位处于偏低区间，但相对同业仍保留溢价，说明市场尚未完全放弃龙头兑现假设。"
                "机制上需要用利润增速和现金流质量校准这一溢价，否则估值折价修复只能停留在交易性反弹层面。"
            ),
            "trading_structure": "交易结构第一句。交易结构第二句。",
            "risks_and_validation": "风险与验证点第一句。风险与验证点第二句。风险与验证点第三句。",
        },
        "section_reasoning": {
            "executive_conclusion": {
                "evidence": ["核心证据"],
                "mechanism": "核心证据通过经营质量改善传导到总判断。",
                "judgment": "核心判断过程",
                "impact": "核心判断决定全文主线和后续验证边界。",
                "conclusion": "核心结论",
            },
            "expectation_gap": {
                "evidence": ["预期差证据"],
                "mechanism": "预期差证据通过定价隐含假设传导到预期修正。",
                "judgment": "预期差判断过程",
                "impact": "预期差判断改变估值含义和验证优先级。",
                "conclusion": "预期差结论",
            },
            "earnings_analysis": {
                "evidence": ["盈利证据"],
                "mechanism": "盈利证据通过收入、利润和现金流联动传导到经营质量判断。",
                "judgment": "盈利判断过程",
                "impact": "盈利判断决定盈利章节层级和主线可信度。",
                "conclusion": "盈利结论",
            },
            "valuation_positioning": {
                "evidence": ["估值证据"],
                "mechanism": "估值证据通过历史分位和同业溢价传导到定价隐含假设。",
                "judgment": "估值判断过程",
                "impact": "估值判断改变估值重定价含义和证伪边界。",
                "conclusion": "估值结论",
            },
            "trading_structure": {
                "evidence": ["交易证据"],
                "mechanism": "交易证据通过量价结构传导到市场确认或削弱信号。",
                "judgment": "交易判断过程",
                "impact": "交易判断决定交易章节只能验证主线而不能替代主线。",
                "conclusion": "交易结论",
            },
            "risks_and_validation": {
                "evidence": ["风险证据"],
                "mechanism": "风险证据通过关键变量变化传导到主线证伪路径。",
                "judgment": "风险判断过程",
                "impact": "风险判断改变验证窗口和主线降级条件。",
                "conclusion": "风险结论",
            },
        },
        "argument_quality_check": {
            "calibration_note": "历史分位、比率、股本口径和已实现/前瞻数据必须先校准，再决定结论权重。",
            "counter_evidence_boundary": "反方证据进入正文的风险和验证边界，但因证据层级低于主线，不与主线同权。",
            "valuation_implication": "当前估值隐含利润继续兑现假设，若验证失败，估值修复空间需要下修。",
            "trading_confirmation_role": "交易结构对主线暂未确认，只能作为验证信号，不能替代基本面主线。",
        },
        "analyst_headlines": {
            "fundamental": {"headline": "基本面标题", "thesis": "基本面主张。"},
            "valuation_peer": {"headline": "估值标题", "thesis": "估值主张。"},
            "expectation_event": {"headline": "事件标题", "thesis": "事件主张。"},
            "trading": {"headline": "交易标题", "thesis": "交易主张。"},
        },
    }


def build_mock_step1_output(*, dominant_direction: str = "neutral") -> dict[str, object]:
    return {
        "consensus": {
            "unanimous": ["u1"],
            "majority": ["m1"],
        },
        "conflicts": [
            {
                "id": "C1",
                "dimension_a": "基本面分析师",
                "signal_a": "盈利质量改善",
                "evidence_a": ["基本面分析师 evidence_items: evidence-fundamental"],
                "dimension_b": "预期差/事件分析师",
                "signal_b": "利润规模收缩",
                "evidence_b": ["预期差/事件分析师 evidence_items: evidence-event"],
                "conflict_type": "事实张力",
                "underlying_mechanism": "比率改善与绝对规模收缩可能并存，需要裁决证据层级。",
                "judgment_gap": "比率改善能否覆盖利润规模收缩。",
                "required_resolution": "确认终稿主线优先使用比率指标还是绝对规模指标。",
                "severity": "high",
                "resolution_hint": "优先核对绝对规模和前瞻数据。",
            }
        ],
        "dominant_direction": dominant_direction,
        "chief_memo_highlights": ["需要裁决比率改善和绝对规模收缩的权重。"],
    }


def build_mock_step2_output() -> dict[str, object]:
    return {
        "main_thesis": "main",
        "main_thesis_rationale": "rationale",
        "article_spine": {
            "core_thesis": "盈利质量证据优先决定主线，估值和交易信号只能作为验证边界。",
            "core_conclusion": "盈利质量主线优先，估值和交易作为验证边界。",
            "key_evidence": ["基本面分析师 evidence_items: evidence-fundamental"],
            "counter_evidence": ["预期差/事件分析师 evidence_items: evidence-event"],
            "adjudication": "采纳基本面主线，同时把利润规模收缩降为风险验证。",
            "validation_window": "下一期财报验证利润规模和现金流是否继续背离。",
            "evidence_chain": [
                {
                    "source": "基本面分析师 evidence_items",
                    "evidence": "evidence-fundamental",
                    "role_in_argument": "作为主线的最高权重盈利质量证据。",
                },
                {
                    "source": "估值/同业分析师 evidence_items",
                    "evidence": "evidence-valuation",
                    "role_in_argument": "用于说明主线映射到估值含义。",
                },
                {
                    "source": "预期差/事件分析师 evidence_items",
                    "evidence": "evidence-event",
                    "role_in_argument": "作为反向边界，限定主线置信度。",
                },
            ],
            "decisive_variables": [
                {
                    "variable": "利润规模",
                    "why_it_matters": "决定盈利质量改善能否转化为绝对业绩改善。",
                    "section_key": "earnings_analysis",
                },
                {
                    "variable": "现金流",
                    "why_it_matters": "验证利润质量和经营改善是否一致。",
                    "section_key": "risks_and_validation",
                },
            ],
            "counter_arguments": [
                {
                    "source": "预期差/事件分析师 evidence_items",
                    "argument": "利润规模收缩削弱盈利质量改善的正面含义。",
                    "why_not_decisive": "该证据影响主线置信边界，但尚未直接否定现金回收比率改善。",
                    "final_report_treatment": "放入风险与验证章节，说明其是主线的反向验证条件。",
                },
                {
                    "source": "交易面分析师 risk_notes",
                    "argument": "交易验证不足可能压制估值重定价。",
                    "why_not_decisive": "交易信号属于市场验证层级，证据权重低于已披露盈利质量证据。",
                    "final_report_treatment": "作为交易结构章节的确认条件，不进入核心结论同权表述。",
                },
            ],
            "adjudication_logic": {
                "evidence_weighting": "已披露盈利质量证据权重高于交易验证和单项事件扰动。",
                "why_main_chain_wins": "主线证据能解释经营质量和估值含义，反方证据只限定验证边界。",
                "how_to_write_counter_evidence": "反方证据必须说明为什么不足以推翻主线，并写成风险、边界或验证条件。",
            },
            "valuation_implication": {
                "implied_assumption": "当前估值隐含盈利质量改善可以继续兑现为利润和现金流。",
                "current_evidence_gap": "现有证据尚未证明利润规模与现金流已经同步扩张。",
                "if_unvalidated": "若下一期财报不能验证利润和现金流同步改善，估值重定价主线需降级。",
                "section_instruction": "在 valuation_positioning 中写清估值隐含假设，在 risks_and_validation 中写清证伪条件。",
            },
            "validation_checks": [
                {
                    "window": "下一期财报",
                    "indicator": "利润规模",
                    "confirm_if": "净利润规模企稳或恢复增长。",
                    "invalidate_if": "净利润规模继续明显收缩。",
                    "report_impact": "决定盈利质量改善能否进入核心结论。",
                },
                {
                    "window": "下一期财报",
                    "indicator": "经营现金流",
                    "confirm_if": "经营现金流与净利润方向一致改善。",
                    "invalidate_if": "经营现金流与净利润继续背离。",
                    "report_impact": "决定现金流证据是主线支撑还是风险边界。",
                },
                {
                    "window": "后续交易验证",
                    "indicator": "量价确认",
                    "confirm_if": "放量突破前高并维持强势结构。",
                    "invalidate_if": "量能无法放大且前高突破失败。",
                    "report_impact": "决定交易结构只能作为验证边界还是能支撑估值重定价。",
                },
            ],
        },
        "conflict_resolutions": [
            {
                "conflict_id": "C1",
                "decision": "站基本面分析师",
                "decision_type": "采纳",
                "evidence_basis": ["基本面分析师 evidence_items: evidence-fundamental"],
                "judgment": "基本面证据权重更高。",
                "conclusion": "公开结论采用基本面主线。",
                "confidence_boundary": "若后续利润规模继续收缩，则降低置信度。",
                "rationale": "因为更符合高权重数据。",
                "new_conflicts_found": "null",
                "report_structure": {
                    "winner_content": "采纳内容",
                    "loser_content": "降级内容",
                    "level": "第二层级",
                },
            }
        ],
        "content_plan": {
            "headline": "headline",
            "section_order": ["核心结论"],
            "key_risk_notes": ["risk-1"],
        },
    }


class ChiefReportChainTests(unittest.TestCase):
    def test_build_mock_step3_output_includes_section_reasoning_mechanism_and_impact(self) -> None:
        section_reasoning = build_mock_step3_output()["section_reasoning"]

        for section_key, reasoning in section_reasoning.items():
            self.assertIn("evidence", reasoning, section_key)
            self.assertIn("mechanism", reasoning, section_key)
            self.assertIn("judgment", reasoning, section_key)
            self.assertIn("impact", reasoning, section_key)

    def test_build_mock_step3_output_includes_argument_quality_check_fields(self) -> None:
        argument_quality_check = build_mock_step3_output()["argument_quality_check"]

        self.assertIn("calibration_note", argument_quality_check)
        self.assertIn("counter_evidence_boundary", argument_quality_check)
        self.assertIn("valuation_implication", argument_quality_check)
        self.assertIn("trading_confirmation_role", argument_quality_check)

    def test_build_mock_step2_output_includes_editorial_article_spine_fields(self) -> None:
        article_spine = build_mock_step2_output()["article_spine"]

        self.assertIn("core_thesis", article_spine)
        self.assertIn("evidence_chain", article_spine)
        self.assertIn("decisive_variables", article_spine)
        self.assertIn("counter_arguments", article_spine)
        self.assertIn("adjudication_logic", article_spine)
        self.assertIn("valuation_implication", article_spine)
        self.assertIn("validation_checks", article_spine)
        self.assertGreaterEqual(len(article_spine["evidence_chain"]), 3)
        self.assertGreaterEqual(len(article_spine["decisive_variables"]), 2)
        self.assertGreaterEqual(len(article_spine["counter_arguments"]), 2)
        self.assertGreaterEqual(len(article_spine["validation_checks"]), 3)
        for item in article_spine["evidence_chain"]:
            self.assertIn("source", item)
            self.assertIn("evidence", item)
            self.assertIn("role_in_argument", item)
        for item in article_spine["decisive_variables"]:
            self.assertIn("variable", item)
            self.assertIn("why_it_matters", item)
            self.assertIn("section_key", item)
        for item in article_spine["counter_arguments"]:
            self.assertIn("source", item)
            self.assertIn("argument", item)
            self.assertIn("why_not_decisive", item)
            self.assertIn("final_report_treatment", item)
        self.assertIn("evidence_weighting", article_spine["adjudication_logic"])
        self.assertIn("why_main_chain_wins", article_spine["adjudication_logic"])
        self.assertIn("how_to_write_counter_evidence", article_spine["adjudication_logic"])
        self.assertIn("implied_assumption", article_spine["valuation_implication"])
        self.assertIn("current_evidence_gap", article_spine["valuation_implication"])
        self.assertIn("if_unvalidated", article_spine["valuation_implication"])
        self.assertIn("section_instruction", article_spine["valuation_implication"])
        for item in article_spine["validation_checks"]:
            self.assertIn("window", item)
            self.assertIn("indicator", item)
            self.assertIn("confirm_if", item)
            self.assertIn("invalidate_if", item)
            self.assertIn("report_impact", item)

    def test_call_kimi_chief_llm_passes_thinking_flag_through(self) -> None:
        class _FakeCompletions:
            def create(self, **kwargs: object) -> object:
                self.kwargs = kwargs
                return type(
                    "_Response",
                    (),
                    {
                        "choices": [
                            type(
                                "_Choice",
                                (),
                                {"message": type("_Message", (), {"content": "{}"})()},
                            )()
                        ]
                    },
                )()

        fake_completions = _FakeCompletions()
        fake_client = type(
            "_FakeClient",
            (),
            {"chat": type("_FakeChat", (), {"completions": fake_completions})()},
        )()

        with patch("finance.chief_report_chain._get_kimi_chief_client", return_value=fake_client), patch(
            "finance.chief_report_chain.build_kimi_chat_completion_kwargs",
            return_value={"model": "kimi-k2.5", "messages": []},
        ) as kwargs_builder:
            result = _call_kimi_chief_llm("prompt", thinking_enabled=True)

        self.assertTrue(result["success"])
        self.assertTrue(kwargs_builder.call_args.kwargs.get("thinking_enabled", False))

    def test_generate_chief_report_uses_step_specific_thinking_flags(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ) as kimi_mock:
            generate_chief_report(analyst_outputs)

        self.assertFalse(kimi_mock.call_args_list[0].kwargs.get("thinking_enabled", True))
        self.assertFalse(kimi_mock.call_args_list[1].kwargs.get("thinking_enabled", True))

    def test_build_conflict_prompt_uses_structured_conflict_identifier_instructions(self) -> None:
        prompt = _build_conflict_prompt(build_mock_analyst_outputs())

        self.assertIn("你是专业研报的冲突识别分析师。", prompt)
        self.assertIn("\"consensus\"", prompt)
        self.assertIn("consensus 字段非常重要，不得为空。", prompt)
        self.assertIn("\"conflict_type\": \"视角差异/事实张力\"", prompt)
        self.assertIn("四份分析师输出如下：", prompt)
        self.assertIn("[INPUT]", prompt)
        self.assertIn("headline-fundamental", prompt)
        self.assertIn("对每个冲突，必须拆出双方的核心结论、锚定指标、评价维度和比较基准", prompt)
        self.assertIn("凡涉及比率改善，必须同时检查分子、分母的绝对值变化", prompt)
        self.assertIn("不得把视角差异误判为事实错误", prompt)
        self.assertIn("对“分化”类结论，必须拆成至少两个条件情景下的定向解释", prompt)
        self.assertIn("resolution_hint 只能基于输入已有证据给出终稿处理建议", prompt)
        self.assertIn("不得要求新增资金流向、卖方预测、具体产品或车型资料", prompt)
        self.assertIn("没有明确公告日期或披露时点时，不得推断事件披露前后与交易日的因果关系", prompt)
        self.assertIn("若输入没有提供，则将'盈利质量改善'降级为带边界的比率层面判断", prompt)
        self.assertNotIn("要求基本面分析师补充CFO绝对值", prompt)
        self.assertIn("只保留会改变总稿主线、章节层级或风险边界的冲突", prompt)
        self.assertIn("如果裁决方向不同，终稿哪一句核心判断会改变", prompt)
        self.assertIn('"evidence_a"', prompt)
        self.assertIn('"evidence_b"', prompt)
        self.assertIn('"judgment_gap"', prompt)
        self.assertIn('"required_resolution"', prompt)

    def test_build_conflict_input_keeps_full_public_analyst_material_for_cross_review(self) -> None:
        conflict_input = _build_conflict_input(build_mock_analyst_outputs())
        fundamental_input = conflict_input["基本面分析师"]

        self.assertEqual(fundamental_input["headline"], "headline-fundamental")
        self.assertEqual(fundamental_input["thesis"], "thesis-fundamental")
        self.assertEqual(fundamental_input["body_paragraphs"], ["body-a", "body-b"])
        self.assertEqual(fundamental_input["core_profile_sentence"], "profile-fundamental")
        self.assertEqual(fundamental_input["evidence_items"], ["evidence-fundamental"])
        self.assertEqual(fundamental_input["risk_notes"], ["risk-fundamental"])
        self.assertEqual(fundamental_input["chief_analyst_memo"], "memo-fundamental")
        self.assertNotIn("debug_payload", fundamental_input)
        self.assertNotIn("writer_mode", fundamental_input)
        self.assertNotIn("reported_analyst_role", fundamental_input)

    def test_chief_inputs_sanitize_unsupported_trading_slope_claims(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()
        trading_output = analyst_outputs["交易面分析师"]
        trading_output["thesis"] = "价格站上短期均线，但ma60斜率约为-0.5%/日仍构成压制。"
        trading_output["body_paragraphs"] = [
            "价格位于20日均线和60日均线上方，但ma60斜率仍向下（约-0.5%/日）。",
            "中期均线斜率仍向下，缺乏均线斜率信息无法判断趋势方向。",
        ]
        trading_output["risk_notes"] = [
            "若ma60斜率继续下行，反弹结构可能失效。",
        ]

        conflict_input = _build_conflict_input(analyst_outputs)
        resolution_input = _filter_resolution_analyst_outputs(analyst_outputs)
        rendered = json.dumps(
            {
                "conflict_input": conflict_input["交易面分析师"],
                "resolution_input": resolution_input["交易面分析师"],
            },
            ensure_ascii=False,
        )

        self.assertNotIn("ma60斜率", rendered)
        self.assertNotIn("中期均线斜率", rendered)
        self.assertNotIn("缺乏均线斜率信息无法判断趋势方向", rendered)
        self.assertIn("价格位于20日均线和60日均线上方", rendered)
        self.assertIn("趋势延续仍需量能和前高突破确认", rendered)

    def test_build_resolution_prompt_uses_formal_chief_adjudication_instructions(self) -> None:
        prompt = _build_resolution_prompt(
            {
                "conflict_summary": {"conflicts": [], "dominant_direction": "偏空"},
                "analyst_outputs": build_mock_analyst_outputs(),
            }
        )

        self.assertIn("你是研报总裁决人。", prompt)
        self.assertIn("裁决优先级规则", prompt)
        self.assertIn("\"main_thesis_rationale\"", prompt)
        self.assertIn("\"content_plan\"", prompt)
        self.assertIn("输入数据如下：", prompt)
        self.assertIn("[INPUT]", prompt)
        self.assertIn("headline-fundamental", prompt)
        self.assertIn("必须先给出总稿主线定调，并说明权重最高的单一证据", prompt)
        self.assertIn("decision_type 只能从以下枚举中选择：采纳、降级、保留、删除、改写、合并处理、并行采纳", prompt)
        self.assertIn("当 conflict_summary.conflicts 为空时，conflict_resolutions 必须返回空数组 []，不得用“无”", prompt)
        self.assertIn("只有当两组证据并不互斥", prompt)
        self.assertIn("并行采纳仍必须在 report_structure 中写清主次层级", prompt)
        self.assertIn("允许保留反方证据，但必须说明其在终稿中的层级，不得默认与主线同权", prompt)
        self.assertIn("若发现口径差异，先指出可能来源，再确认不受口径影响的硬事实", prompt)
        self.assertIn("每项裁决后必须给出可直接执行的总稿处理方式", prompt)
        self.assertIn("季度报告、年报等已披露财务数据只能称为已实现财务数据", prompt)
        self.assertIn("只有产销快报、业绩预告、月度经营数据，以及输入中明确提供的订单数据等才可称为前瞻经营数据", prompt)
        self.assertIn("若 conflict_summary 中出现输入未提供的具体产品、车型、资金流向或卖方预测", prompt)
        self.assertIn("不得写入裁决正文", prompt)
        self.assertIn("没有明确公告日期或披露时点时，不得把量价波动解释为披露前后反应", prompt)
        self.assertIn("裁决不是汇总分歧，而是把分歧压缩成文章主轴", prompt)
        self.assertIn("哪条证据链进入 headline/核心结论", prompt)
        self.assertIn("main_thesis 必须写成“关键证据链 + 经营/估值含义”的判断句", prompt)
        self.assertIn('"article_spine"', prompt)
        self.assertIn('"core_thesis"', prompt)
        self.assertIn('"evidence_chain"', prompt)
        self.assertIn('"decisive_variables"', prompt)
        self.assertIn('"counter_arguments"', prompt)
        self.assertIn('"adjudication_logic"', prompt)
        self.assertIn('"valuation_implication"', prompt)
        self.assertIn('"implied_assumption"', prompt)
        self.assertIn('"current_evidence_gap"', prompt)
        self.assertIn('"if_unvalidated"', prompt)
        self.assertIn('"validation_checks"', prompt)
        self.assertIn('"role_in_argument"', prompt)
        self.assertIn('"section_key"', prompt)
        self.assertIn('"why_not_decisive"', prompt)
        self.assertIn('"final_report_treatment"', prompt)
        self.assertIn('"why_main_chain_wins"', prompt)
        self.assertIn('"how_to_write_counter_evidence"', prompt)
        self.assertIn('"confirm_if"', prompt)
        self.assertIn('"invalidate_if"', prompt)
        self.assertIn('"report_impact"', prompt)
        self.assertIn("验证窗口必须能区分主线确认与主线证伪", prompt)
        self.assertIn("每条证据必须说明它在主线中的角色", prompt)
        self.assertIn("反方证据必须说明为什么不足以推翻主线", prompt)
        self.assertIn('"core_conclusion"', prompt)
        self.assertIn("核心结论 -> 关键证据 -> 反方证据 -> 裁决 -> 验证窗口", prompt)
        self.assertIn('"decision_type"', prompt)
        self.assertIn('"evidence_basis"', prompt)
        self.assertIn('"judgment"', prompt)
        self.assertIn('"conclusion"', prompt)
        self.assertIn('"confidence_boundary"', prompt)

    def test_filter_resolution_analyst_outputs_keeps_body_risk_and_evidence_but_drops_debug(self) -> None:
        filtered = _filter_resolution_analyst_outputs(build_mock_analyst_outputs())
        fundamental_input = filtered["基本面分析师"]

        self.assertEqual(fundamental_input["body_paragraphs"], ["body-a", "body-b"])
        self.assertEqual(fundamental_input["evidence_items"], ["evidence-fundamental"])
        self.assertEqual(fundamental_input["risk_notes"], ["risk-fundamental"])
        self.assertEqual(fundamental_input["chief_analyst_memo"], "memo-fundamental")
        self.assertNotIn("debug_payload", fundamental_input)
        self.assertNotIn("writer_mode", fundamental_input)
        self.assertNotIn("reported_analyst_role", fundamental_input)

    def test_generate_chief_report_requires_article_spine_from_resolution(self) -> None:
        step2_output = build_mock_step2_output()
        step2_output.pop("article_spine")

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(step2_output, ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("article_spine", str(context.exception))

    def test_generate_chief_report_rejects_missing_article_spine_evidence_chain(self) -> None:
        step2_output = build_mock_step2_output()
        del step2_output["article_spine"]["evidence_chain"]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(step2_output, ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("article_spine.evidence_chain", str(context.exception))

    def test_run_chief_report_chain_rejects_short_article_spine_evidence_chain(self) -> None:
        step2_output = build_mock_step2_output()
        step2_output["article_spine"]["evidence_chain"] = step2_output["article_spine"]["evidence_chain"][:2]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(step2_output, ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                run_chief_report_chain(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("article_spine.evidence_chain", str(context.exception))

    def test_generate_chief_report_rejects_missing_article_spine_counter_arguments(self) -> None:
        step2_output = build_mock_step2_output()
        del step2_output["article_spine"]["counter_arguments"]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(step2_output, ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("article_spine.counter_arguments", str(context.exception))

    def test_run_chief_report_chain_rejects_short_article_spine_counter_arguments(self) -> None:
        step2_output = build_mock_step2_output()
        step2_output["article_spine"]["counter_arguments"] = step2_output["article_spine"]["counter_arguments"][:1]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(step2_output, ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                run_chief_report_chain(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("article_spine.counter_arguments", str(context.exception))

    def test_generate_chief_report_rejects_missing_article_spine_counter_evidence_writing_logic(self) -> None:
        step2_output = build_mock_step2_output()
        del step2_output["article_spine"]["adjudication_logic"]["how_to_write_counter_evidence"]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(step2_output, ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("article_spine.adjudication_logic.how_to_write_counter_evidence", str(context.exception))

    def test_generate_chief_report_rejects_missing_article_spine_valuation_if_unvalidated(self) -> None:
        step2_output = build_mock_step2_output()
        del step2_output["article_spine"]["valuation_implication"]["if_unvalidated"]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(step2_output, ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("article_spine.valuation_implication.if_unvalidated", str(context.exception))

    def test_run_chief_report_chain_rejects_short_article_spine_validation_checks(self) -> None:
        step2_output = build_mock_step2_output()
        step2_output["article_spine"]["validation_checks"] = step2_output["article_spine"]["validation_checks"][:2]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(step2_output, ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                run_chief_report_chain(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("article_spine.validation_checks", str(context.exception))

    def test_build_drafting_prompt_uses_formal_report_writer_instructions(self) -> None:
        prompt = _build_drafting_prompt(
            {
                "resolution": build_mock_step2_output(),
                "analyst_outputs": build_mock_analyst_outputs(),
            }
        )

        self.assertIn("你是专业研报主笔。", prompt)
        self.assertIn("final_report_markdown 是主输出", prompt)
        self.assertIn("不要套固定目录", prompt)
        self.assertIn("自行组织最适合这家公司和本次矛盾的标题、章节和段落顺序", prompt)
        self.assertIn("不要为了短而短", prompt)
        self.assertIn("参考范式", prompt)
        self.assertIn('"final_report_markdown"', prompt)
        self.assertNotIn("从 final_report_markdown 中压缩提取", prompt)
        self.assertNotIn("只保留会改变判断权重的证据", prompt)
        self.assertIn("裁决决策和分析师内容如下：", prompt)
        self.assertIn("[INPUT]", prompt)
        self.assertIn("headline-fundamental", prompt)

    def test_generate_chief_report_requires_report_title_bullets_and_core_debate(self) -> None:
        step3_output = {
            **build_mock_step3_output(),
            "report_title": "盈利兑现驱动龙头溢价再定价",
            "executive_bullets": [
                "盈利质量与现金兑现同步改善，支撑龙头溢价继续存在。",
                "同业溢价需要后续利润兑现和交易结构共同验证。",
            ],
            "core_debate": (
                "多方主张盈利质量与现金兑现改善可支撑同业溢价，正面证据是收入增速和现金回收同步改善；"
                "空方主张利润规模收缩会削弱兑现基础，反方证据是事件分析师提示利润压力；"
                "裁决倾向采纳盈利质量主线但保留估值验证折扣；"
                "验证窗口是下一期财报的利润规模和经营现金流指标。"
            ),
        }
        step3_output.pop("report_title")

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(step3_output, ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "drafting")
        self.assertIn("report_title", str(context.exception))

    def test_generate_chief_report_preserves_report_title_bullets_and_core_debate(self) -> None:
        step3_output = {
            **build_mock_step3_output(),
            "report_title": "盈利兑现驱动龙头溢价再定价",
            "executive_bullets": [
                "盈利质量与现金兑现同步改善，支撑龙头溢价继续存在。",
                "同业溢价需要后续利润兑现和交易结构共同验证。",
            ],
            "core_debate": (
                "多方主张盈利质量与现金兑现改善可支撑同业溢价，正面证据是收入增速和现金回收同步改善；"
                "空方主张利润规模收缩会削弱兑现基础，反方证据是事件分析师提示利润压力；"
                "裁决倾向采纳盈利质量主线但保留估值验证折扣；"
                "验证窗口是下一期财报的利润规模和经营现金流指标。"
            ),
        }

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(step3_output, ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            chief_report = generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(chief_report["report_title"], "盈利兑现驱动龙头溢价再定价")
        self.assertEqual(chief_report["executive_bullets"], step3_output["executive_bullets"])
        self.assertEqual(chief_report["core_debate"], step3_output["core_debate"])

    def test_generate_chief_report_preserves_full_final_report_markdown(self) -> None:
        step3_output = build_mock_step3_output()

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(dominant_direction="negative"), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {"success": True, "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False), "error_text": ""},
                {"success": True, "answer": json.dumps(step3_output, ensure_ascii=False), "error_text": ""},
            ],
        ):
            chief_report = generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(chief_report["final_report_markdown"], step3_output["final_report_markdown"])

    def test_generate_chief_report_preserves_step3_final_report_markdown_exactly(self) -> None:
        raw_final_report_markdown = (
            "# 比亚迪：**盈利承压**下的估值验证\n\n"
            "数据包中未提供一致预期字段；这行必须保留在 Step3 原始终稿。\n\n\n"
            "| 指标 | 判断 |\n"
            "| --- | --- |\n"
            "| ROE | 仍需验证 |\n\n"
            "尾部换行也必须保留。\n"
        )
        step3_output = {
            **build_mock_step3_output(),
            "final_report_markdown": raw_final_report_markdown,
        }

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(dominant_direction="negative"), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {"success": True, "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False), "error_text": ""},
                {"success": True, "answer": json.dumps(step3_output, ensure_ascii=False), "error_text": ""},
            ],
        ):
            chief_report = generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(chief_report["final_report_markdown"], raw_final_report_markdown)

    def test_generate_chief_report_accepts_minimal_final_markdown_without_section_harness(self) -> None:
        step3_output = {
            "report_title": "比亚迪：盈利承压下的估值验证",
            "final_report_markdown": (
                "# 比亚迪：盈利承压下的估值验证\n\n"
                "## 摘要\n"
                "- 利润与现金流转弱使反转预期需要重新验证。\n\n"
                "## 核心争议\n"
                "多方主张龙头溢价仍有支撑；空方主张盈利收缩削弱定价基础；裁决倾向降低反转权重；验证窗口是下一期财报。\n\n"
                "## 一、核心判断：盈利承压先于估值修复\n"
                "当前终稿应优先写清盈利收缩与现金流弱化如何改变估值隐含假设，而不是复述四位分析师摘要。"
            ),
            "executive_bullets": ["利润与现金流转弱使反转预期需要重新验证。"],
            "core_debate": "多方主张龙头溢价仍有支撑；空方主张盈利收缩削弱定价基础；裁决倾向降低反转权重；验证窗口是下一期财报。",
        }

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(dominant_direction="negative"), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {"success": True, "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False), "error_text": ""},
                {"success": True, "answer": json.dumps(step3_output, ensure_ascii=False), "error_text": ""},
            ],
        ):
            chief_report = generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(chief_report["final_report_markdown"], step3_output["final_report_markdown"])
        self.assertEqual(chief_report["sections"], {})
        self.assertEqual(chief_report["section_reasoning"], {})
        self.assertEqual(chief_report["argument_quality_check"], {})

    def test_generate_chief_report_accepts_loose_drafting_metadata_without_quality_gate(self) -> None:
        step3_output = {
            **build_mock_step3_output(),
            "report_title": "利润估值双杀下的风险释放",
            "executive_bullets": ["本报告主要分析盈利、估值和交易结构。"],
            "core_debate": "核心争议是盈利兑现能否支撑估值。",
        }

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(step3_output, ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            chief_report = generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(chief_report["report_title"], step3_output["report_title"])
        self.assertEqual(chief_report["executive_bullets"], step3_output["executive_bullets"])
        self.assertEqual(chief_report["core_debate"], step3_output["core_debate"])

    def test_generate_chief_report_rejects_duplicate_conflict_ids(self) -> None:
        step1_output = build_mock_step1_output()
        step1_output["conflicts"] = [
            dict(step1_output["conflicts"][0]),
            dict(step1_output["conflicts"][0]),
        ]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(step1_output, ensure_ascii=False),
                "error_text": "",
            },
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "conflict_detection")
        self.assertIn("duplicate conflict id", str(context.exception))

    def test_generate_chief_report_rejects_empty_structured_conflict_evidence(self) -> None:
        step1_output = build_mock_step1_output()
        step1_output["conflicts"][0]["evidence_a"] = []

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(step1_output, ensure_ascii=False),
                "error_text": "",
            },
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "conflict_detection")
        self.assertIn("conflicts[0].evidence_a must contain at least one non-empty string", str(context.exception))

    def test_generate_chief_report_requires_resolution_for_every_conflict_id(self) -> None:
        step1_output = build_mock_step1_output()
        step1_output["conflicts"].append(
            {
                "id": "C2",
                "dimension_a": "估值/同业分析师",
                "signal_a": "估值处于历史低位",
                "evidence_a": ["估值/同业分析师 evidence_items: evidence-valuation"],
                "dimension_b": "交易面分析师",
                "signal_b": "量能未确认",
                "evidence_b": ["交易面分析师 evidence_items: evidence-trading"],
                "conflict_type": "视角差异",
                "underlying_mechanism": "估值压缩与交易确认不足可以并存，但终稿需明确层级。",
                "judgment_gap": "估值便宜是否足以覆盖交易确认不足。",
                "required_resolution": "确认估值和交易信号在终稿中的层级。",
                "severity": "medium",
                "resolution_hint": "估值写入正文，交易确认作为风险边界。",
            }
        )

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(step1_output, ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                "error_text": "",
            },
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("missing conflict resolutions: C2", str(context.exception))

    def test_generate_chief_report_rejects_unknown_resolution_conflict_id(self) -> None:
        step2_output = build_mock_step2_output()
        extra_resolution = dict(step2_output["conflict_resolutions"][0])
        extra_resolution["conflict_id"] = "C999"
        step2_output["conflict_resolutions"] = [
            dict(step2_output["conflict_resolutions"][0]),
            extra_resolution,
        ]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            return_value={
                "success": True,
                "answer": json.dumps(step2_output, ensure_ascii=False),
                "error_text": "",
            },
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("unknown conflict resolutions: C999", str(context.exception))

    def test_generate_chief_report_rejects_empty_structured_resolution_fields(self) -> None:
        step2_output = build_mock_step2_output()
        step2_output["conflict_resolutions"][0]["evidence_basis"] = []

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            return_value={
                "success": True,
                "answer": json.dumps(step2_output, ensure_ascii=False),
                "error_text": "",
            },
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("evidence_basis must contain at least one non-empty string", str(context.exception))

    def test_generate_chief_report_rejects_unknown_resolution_decision_type(self) -> None:
        step2_output = build_mock_step2_output()
        step2_output["conflict_resolutions"][0]["decision_type"] = "自由发挥"

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            return_value={
                "success": True,
                "answer": json.dumps(step2_output, ensure_ascii=False),
                "error_text": "",
            },
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        self.assertIn("decision_type got", str(context.exception))
        self.assertIn("must be one of", str(context.exception))
        self.assertIn("自由发挥", str(context.exception))

    def test_generate_chief_report_accepts_parallel_adoption_resolution_type(self) -> None:
        step2_output = build_mock_step2_output()
        step2_output["conflict_resolutions"][0]["decision_type"] = "并行采纳"
        step2_output["conflict_resolutions"][0]["decision"] = "并行采纳基本面与交易面，但明确主次层级"
        step2_output["conflict_resolutions"][0]["report_structure"] = {
            "winner_content": "基本面证据进入主线",
            "loser_content": "交易面证据作为验证边界",
            "level": "第二层级",
        }

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(step2_output, ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            chief_report = run_chief_report_chain(build_mock_analyst_outputs())

        self.assertEqual(chief_report["step2_output"]["conflict_resolutions"][0]["decision_type"], "并行采纳")

    def test_generate_chief_report_accepts_missing_optional_drafting_harness_fields(self) -> None:
        step3_output = build_mock_step3_output()
        step3_output.pop("sections")
        step3_output.pop("section_reasoning")
        step3_output.pop("argument_quality_check")
        step3_output.pop("analyst_headlines")

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(step3_output, ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            chief_report = generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(chief_report["final_report_markdown"], step3_output["final_report_markdown"])
        self.assertEqual(chief_report["sections"], {})
        self.assertEqual(chief_report["section_reasoning"], {})
        self.assertEqual(chief_report["argument_quality_check"], {})
        self.assertEqual(chief_report["analyst_headlines"], {})

    def test_generate_chief_report_accepts_low_quality_optional_section_reasoning(self) -> None:
        step3_output = build_mock_step3_output()
        step3_output["section_reasoning"]["executive_conclusion"]["evidence"] = []
        del step3_output["section_reasoning"]["earnings_analysis"]["mechanism"]
        del step3_output["section_reasoning"]["valuation_positioning"]["impact"]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(step3_output, ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            chief_report = generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(chief_report["final_report_markdown"], step3_output["final_report_markdown"])
        self.assertEqual(chief_report["section_reasoning"]["executive_conclusion"]["evidence"], [])
        self.assertEqual(chief_report["section_reasoning"]["earnings_analysis"]["mechanism"], "")
        self.assertEqual(chief_report["section_reasoning"]["valuation_positioning"]["impact"], "")

    def test_generate_chief_report_accepts_missing_optional_argument_quality_field(self) -> None:
        step3_output = build_mock_step3_output()
        del step3_output["argument_quality_check"]["counter_evidence_boundary"]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(step3_output, ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            chief_report = generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(chief_report["final_report_markdown"], step3_output["final_report_markdown"])
        self.assertNotIn("counter_evidence_boundary", chief_report["argument_quality_check"])

    def test_generate_chief_report_accepts_ungrounded_optional_section_reasoning_evidence(self) -> None:
        step3_output = build_mock_step3_output()
        step3_output["section_reasoning"]["executive_conclusion"]["evidence"] = ["综合判断"]

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(step3_output, ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            chief_report = generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(chief_report["final_report_markdown"], step3_output["final_report_markdown"])
        self.assertEqual(chief_report["section_reasoning"]["executive_conclusion"]["evidence"], ["综合判断"])

    def test_generate_chief_report_accepts_imperfect_optional_sections_without_quality_gate(self) -> None:
        step3_output = build_mock_step3_output()
        step3_output["sections"]["executive_conclusion"] = (
            "核心结论：利润和现金流承压，三组信号（前瞻经营数据、估值隐含假设、已实现财务数据）"
            "构成递进确认链。"
        )
        step3_output["sections"]["earnings_analysis"] = "盈利太短。"
        step3_output["sections"]["valuation_positioning"] = "估值太短。"

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(step3_output, ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            chief_report = generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(chief_report["final_report_markdown"], step3_output["final_report_markdown"])
        self.assertEqual(chief_report["sections"]["executive_conclusion"], step3_output["sections"]["executive_conclusion"])
        self.assertEqual(chief_report["sections"]["earnings_analysis"], "盈利太短。")
        self.assertEqual(chief_report["sections"]["valuation_positioning"], "估值太短。")

    def test_forward_operating_data_label_allows_industry_validation_signals(self) -> None:
        text = (
            "这一主线覆盖已实现财务数据与前瞻经营数据（价格信号、产能利用率），形成互锁验证结构。"
            "后续硅料价格月度数据与供给出清节奏将决定周期底部能否确认。"
        )

        self.assertEqual(_find_unsupported_forward_operating_data_labels(text), [])

    def test_forward_operating_data_label_allows_absent_validation_signal_sentence(self) -> None:
        text = "当前PE隐含的经营假设缺乏前瞻经营数据支撑，估值修复预期前置于周期底确认。"

        self.assertEqual(_find_unsupported_forward_operating_data_labels(text), [])

    def test_forward_operating_data_label_allows_validation_context(self) -> None:
        text = "估值定位需要与前瞻经营数据验证形成条件关系，低分位是必要非充分条件。"

        self.assertEqual(_find_unsupported_forward_operating_data_labels(text), [])

    def test_generate_chief_report_flows_step_outputs_into_following_steps(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()
        seen_prompts: list[str] = []

        def fake_finance_llm(prompt: str, timeout_seconds: float | None = None) -> dict[str, object]:
            seen_prompts.append(prompt)
            return {
                "success": True,
                "answer": json.dumps(build_mock_step1_output(dominant_direction="negative"), ensure_ascii=False),
                "error_text": "",
            }

        kimi_answers = [
            {
                "success": True,
                "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                "error_text": "",
            },
            {
                "success": True,
                "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                "error_text": "",
            },
        ]

        with patch("finance.chief_report_chain.call_finance_llm", side_effect=fake_finance_llm), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=kimi_answers,
        ) as kimi_mock, patch("builtins.print") as print_mock:
            step3_output = generate_chief_report(analyst_outputs)

        self.assertEqual(step3_output, build_mock_step3_output())
        self.assertEqual(kimi_mock.call_count, 2)
        resolution_prompt = kimi_mock.call_args_list[0].args[0]
        drafting_prompt = kimi_mock.call_args_list[1].args[0]
        filtered_drafting_outputs = {
            role: {
                key: payload[key]
                for key in (
                    "analyst_role",
                    "headline",
                    "core_profile_sentence",
                    "thesis",
                    "body_paragraphs",
                    "evidence_items",
                    "risk_notes",
                    "chief_analyst_memo",
                )
            }
            for role, payload in analyst_outputs.items()
        }
        expected_chars = len(json.dumps(filtered_drafting_outputs, ensure_ascii=False))
        self.assertIn('"dominant_direction": "negative"', resolution_prompt)
        self.assertIn('"main_thesis": "main"', drafting_prompt)
        self.assertIn('"final_report_markdown"', drafting_prompt)
        self.assertNotIn("sections 只作为 UI 导航切片", drafting_prompt)
        self.assertNotIn("从 final_report_markdown 中压缩提取", drafting_prompt)
        self.assertNotIn("只保留会改变判断权重的证据", drafting_prompt)
        self.assertNotIn('"analyst_headlines"', drafting_prompt)
        self.assertNotIn('"writer_mode"', drafting_prompt)
        self.assertNotIn('"debug_payload"', drafting_prompt)
        self.assertNotIn('"reported_analyst_role"', drafting_prompt)
        self.assertIn("headline-fundamental", seen_prompts[0])
        printed_text = "\n".join(str(call.args[0]) for call in print_mock.call_args_list if call.args)
        self.assertIn("[chief_chain][conflict_detection][input]", printed_text)
        self.assertIn("[chief_chain][resolution][output]", printed_text)
        self.assertIn("[chief_chain][drafting][analyst_outputs_chars] {}".format(expected_chars), printed_text)
        self.assertIn("[chief_chain][drafting][output]", printed_text)

    def test_run_chief_report_chain_exposes_prompt_and_raw_llm_trace(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()
        step1_answer = json.dumps(build_mock_step1_output(dominant_direction="negative"), ensure_ascii=False)
        step2_answer = json.dumps(build_mock_step2_output(), ensure_ascii=False)
        step3_answer = json.dumps(build_mock_step3_output(), ensure_ascii=False)

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": step1_answer,
                "error_text": "",
                "model": "deepseek-test",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {"success": True, "answer": step2_answer, "error_text": "", "model": "kimi-test"},
                {"success": True, "answer": step3_answer, "error_text": "", "model": "kimi-test"},
            ],
        ):
            chain_payload = run_chief_report_chain(analyst_outputs)

        for trace_key, expected_model, raw_text in [
            ("step1_trace", "deepseek-test", step1_answer),
            ("step2_trace", "kimi-test", step2_answer),
            ("step3_trace", "kimi-test", step3_answer),
        ]:
            trace = chain_payload[trace_key]
            self.assertTrue(trace["prompt"])
            self.assertEqual(trace["raw_llm_text"], raw_text)
            self.assertEqual(trace["model"], expected_model)
            self.assertTrue(trace["llm_success"])
            self.assertFalse(trace["repair_attempted"])
            self.assertIn("parsed_payload", trace)
            self.assertIn("timeout_seconds", trace)
            self.assertIn("thinking_enabled", trace)
            self.assertIn("latency_seconds", trace)
            self.assertGreaterEqual(trace["latency_seconds"], 0.0)
            self.assertEqual(trace.get("repair_latency_seconds", 0.0), 0.0)

    def test_chief_report_chain_error_exposes_partial_latency_breakdown(self) -> None:
        invalid_step2_output = build_mock_step2_output()
        invalid_step2_output.pop("article_spine")

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            return_value={
                "success": True,
                "answer": json.dumps(invalid_step2_output, ensure_ascii=False),
                "error_text": "",
            },
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                run_chief_report_chain(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")
        latency_breakdown = context.exception.latency_breakdown
        self.assertIn("step1_seconds", latency_breakdown)
        self.assertIn("step2_seconds", latency_breakdown)
        self.assertGreaterEqual(latency_breakdown["step1_seconds"], 0.0)
        self.assertGreaterEqual(latency_breakdown["step2_seconds"], 0.0)

    def test_generate_chief_report_filters_resolution_analyst_outputs(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ) as kimi_mock:
            generate_chief_report(analyst_outputs)

        resolution_prompt = kimi_mock.call_args_list[0].args[0]
        self.assertIn('"analyst_role": "基本面分析师"', resolution_prompt)
        self.assertIn('"evidence_items": ["evidence-fundamental"]', resolution_prompt)
        self.assertIn('"body_paragraphs": ["body-a", "body-b"]', resolution_prompt)
        self.assertIn('"risk_notes": ["risk-fundamental"]', resolution_prompt)
        self.assertIn('"chief_analyst_memo": "memo-fundamental"', resolution_prompt)
        self.assertNotIn("reported_analyst_role", resolution_prompt)
        self.assertNotIn("writer_mode", resolution_prompt)
        self.assertNotIn("debug_payload", resolution_prompt)

    def test_generate_chief_report_uses_extended_timeout_for_conflict_detection(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()
        observed_timeout: float | None = None

        def fake_finance_llm(prompt: str, timeout_seconds: float | None = None) -> dict[str, object]:
            nonlocal observed_timeout
            observed_timeout = timeout_seconds
            return {
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            }

        with patch("finance.chief_report_chain.call_finance_llm", side_effect=fake_finance_llm), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            generate_chief_report(analyst_outputs)

        self.assertEqual(observed_timeout, 90.0)

    def test_generate_chief_report_uses_extended_timeout_for_resolution(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ) as kimi_mock:
            generate_chief_report(analyst_outputs)

        self.assertEqual(kimi_mock.call_args_list[0].kwargs.get("timeout_seconds"), 120.0)

    def test_generate_chief_report_uses_extended_timeout_for_drafting(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ) as kimi_mock:
            generate_chief_report(analyst_outputs)

        self.assertEqual(kimi_mock.call_args_list[1].kwargs.get("timeout_seconds"), 180.0)

    def test_generate_chief_report_rejects_incomplete_resolution_payload(self) -> None:
        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            return_value={
                "success": True,
                "answer": json.dumps(
                    {
                        "main_thesis": "main",
                        "conflict_resolutions": [],
                        "report_structure": {"lead": "x"},
                    },
                    ensure_ascii=False,
                ),
                "error_text": "",
            },
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")

    def test_run_chief_report_chain_exposes_debug_payloads(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()
        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            chain_payload = run_chief_report_chain(analyst_outputs)

        self.assertEqual(chain_payload["step3_output"]["sections"]["executive_conclusion"], "核心结论第一句。核心结论第二句。")
        self.assertEqual(chain_payload["step3_output"]["analyst_headlines"]["fundamental"]["headline"], "基本面标题")
        self.assertEqual(chain_payload["step1_output"]["dominant_direction"], "neutral")
        self.assertEqual(chain_payload["step2_output"]["main_thesis"], "main")
        self.assertEqual(chain_payload["step2_output"]["main_thesis_rationale"], "rationale")
        self.assertEqual(chain_payload["step2_output"]["content_plan"]["headline"], "headline")
        self.assertIn("基本面分析师", chain_payload["step1_input"])

    def test_generate_chief_report_raises_step_specific_error_for_conflict_detection(self) -> None:
        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={"success": False, "answer": "", "error_text": "deepseek down"},
        ), patch("builtins.print") as print_mock:
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "conflict_detection")
        printed_text = "\n".join(str(call.args[0]) for call in print_mock.call_args_list if call.args)
        self.assertIn("[chief_chain][conflict_detection][error]", printed_text)

    def test_generate_chief_report_raises_step_specific_error_for_resolution(self) -> None:
        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            return_value={"success": False, "answer": "", "error_text": "kimi down"},
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "resolution")

    def test_generate_chief_report_raises_step_specific_error_for_invalid_drafting_payload(self) -> None:
        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps({"sections": {}}, ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ):
            with self.assertRaises(ChiefReportChainError) as context:
                generate_chief_report(build_mock_analyst_outputs())

        self.assertEqual(context.exception.step_name, "drafting")

    def test_resolution_sends_repair_prompt_after_malformed_json(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm_messages",
            side_effect=[
                {
                    "success": True,
                    "answer": "not-json",
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ) as kimi_messages_mock, patch("builtins.print") as print_mock:
            chain_payload = run_chief_report_chain(analyst_outputs)

        repair_messages = kimi_messages_mock.call_args_list[1].args[0]
        self.assertEqual(repair_messages[0]["role"], "user")
        self.assertEqual(repair_messages[1]["role"], "assistant")
        self.assertEqual(repair_messages[1]["content"], "not-json")
        self.assertEqual(repair_messages[2]["role"], "user")
        self.assertIn("你刚才的输出不是合法 JSON，解析失败。", repair_messages[2]["content"])
        self.assertTrue(chain_payload["step2_trace"]["repair_attempted"])
        self.assertGreaterEqual(chain_payload["step2_trace"]["repair_latency_seconds"], 0.0)
        printed_text = "\n".join(str(call.args[0]) for call in print_mock.call_args_list if call.args)
        self.assertIn("[chief_chain][step2] malformed JSON, sending repair prompt...", printed_text)

    def test_drafting_sends_repair_prompt_after_malformed_json(self) -> None:
        analyst_outputs = build_mock_analyst_outputs()

        with patch(
            "finance.chief_report_chain.call_finance_llm",
            return_value={
                "success": True,
                "answer": json.dumps(build_mock_step1_output(), ensure_ascii=False),
                "error_text": "",
            },
        ), patch(
            "finance.chief_report_chain._call_kimi_chief_llm_messages",
            side_effect=[
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step2_output(), ensure_ascii=False),
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": "still-not-json",
                    "error_text": "",
                },
                {
                    "success": True,
                    "answer": json.dumps(build_mock_step3_output(), ensure_ascii=False),
                    "error_text": "",
                },
            ],
        ) as kimi_messages_mock, patch("builtins.print") as print_mock:
            chain_payload = run_chief_report_chain(analyst_outputs)

        repair_messages = kimi_messages_mock.call_args_list[2].args[0]
        self.assertEqual(repair_messages[0]["role"], "user")
        self.assertEqual(repair_messages[1]["role"], "assistant")
        self.assertEqual(repair_messages[1]["content"], "still-not-json")
        self.assertEqual(repair_messages[2]["role"], "user")
        self.assertIn("你刚才的输出不是合法 JSON，解析失败。", repair_messages[2]["content"])
        self.assertTrue(chain_payload["step3_trace"]["repair_attempted"])
        self.assertGreaterEqual(chain_payload["step3_trace"]["repair_latency_seconds"], 0.0)
        printed_text = "\n".join(str(call.args[0]) for call in print_mock.call_args_list if call.args)
        self.assertIn("[chief_chain][step3] malformed JSON, sending repair prompt...", printed_text)
