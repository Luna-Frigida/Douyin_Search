# -*- coding: utf-8 -*-
"""授权模块自测：不弹界面，只跑逻辑。

    python tools/test_license.py

覆盖：机器码格式、签发-激活往返、机器不匹配、篡改、过期、时钟回拨、台账去重。
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from licensing import core  # noqa: E402
from keygen import issuer  # noqa: E402

PASSED = 0
FAILED: list[str] = []


def check(name: str, condition: bool, detail: str = ""):
    global PASSED
    if condition:
        PASSED += 1
        print(f"  ok   {name}")
    else:
        FAILED.append(f"{name} {detail}".strip())
        print(f"  FAIL {name} {detail}".strip())


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="ds_license_test_"))
    old_data_dir = core.data_dir
    old_ledger = issuer.LEDGER
    core.data_dir = lambda: (tmp / "data")  # type: ignore[assignment]
    (tmp / "data").mkdir(parents=True, exist_ok=True)
    issuer.LEDGER = tmp / "ledger.json"

    machine = core.machine_code_safe()
    other = "0123456789ABCDEF0123456789ABCDEF"

    try:
        print(f"本机机器码：{machine}")
        print("\n[1] 机器码")
        check("32 位大写十六进制", len(machine) == 32 and machine == machine.upper())
        check("机器码可规范化", core.current_machine_code() == machine)

        print("\n[2] 签发 + 激活")
        item = issuer.issue(machine, days=7, note="自测")
        check("激活码长度合理", 120 < len(item.code) < 260, str(len(item.code)))
        check("台账有 1 条", len(issuer.ledger_records()) == 1)
        status = core.activate(item.code, machine=machine)
        check("激活后有效", status.active, status.message)
        check("剩余天数为 7", status.days_left == 7, str(status.days_left))
        check("重复激活同一台仍有效", core.current_status().active)

        print("\n[3] 一码一机")
        wrong = core.evaluate(item.code, machine=other, now=int(time.time()))
        check("别的机器无效", wrong.state != "active", wrong.message)
        try:
            core.activate(item.code, machine=other)
            check("别的机器激活应失败", False)
        except core.LicenseError:
            check("别的机器激活被拒", True)

        print("\n[4] 篡改与伪造")
        body = item.code
        tampered = body[:-1] + ("A" if body[-1] != "A" else "B")
        bad = core.evaluate(tampered, machine=machine, now=int(time.time()))
        check("改一个字符即失效", bad.state != "active", bad.message)
        check(
            "乱写的码被拒",
            core.evaluate("DS1-ABCDEFGH", machine=machine, now=int(time.time())).state
            != "active",
        )

        print("\n[5] 到期")
        now = int(time.time())
        expired = issuer.issue(machine, expires_at=now + 60, note="1 分钟")
        st = core.evaluate(expired.code, machine=machine, now=now + 120)
        check("到期后失效", st.state == "expired", st.message)
        try:
            core.activate(expired.code, machine=machine, now=now + 120)
            check("过期码不能激活", False)
        except core.LicenseError:
            check("过期码激活被拒", True)

        print("\n[6] 永久授权")
        forever = issuer.issue(machine, perpetual=True, note="永久")
        st = core.evaluate(forever.code, machine=machine, now=now + 86400 * 365 * 50)
        check("永久码长期有效", st.active and st.perpetual, st.message)

        print("\n[7] 时钟回拨")
        st = core.evaluate(
            item.code, machine=machine, now=now - 86400 * 10, last_seen=now
        )
        check("时间被调早会拒绝", st.state == "clock", st.message)
        st = core.evaluate(item.code, machine=machine, now=now - 60, last_seen=now)
        check("小范围校时不受影响", st.active, st.message)

        print("\n[8] 台账")
        before = len(issuer.ledger_records())
        issuer.issue(machine, days=30)
        records = issuer.ledger_records()
        check("每次签发都记账", len(records) == before + 1)
        check(
            "许可编号不重复",
            len({r["license_id"] for r in records}) == len(records),
        )
        check("能找到该机器的历史记录", len(issuer.find_existing(machine)) == len(records))

        print("\n[9] 发码器校验")
        info = issuer.inspect(item.code, machine)
        check("自查通过", info["ok"] and info["machine_ok"], str(info))
        info = issuer.inspect(item.code, other)
        check("备注机器不符时提示", info["machine_ok"] is False)

    finally:
        core.data_dir = old_data_dir  # type: ignore[assignment]
        issuer.LEDGER = old_ledger
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n通过 {PASSED} 项，失败 {len(FAILED)} 项")
    for line in FAILED:
        print("  -", line)
    return 0 if not FAILED else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        raise SystemExit(2)
