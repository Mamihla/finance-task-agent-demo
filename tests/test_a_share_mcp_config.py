from __future__ import annotations

from tests.a_share_mcp_test_helpers import *  # noqa: F403,F401


class AShareMCPConfigTests(unittest.TestCase):
    def test_load_a_share_mcp_config_bootstraps_dotenv_without_overriding_existing_env(self) -> None:
        def fake_load_dotenv(*args: object, **kwargs: object) -> bool:
            self.assertEqual(args[0], a_share_mcp_config_module._resolve_a_share_mcp_env_path())
            self.assertFalse(bool(kwargs.get("override")))
            os.environ.setdefault("A_SHARE_MCP_ENABLED", "1")
            return True

        with patch.dict(os.environ, {}, clear=True), patch(
            "finance.a_share_mcp.config.load_dotenv",
            side_effect=fake_load_dotenv,
        ):
            a_share_mcp_config_module._ensure_a_share_mcp_env_loaded.cache_clear()
            config = load_a_share_mcp_config()

        self.assertTrue(config.enabled)

        with patch.dict(os.environ, {"A_SHARE_MCP_ENABLED": "0"}, clear=True), patch(
            "finance.a_share_mcp.config.load_dotenv",
            side_effect=fake_load_dotenv,
        ):
            a_share_mcp_config_module._ensure_a_share_mcp_env_loaded.cache_clear()
            config = load_a_share_mcp_config()

        self.assertFalse(config.enabled)
        a_share_mcp_config_module._ensure_a_share_mcp_env_loaded.cache_clear()

    def test_load_a_share_mcp_config_uses_main_repo_env_when_running_in_worktree(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            main_root = Path(tempdir)
            worktree_root = main_root / ".worktrees" / "feature"
            server_root = main_root / "vendor" / "a-share-mcp"
            server_python = server_root / ".venv" / "Scripts" / "python.exe"
            worktree_root.mkdir(parents=True)
            server_python.parent.mkdir(parents=True)
            (main_root / ".env").write_text("", encoding="utf-8")
            (server_root / "mcp_server.py").write_text("", encoding="utf-8")
            server_python.write_text("", encoding="utf-8")

            def fake_load_dotenv(*args: object, **kwargs: object) -> bool:
                self.assertEqual(args[0], main_root / ".env")
                self.assertFalse(bool(kwargs.get("override")))
                os.environ.setdefault("A_SHARE_MCP_ENABLED", "1")
                os.environ.setdefault("A_SHARE_MCP_SERVER_ROOT", "vendor/a-share-mcp")
                os.environ.setdefault("A_SHARE_MCP_SERVER_PYTHON", "vendor/a-share-mcp/.venv/Scripts/python.exe")
                return True

            with patch.dict(os.environ, {}, clear=True), patch.object(
                a_share_mcp_config_module,
                "PROJECT_ROOT",
                worktree_root,
            ), patch(
                "finance.a_share_mcp.config.load_dotenv",
                side_effect=fake_load_dotenv,
            ):
                a_share_mcp_config_module._ensure_a_share_mcp_env_loaded.cache_clear()
                config = load_a_share_mcp_config()

            self.assertTrue(config.enabled)
            self.assertEqual(config.server_root, server_root.resolve())
            self.assertEqual(config.server_python, server_python.resolve())
            self.assertEqual(AShareMCPClient(config=config).get_runtime_status()["status"], MCP_STATUS_OK)
        a_share_mcp_config_module._ensure_a_share_mcp_env_loaded.cache_clear()

    def test_build_professional_research_context_uses_dotenv_bootstrap_before_disabled_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            build_config_for_tempdir(tempdir)
            expected_context = build_professional_research_context()

            def fake_load_dotenv(*args: object, **kwargs: object) -> bool:
                self.assertFalse(bool(kwargs.get("override")))
                os.environ.setdefault("A_SHARE_MCP_ENABLED", "1")
                os.environ.setdefault("A_SHARE_MCP_SERVER_ROOT", tempdir)
                os.environ.setdefault("A_SHARE_MCP_SERVER_PYTHON", str(Path(tempdir) / "python.exe"))
                return True

            async def fake_collect(company_name: str, stock_code: str) -> dict[str, object]:
                self.assertEqual(company_name, "比亚迪")
                self.assertEqual(stock_code, "002594")
                return expected_context

            with patch.dict(os.environ, {}, clear=True), patch(
                "finance.a_share_mcp.config.load_dotenv",
                side_effect=fake_load_dotenv,
            ):
                a_share_mcp_config_module._ensure_a_share_mcp_env_loaded.cache_clear()
                client = AShareMCPClient()
                self.assertEqual(client.get_runtime_status()["status"], MCP_STATUS_OK)
                with patch.object(client, "_collect_professional_research_context_async", side_effect=fake_collect):
                    context_payload = client._build_professional_research_context("比亚迪", "002594")

        self.assertEqual(context_payload["status"], MCP_STATUS_OK)
        self.assertNotEqual(context_payload["status"], MCP_STATUS_DISABLED)
        self.assertEqual(context_payload["company_name"], "比亚迪")
        a_share_mcp_config_module._ensure_a_share_mcp_env_loaded.cache_clear()

    def test_build_professional_research_report_uses_live_like_briefings_from_dotenv_bootstrap(self) -> None:
        with tempfile.TemporaryDirectory() as tempdir:
            build_config_for_tempdir(tempdir)
            expected_context = build_professional_research_context()
            captured_briefings: dict[str, dict[str, object]] = {}
            chief_text = build_mock_step3_report_text()

            def fake_load_dotenv(*args: object, **kwargs: object) -> bool:
                self.assertFalse(bool(kwargs.get("override")))
                os.environ.setdefault("A_SHARE_MCP_ENABLED", "1")
                os.environ.setdefault("A_SHARE_MCP_SERVER_ROOT", tempdir)
                os.environ.setdefault("A_SHARE_MCP_SERVER_PYTHON", str(Path(tempdir) / "python.exe"))
                return True

            async def fake_collect(company_name: str, stock_code: str) -> dict[str, object]:
                self.assertEqual(company_name, "比亚迪")
                self.assertEqual(stock_code, "002594")
                return expected_context

            def fake_run_professional_analyst(analyst_role: str, briefing: dict[str, object]) -> dict[str, object]:
                captured_briefings[analyst_role] = dict(briefing)
                return {
                    "analyst_role": analyst_role,
                    "headline": "{} headline".format(analyst_role),
                    "thesis": "{} thesis".format(analyst_role),
                    "body_paragraphs": ["第一段。", "第二段。"],
                    "evidence_items": ["证据 1", "证据 2", "证据 3"],
                    "risk_notes": ["若后续数据波动，则判断可能修正。"],
                    "chief_analyst_memo": "{} memo".format(analyst_role),
                    "writer_mode": "llm",
                    "debug_payload": {
                        "briefing": dict(briefing),
                        "raw_llm_text": "",
                        "normalized_output": {},
                        "writer_mode": "llm",
                    },
                }

            with patch.dict(os.environ, {}, clear=True), patch(
                "finance.a_share_mcp.config.load_dotenv",
                side_effect=fake_load_dotenv,
            ):
                a_share_mcp_config_module._ensure_a_share_mcp_env_loaded.cache_clear()
                client = AShareMCPClient()
                with patch.object(client, "_collect_professional_research_context_async", side_effect=fake_collect), patch.object(
                    client,
                    "_run_professional_analyst",
                    side_effect=fake_run_professional_analyst,
                ), patch(
                    "finance.a_share_mcp.runtime.run_chief_report_chain",
                    return_value={
                        "step1_input": {"基本面分析师": {"headline": "h1"}},
                        "step1_output": build_mock_step1_output(dominant_direction="mixed"),
                        "step2_input": {"conflict_summary": {"dominant_direction": "mixed"}},
                        "step2_output": build_mock_step2_output(),
                        "step3_input": {"resolution": build_mock_step2_output()},
                        "step3_output": build_mock_step3_output(),
                    },
                ):
                    report = client.build_professional_research_report("比亚迪", "002594")

        self.assertEqual(report["status"], MCP_STATUS_OK)
        self.assertEqual(captured_briefings["基本面分析师"]["profit_data"]["period"], "2025Q4")
        self.assertEqual(captured_briefings["基本面分析师"]["dupont_data"]["period"], "2025Q4")
        self.assertEqual(captured_briefings["基本面分析师"]["balance_data"]["period"], "2025Q4")
        event_facts = captured_briefings["预期差/事件分析师"]["event_facts"]
        self.assertTrue(event_facts)
        self.assertTrue(any("2026年3月产销快报" in item["announcement_title"] for item in event_facts))
        self.assertEqual(report["chief_report"]["report_text"], chief_text)
        a_share_mcp_config_module._ensure_a_share_mcp_env_loaded.cache_clear()
