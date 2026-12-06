# -*- coding: utf-8 -*-
"""qfq 库全市场覆盖审计（季度例行检查项，台账五百零七建议；只读零交易）。

方法：stock_info 按代码段（00/30/60，CONCH 宇宙）与 qfq 库 DISTINCT code 差集。
输出：各段覆盖数/缺失数/缺失清单；缺失票单独标注（退市回填线为已知缺口）。
"""
import sqlite3
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MAIN = r"D:\workbuddyspace\factor_engine\data\dragon_quant.db"
QFQ = r"D:\workbuddyspace\factor_engine\data\dragon_quant_qfq.db"

KNOWN_MISSING_00 = {"000192", "000193", "000194", "000195", "000196", "000294", "000295",
                    "000296", "000394", "000396", "000496", "000696", "000896", "000924"}

def main():
    main = sqlite3.connect(f"file:{MAIN}?mode=ro", uri=True)
    qfq = sqlite3.connect(f"file:{QFQ}?mode=ro", uri=True)
    qfqset = set(r[0] for r in qfq.execute("SELECT DISTINCT code FROM stock_daily_meta_qfq"))
    names = dict(main.execute("SELECT code, name FROM stock_info").fetchall())

    print(f"qfq 库覆盖 {len(qfqset)} 只（stock_daily_meta_qfq DISTINCT code）")
    ok = True
    for seg in ("00", "30", "60"):
        codes = [r[0] for r in main.execute(f"SELECT code FROM stock_info WHERE code LIKE '{seg}%'")]
        miss = [c for c in codes if c not in qfqset]
        known = [c for c in miss if c in KNOWN_MISSING_00]
        unknown = [c for c in miss if c not in KNOWN_MISSING_00]
        status = "OK" if not unknown else "发现新增缺口"
        if unknown:
            ok = False
        print(f"[{seg}段] 清单 {len(codes)} | 缺失 {len(miss)}（已知退市遗留 {len(known)} / **新增缺口 {len(unknown)}**）→ {status}")
        for c in unknown[:10]:
            print(f"    新缺口: {c} {names.get(c, '?')}")
        for c in miss[:5]:
            print(f"    （已知）{c} {names.get(c, '?')}")
    print()
    print("覆盖审计:", "PASS —— qfq 库对 CONCH 宇宙（00/30/60）无新增静默缺口" if ok else "FAIL —— 存在新增缺口，须排查回填")
    main.close()
    qfq.close()

if __name__ == "__main__":
    main()
