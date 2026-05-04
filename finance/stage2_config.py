"""任务 8 / Stage 2 运行配置。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "data" / "finance_reports"

STAGE1_STOCK_POOL: Dict[str, str] = {
    "300750": "宁德时代",
    "002594": "比亚迪",
    "601012": "隆基绿能",
    "300274": "阳光电源",
    "600438": "通威股份",
    "300014": "亿纬锂能",
    "300751": "迈为股份",
    "605117": "德业股份",
}

A_SHARE_20_ANNUAL_STOCK_POOL: Dict[str, str] = {
    **STAGE1_STOCK_POOL,
    "300059": "东方财富",
    "300033": "同花顺",
    "600570": "恒生电子",
    "688111": "金山办公",
    "002230": "科大讯飞",
    "601360": "三六零",
    "300454": "深信服",
    "300383": "光环新网",
    "688316": "青云科技",
    "300418": "昆仑万维",
    "600588": "用友网络",
    "002410": "广联达",
}

TARGET_ANNOUNCEMENT_TYPES: List[str] = [
    "年报",
    "业绩预告",
    "业绩快报",
    "诉讼 / 仲裁公告",
    "对外担保公告",
    "关联交易公告",
]

DEFAULT_LIST_FETCH_SYMBOLS: List[str] = [
    "财务报告",
    "重大事项",
    "风险提示",
]


def build_run_id(prefix: str = "finance_fetch") -> str:
    return "{}_{}".format(prefix, datetime.now().strftime("%Y%m%d_%H%M%S"))


@dataclass
class Stage2Config:
    dataset: str = "legacy"
    stock_pool: Dict[str, str] = field(default_factory=lambda: dict(STAGE1_STOCK_POOL))
    start_date: str = "2025-04-01"
    end_date: str = "2026-04-06"
    target_report_years: List[int] = field(default_factory=list)
    target_announcement_types: List[str] = field(default_factory=lambda: list(TARGET_ANNOUNCEMENT_TYPES))
    list_fetch_symbols: List[str] = field(default_factory=lambda: list(DEFAULT_LIST_FETCH_SYMBOLS))
    max_stocks_per_run: int = 8
    max_announcements_per_stock: int = 2
    max_announcements_total: int = 32
    download_workers: int = 1
    output_root: Path = DEFAULT_OUTPUT_ROOT
    run_id: str = field(default_factory=build_run_id)
    request_timeout_seconds: int = 30
    user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0 Safari/537.36"

    def as_dict(self) -> Dict[str, object]:
        payload = asdict(self)
        payload["output_root"] = str(self.output_root)
        return payload


def build_smoke_config() -> Stage2Config:
    """单股票最小闭环配置。"""
    return Stage2Config(
        stock_pool={"300750": STAGE1_STOCK_POOL["300750"]},
        max_stocks_per_run=1,
        max_announcements_per_stock=3,
        max_announcements_total=6,
        run_id=build_run_id("finance_fetch_smoke"),
    )


def build_full_config() -> Stage2Config:
    """8 只股票批量抓取配置。"""
    return Stage2Config(
        stock_pool=dict(STAGE1_STOCK_POOL),
        max_stocks_per_run=8,
        max_announcements_per_stock=2,
        max_announcements_total=16,
        run_id=build_run_id("finance_fetch_full"),
    )


def build_annual_20x3_smoke_config() -> Stage2Config:
    """20 家 A 股三年年报扩库的最小验证配置。"""
    stock_codes = ["300750", "300059", "688111"]
    return Stage2Config(
        dataset="annual_20x3",
        stock_pool={code: A_SHARE_20_ANNUAL_STOCK_POOL[code] for code in stock_codes},
        start_date="2024-01-01",
        end_date="2026-04-30",
        target_report_years=[2025],
        target_announcement_types=["年报"],
        max_stocks_per_run=3,
        max_announcements_per_stock=1,
        max_announcements_total=3,
        download_workers=1,
        run_id=build_run_id("annual_20x3_smoke"),
    )


def build_annual_20x3_full_config() -> Stage2Config:
    """20 家 A 股 x 2023/2024/2025 年报扩库完整配置。"""
    return Stage2Config(
        dataset="annual_20x3",
        stock_pool=dict(A_SHARE_20_ANNUAL_STOCK_POOL),
        start_date="2024-01-01",
        end_date="2026-04-30",
        target_report_years=[2023, 2024, 2025],
        target_announcement_types=["年报"],
        max_stocks_per_run=20,
        max_announcements_per_stock=3,
        max_announcements_total=60,
        download_workers=2,
        run_id=build_run_id("annual_20x3_full"),
    )
