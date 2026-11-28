#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""roe_apply_step2_verify.py — ROE 修复步骤2: Phase4 补丁应用后验证(ast/读回/换行/编码/与演练一致性)。"""
import ast
import hashlib
import io
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NIGHT = r"D:\workbuddyspace\tulong_daily_update.py"
BAK = r"D:\workbuddyspace\tulong_daily_update_pre_roe_20261127_042711.backup"

raw = io.open(NIGHT, "rb").read()
# 1) 编码与换行
try:
    text = raw.decode("utf-8")
    print("① UTF-8 解码: ✓")
except UnicodeDecodeError as e:
    print("① UTF-8 解码: ✗", e)
    sys.exit(3)
crlf_only = b"\r\n" in raw and raw.replace(b"\r\n", b"").count(b"\r") == 0
bom = raw.startswith(b"\xef\xbb\xbf")
print("② 换行: %s | BOM: %s" % ("纯CRLF ✓" if crlf_only else "非纯CRLF ✗", "有 ✗" if bom else "无 ✓"))
# 2) ast 编译
try:
    ast.parse(text.encode("utf-8"))
    print("③ ast 编译: ✓")
except SyntaxError as e:
    print("③ ast 编译: ✗", e)
    sys.exit(3)
# 3) 两处补丁存在
ok1 = "roe_dec = roe_f / 100.0 if roe_f is not None else None" in text
ok2 = "ep, bp, sp, roe_dec, lev, ato, pm," in text
ok3 = "ep, bp, sp, roe_f, lev, ato, pm," not in text
print("④ 补丁1(roe_dec 定义+注释): %s | 补丁2(batch 写 roe_dec): %s | 旧 roe_f 写入清除: %s" % (ok1, ok2, ok3))
# 4) 除补丁外与备份逐字节一致(仅 5 行新增/1 行替换)
bak_lines = io.open(BAK, encoding="utf-8").read().replace("\r\n", "\n").split("\n")
new_lines = text.replace("\r\n", "\n").split("\n")
diff = [i for i in range(max(len(bak_lines), len(new_lines)))
        if (bak_lines[i] if i < len(bak_lines) else None) != (new_lines[i] if i < len(new_lines) else None)]
print("⑤ 与备份差异行号: %s (预期 1188 后插入 2 注释+1 代码=3 新行, 其后行号整体+3)" % diff[:10])
print("⑥ 补丁行内容核对:", "✓" if all("量纲修复" in new_lines[i] or "roe_dec" in new_lines[i] or "已另行回填" in new_lines[i]
        for i in diff if new_lines[i].strip()) else "见上")
sys.exit(0 if (ok1 and ok2 and ok3 and crlf_only and not bom) else 3)
