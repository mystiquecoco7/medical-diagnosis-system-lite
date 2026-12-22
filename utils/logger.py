# utils/logger.py
import os
import sys
import logging
from datetime import datetime

# 获取 medical 模块专用 logger（输出到根 logger 配置的文件 handler）
_med_logger = logging.getLogger("medical")

# Windows 下强制 UTF-8 编码
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _safe_print(*args, **kwargs):
    """安全打印，截断非 ASCII 字符"""
    try:
        print(*args, **kwargs)
    except UnicodeEncodeError:
        for arg in args:
            try:
                print(arg.encode("ascii", errors="replace").decode("ascii"), end="")
            except:
                print("?", end="")
        print()


def start_system_banner(version: str = "v1.0.0") -> None:
    """系统启动 Banner"""
    banner = r"""
 ____  __  __    _    ____  ____
|  _ \|  \/  |  / \  |  _ \/ ___|
| |_) | |\/| | / _ \ | | | \___ \
|  _ <| |  | |/ ___ \| |_| |___) |
|_| \_\_|  |_/_/   \_\____/|____/
"""
    _safe_print(banner)
    _safe_print("Multi-Agent Collaborative Pneumonia Multimodal Diagnosis System")
    _safe_print(f"Version: {version} | Production Mode Ready")


def medical_log(msg: str, level: str = "info") -> None:
    """
    MMADS 多分级日志系统 — 同时输出到控制台和 system.log
    级别: info / warning / error / workflow / llm
    """
    level = level.lower()
    current_time = datetime.now().strftime("%H:%M:%S.%f")[:-4]

    # ANSI color codes (控制台专用)
    COLORS = {
        "info": "\033[32m",     # green
        "warning": "\033[33m",  # yellow
        "error": "\033[31;1m",  # red bold
        "workflow": "\033[35m", # magenta
        "llm": "\033[36m",      # cyan
    }
    RESET = "\033[0m"

    # 控制台使用 ASCII-safe 版本（避免 Windows GBK 编码崩溃）
    safe_msg = msg.encode("ascii", errors="replace").decode("ascii")
    color = COLORS.get(level, "")
    timestamp = f"[{current_time}]"

    # ---- 控制台输出 ----
    if level == "error":
        _safe_print(f"{color}{timestamp} SYS ERR    [{safe_msg}]{RESET}")
    elif level == "info":
        _safe_print(f"{color}{timestamp} CLINIC INFO [{safe_msg}]{RESET}")
    elif level == "warning":
        _safe_print(f"{color}{timestamp} DIAG WARN  [{safe_msg}]{RESET}")
    elif level == "workflow":
        _safe_print(f"{color}{timestamp} AGENT FLOW [{safe_msg}]{RESET}")
    elif level == "llm":
        _safe_print(f"{color}{timestamp} LLM CALL   [{safe_msg}]{RESET}")
    else:
        _safe_print(f"{color}{timestamp} [{level.upper():<9}] [{safe_msg}]{RESET}")

    # ---- system.log 文件输出（保留中文原文，写入根 logger 配置的 RotatingFileHandler）----
    if level == "error":
        _med_logger.error(msg)
    elif level == "warning":
        _med_logger.warning(msg)
    elif level in ("workflow", "llm"):
        _med_logger.info(msg)
    else:
        _med_logger.info(msg)
