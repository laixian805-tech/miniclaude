"""18 条危险命令正则 — 安全检测."""

import re
from dataclasses import dataclass


@dataclass
class DangerMatch:
    pattern_id: str
    severity: str        # critical | high | medium
    description: str


# 注意: 每个正则需要转义反斜杠为 Python 字符串字面量
DANGER_PATTERNS: list[tuple[str, str, str]] = [
    # (pattern_id, severity, regex)
    ("rm_rf_root", "critical", r"\brm\s+.*-rf\s+/"),
    ("rm_rf_home", "critical", r"\brm\s+.*-rf\s+~"),
    ("sudo_any", "high", r"\bsudo\b"),
    ("chmod_777", "high", r"\bchmod\s+.*777"),
    ("chmod_recursive", "high", r"\bchmod\s+-R\b"),
    ("chown_root", "high", r"\bchown\s+.*root"),
    ("curl_pipe_bash", "critical", r"\bcurl\s+.*\|\s*(bash|sh|zsh)"),
    ("wget_pipe_bash", "critical", r"\bwget\s+.*\|\s*(bash|sh|zsh)"),
    ("fork_bomb", "critical", r":\(\)\s*\{"),
    ("dd_overwrite", "high", r"\bdd\s+if="),
    ("mkfs", "critical", r"\bmkfs\."),
    ("format_disk", "critical", r"\b(format|fdisk|parted)\b"),
    ("kill_all", "high", r"\b(killall|pkill)\b"),
    ("reboot", "high", r"\b(reboot|shutdown|halt|poweroff|init\s+[06])\b"),
    ("docker_rm_all", "high", r"\bdocker\s+.*rm\s+.*-f\b"),
    ("iptables_flush", "critical", r"\biptables\s+-F\b"),
    ("eval_input", "high", r"\beval\s+"),
    ("setuid", "high", r"\bchmod\s+.*[u]\+s\b"),
]


def scan_command(command: str) -> list[DangerMatch]:
    """扫描命令是否匹配危险模式."""
    matches: list[DangerMatch] = []
    for pid, severity, regex in DANGER_PATTERNS:
        if re.search(regex, command):
            matches.append(DangerMatch(
                pattern_id=pid,
                severity=severity,
                description=f"Command matched danger pattern '{pid}'",
            ))
    return matches


def is_dangerous(command: str) -> bool:
    """快速检查命令是否有危险."""
    return len(scan_command(command)) > 0


def get_blocklist_description() -> str:
    """获取危险模式列表描述 (供 system prompt / 文档)."""
    lines = ["## Dangerous Command Patterns (blocked or require confirmation)"]
    for pid, severity, regex in DANGER_PATTERNS:
        lines.append(f"- `{pid}` ({severity}): `{regex}`")
    return "\n".join(lines)
