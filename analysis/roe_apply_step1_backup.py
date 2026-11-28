#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""roe_apply_step1_backup.py — ROE 修复步骤1: 备份夜间更新程序(带时间戳副本+sha256 校验)。
一次性执行件(2026-11-27 主人『现在都干』令; SOP 三百七十三方案 A 的执行前置)。"""
import hashlib
import shutil
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NIGHT = r"D:\workbuddyspace\tulong_daily_update.py"
STAMP = time.strftime("%Y%m%d_%H%M%S")
DST = r"D:\workbuddyspace\tulong_daily_update_pre_roe_%s.backup" % STAMP
shutil.copyfile(NIGHT, DST)
a = hashlib.sha256(open(NIGHT, "rb").read()).hexdigest()
b = hashlib.sha256(open(DST, "rb").read()).hexdigest()
print("备份: %s" % DST)
print("原件 sha256: %s | 备份 sha256: %s | 一致: %s" % (a[:16], b[:16], a == b))
sys.exit(0 if a == b else 3)
