# -*- coding: utf-8 -*-
"""元规则维护执行记录日志（rule_doc_ops_log.py）。

logs/rule_doc_ops.log：用户在元规则母本页的操作轨迹（命令 + 退出码 + 结论），
与 app.log（内部异常）分离。自 rule_doc_panel.py 平移（面板行数预算），
面板每次脚本结束时经 log_operation 落一条。
"""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

logger = logging.getLogger("rule_doc_ops")
logger.propagate = False
_HANDLER_ROOT: Path | None = None


def ensure_ops_handler(root: Path) -> None:
    """按项目根注册 rule_doc_ops 文件 handler（root 变化时换绑，防重复注册）。"""
    global _HANDLER_ROOT
    if _HANDLER_ROOT == root:
        return
    if _HANDLER_ROOT is not None:
        for handler in logger.handlers[:]:
            logger.removeHandler(handler)
            handler.close()
    log_path = root / "logs" / "rule_doc_ops.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        log_path, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
    handler.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    _HANDLER_ROOT = root


def log_operation(command: str, code: int, conclusion: str) -> None:
    """一条执行记录：命令、退出码（排障用，不面向用户）、结论行。"""
    logger.info("%s → exit=%d %s", command, code, conclusion)
