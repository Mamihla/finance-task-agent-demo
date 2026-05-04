"""Configuration entrypoints for A-share MCP."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

from finance.a_share_mcp.contracts import (
    AShareMCPConfig,
    AShareMCPDependencies,
    DEFAULT_A_SHARE_MCP_DETAIL_TIMEOUT_SECONDS,
    DEFAULT_A_SHARE_MCP_SERVER_PYTHON,
    DEFAULT_A_SHARE_MCP_SERVER_ROOT,
    DEFAULT_A_SHARE_MCP_TIMEOUT_SECONDS,
    PROJECT_ROOT,
)


def _read_bool_env(name: str, default: bool = False) -> bool:
    raw_value = os.getenv(name, "").strip().lower()
    if not raw_value:
        return bool(default)
    return raw_value in {"1", "true", "yes", "on"}


def _read_positive_float_env(name: str, default: float) -> float:
    raw_value = os.getenv(name, "").strip()
    if not raw_value:
        return float(default)
    try:
        parsed = float(raw_value)
    except ValueError:
        return float(default)
    return parsed if parsed > 0 else float(default)


def _resolve_project_path(raw_value: str, default_path: Path) -> Path:
    path_text = str(raw_value or "").strip()
    candidate = Path(path_text) if path_text else default_path
    if not candidate.is_absolute():
        candidate = _resolve_a_share_mcp_env_root() / candidate
    return candidate.resolve()


def _resolve_a_share_mcp_env_root() -> Path:
    local_env_path = PROJECT_ROOT / ".env"
    if local_env_path.exists():
        return PROJECT_ROOT
    if PROJECT_ROOT.parent.name == ".worktrees":
        main_repo_root = PROJECT_ROOT.parent.parent
        if (main_repo_root / ".env").exists():
            return main_repo_root
    git_file = PROJECT_ROOT / ".git"
    if git_file.is_file():
        try:
            git_line = git_file.read_text(encoding="utf-8").strip()
        except OSError:
            git_line = ""
        if git_line.lower().startswith("gitdir:"):
            git_dir = Path(git_line.split(":", 1)[1].strip())
            if not git_dir.is_absolute():
                git_dir = (PROJECT_ROOT / git_dir).resolve()
            if git_dir.parent.name == "worktrees":
                main_repo_root = git_dir.parent.parent.parent
                if (main_repo_root / ".env").exists():
                    return main_repo_root
    return PROJECT_ROOT


def _resolve_a_share_mcp_env_path() -> Path:
    return _resolve_a_share_mcp_env_root() / ".env"


@lru_cache(maxsize=1)
def _ensure_a_share_mcp_env_loaded() -> None:
    load_dotenv(_resolve_a_share_mcp_env_path(), override=False)


def load_a_share_mcp_config(dependencies: AShareMCPDependencies | None = None) -> AShareMCPConfig:
    if dependencies is None:
        _ensure_a_share_mcp_env_loaded()
    else:
        dependencies.env_loader(_resolve_a_share_mcp_env_path(), override=False)
    server_root = _resolve_project_path(
        os.getenv("A_SHARE_MCP_SERVER_ROOT", "").strip(),
        DEFAULT_A_SHARE_MCP_SERVER_ROOT,
    )
    server_python = _resolve_project_path(
        os.getenv("A_SHARE_MCP_SERVER_PYTHON", "").strip(),
        DEFAULT_A_SHARE_MCP_SERVER_PYTHON,
    )
    return AShareMCPConfig(
        enabled=_read_bool_env("A_SHARE_MCP_ENABLED", default=False),
        server_root=server_root,
        server_python=server_python,
        timeout_seconds=_read_positive_float_env(
            "A_SHARE_MCP_TIMEOUT_SECONDS",
            DEFAULT_A_SHARE_MCP_TIMEOUT_SECONDS,
        ),
        detail_timeout_seconds=_read_positive_float_env(
            "A_SHARE_MCP_DETAIL_TIMEOUT_SECONDS",
            DEFAULT_A_SHARE_MCP_DETAIL_TIMEOUT_SECONDS,
        ),
    )


__all__ = [
    "AShareMCPConfig",
    "PROJECT_ROOT",
    "_ensure_a_share_mcp_env_loaded",
    "_resolve_a_share_mcp_env_path",
    "_resolve_a_share_mcp_env_root",
    "load_a_share_mcp_config",
]
