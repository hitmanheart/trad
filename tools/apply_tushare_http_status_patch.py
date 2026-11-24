"""文件路径：tools/apply_tushare_http_status_patch.py
文件名：apply_tushare_http_status_patch.py
文件职责：在 Docker 构建时启用固定版 Tushare SDK 的 HTTPS 并保留 HTTP 错误。
"""

from __future__ import annotations

import logging
from hashlib import sha256
from importlib.metadata import version
from importlib.util import find_spec
from pathlib import Path

_VERSION = "1.4.29"
_ORIGINAL_SHA256 = "42323c7e7acff1b0ffce0fe5232452b70cc276c17a3f449f7f43544fd82edd3f"
_STATUS_ONLY_SHA256 = "6954781aa8a445cb6b5dc9d697a83dfb7d6ea3bc98d6bed26530ff730805557f"
_PATCHED_SHA256 = "297956f54ce7ecd9db3365dc0be8c315a5363accb9d3820acf633b920584bb55"


def patched_client_source(source: bytes) -> bytes:
    """Accept only the verified SDK source and known patch versions."""
    digest = sha256(source).hexdigest()
    if digest == _PATCHED_SHA256:
        return source
    if digest == _ORIGINAL_SHA256:
        source = source.replace(b"        if res:\n", b"        res.raise_for_status()\n        if res:\n", 1)
    elif digest != _STATUS_ONLY_SHA256:
        raise RuntimeError("Unrecognized Tushare client source; review the upstream HTTP fix before building")
    return source.replace(b"'http://api.waditu.com/dataapi'", b"'https://api.waditu.com/dataapi'", 1)


def main() -> None:
    if version("tushare") != _VERSION:
        raise RuntimeError("Unrecognized Tushare version; review the upstream HTTP fix before building")
    spec = find_spec("tushare.pro.client")
    if spec is None or spec.origin is None:
        raise RuntimeError("Tushare client source is unavailable")
    path = Path(spec.origin)
    source = path.read_bytes()
    patched = patched_client_source(source)
    if sha256(patched).hexdigest() != _PATCHED_SHA256:
        raise RuntimeError("Unexpected Tushare HTTP patch result")
    if patched != source:
        path.write_bytes(patched)
    logging.getLogger(__name__).info("Tushare %s HTTPS and HTTP status fix verified: %s", _VERSION, _PATCHED_SHA256)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
