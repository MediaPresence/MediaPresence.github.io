"""安全なログ。**個人情報・曲情報・トークンを記録しない。**

- ログには構造化イベントのみ。
- `ScrubFilter` で既知の機密キー/値パターンを `***` に置換。
- `%APPDATA%/MediaPresence/logs/mediapresence.log` ローテーション + stderr。
"""
from __future__ import annotations

import logging
import os
import re
from logging.handlers import RotatingFileHandler

from .config import app_data_dir

SENSITIVE_KEYS = (
    "token", "secret", "password", "authorization", "access_token",
    "client_secret", "api_key", "apikey", "bearer",
)

# 値のマスキング（トークン様/長い文字列は最低限）
_TOKEN_RE = re.compile(r"(?i)(token|secret|bearer|authorization)\s*[:=]\s*\S+")

# ログに出さないフィールド名（曲情報などはそもそも記録しない運用）
_REDACT_KEYS = SENSITIVE_KEYS


class ScrubFilter(logging.Filter):
    """メッセージ中の機密らしき `key: value` を伏せる。"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001
            return True
        scrubbed = _TOKEN_RE.sub(lambda m: m.group(1) + ": ***", msg)
        for key in _REDACT_KEYS:
            scrubbed = re.sub(rf"(?i)\b{re.escape(key)}\b(\s*[:=]\s*)\S+", rf"{key}\1***", scrubbed)
        if scrubbed != msg:
            record.msg = scrubbed
            record.args = ()
        return True


def setup_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, str(level).upper(), logging.INFO))

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    scrub = ScrubFilter()

    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    stream.addFilter(scrub)
    root.addHandler(stream)

    try:
        log_dir = os.path.join(app_data_dir(), "logs")
        os.makedirs(log_dir, exist_ok=True)
        file_handler = RotatingFileHandler(
            os.path.join(log_dir, "mediapresence.log"),
            maxBytes=512 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(fmt)
        file_handler.addFilter(scrub)
        root.addHandler(file_handler)
    except Exception:  # noqa: BLE001 - ログファイル失敗は致命ではない
        pass
