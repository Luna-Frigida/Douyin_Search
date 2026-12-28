# -*- coding: utf-8 -*-
"""生成/轮换授权密钥对。

用法：

    python tools/gen_keys.py            # 首次生成（已有密钥会拒绝）
    python tools/gen_keys.py --force    # 强制新建一把钥匙（旧激活码全部失效）
    python tools/gen_keys.py --show     # 只看当前公钥指纹

生成结果：

    licensing/public_key.py              公钥，随客户端 exe 一起发布
    keygen/keys/ed25519_private.hex      私钥，只留在发码器这台机器上

私钥一旦泄露，别人就能自己签发激活码，所以：
  * 私钥文件绝对不要提交到 Git（.gitignore 已排除）；
  * 不要把发码器整个目录发给别人；
  * 备份私钥，丢了就再也发不出用同一把钥匙签的激活码。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from licensing import crypto  # noqa: E402

PUBLIC_MODULE = ROOT / "licensing" / "public_key.py"
PRIVATE_FILE = ROOT / "keygen" / "keys" / "ed25519_private.hex"

_TEMPLATE = '''# -*- coding: utf-8 -*-
"""客户端内置的公钥。由 tools/gen_keys.py 自动生成，请勿手改。

这里只有公钥，可以随 exe 公开分发；私钥保存在发码器的 keygen/keys/ 下，
不会进入客户端。
"""

from __future__ import annotations

# {comment}
KEY_ID = {key_id}

PUBLIC_KEYS: dict[int, str] = {{
{entries}
}}


def public_hex(key_id: int) -> str | None:
    return PUBLIC_KEYS.get(int(key_id))


def fingerprint(key_id: int | None = None) -> str:
    value = PUBLIC_KEYS.get(KEY_ID if key_id is None else int(key_id))
    return crypto_fingerprint(value) if value else ""


def crypto_fingerprint(public: str) -> str:
    import hashlib

    return hashlib.sha256(bytes.fromhex(public)).hexdigest().upper()[:16]
'''


def _load_existing() -> dict[int, str]:
    if not PUBLIC_MODULE.exists():
        return {}
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("_pk_tmp", PUBLIC_MODULE)
        if spec is None or spec.loader is None:
            return {}
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return {int(k): str(v) for k, v in getattr(module, "PUBLIC_KEYS", {}).items()}
    except Exception:  # noqa: BLE001
        return {}


def _write_module(keys: dict[int, str], key_id: int):
    entries = "\n".join(f"    {kid}: {hexval!r}," for kid, hexval in sorted(keys.items()))
    comment = f"当前用于签发的密钥编号：{key_id}"
    PUBLIC_MODULE.write_text(
        _TEMPLATE.format(key_id=key_id, entries=entries, comment=comment),
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="生成离线授权用的 Ed25519 密钥对")
    parser.add_argument("--force", action="store_true", help="已有密钥也强制新建")
    parser.add_argument("--key-id", type=int, default=0, help="指定位编号，默认自动取下一个")
    parser.add_argument("--show", action="store_true", help="只显示当前公钥")
    args = parser.parse_args()

    existing = _load_existing()

    if args.show:
        if not existing:
            print("还没有生成密钥，先运行 python tools/gen_keys.py")
            return 1
        for kid, value in sorted(existing.items()):
            print(f"key_id={kid}  fingerprint={crypto.fingerprint(value)}  public={value}")
        print(f"私钥文件：{PRIVATE_FILE}（存在：{PRIVATE_FILE.exists()}）")
        return 0

    if PRIVATE_FILE.exists() and not args.force:
        print(f"私钥已存在：{PRIVATE_FILE}")
        print("如果只是想看公钥，用 --show；确实要换钥匙请加 --force（旧激活码会全部失效）")
        return 1

    if PRIVATE_FILE.exists() and args.force:
        print("警告：将新建密钥，之前发出去的所有激活码都会失效。")

    key_id = args.key_id or (max(existing) + 1 if existing else 1)
    seed = crypto.generate_seed()
    public = crypto.public_from_seed(seed)

    PRIVATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    PRIVATE_FILE.write_text(seed.hex(), encoding="utf-8")

    existing[key_id] = public.hex()
    _write_module(existing, key_id)

    print(f"已生成密钥 key_id={key_id}")
    print(f"  公钥指纹：{crypto.fingerprint(public.hex())}")
    print(f"  公钥写入：{PUBLIC_MODULE}")
    print(f"  私钥写入：{PRIVATE_FILE}")
    print("请备份私钥，并确认它没有进入 Git 仓库。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
