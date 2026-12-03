"""PyInstaller エントリポイント。

`python -m media_presence` 相当。PyInstaller は `__main__.py` を
トップレベル `__main__` として実行し相対importが失敗するため、
パッケージの `media_presence.__main__.main` を明示的に呼ぶ。
"""
from __future__ import annotations

import sys

from media_presence.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
