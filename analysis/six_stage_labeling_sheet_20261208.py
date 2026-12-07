# -*- coding: utf-8 -*-
"""六阶段标注工作底稿生成器（待办④的降成本工具，零交易权）。

目的：把主人标注样本的成本降到"逐段打勾/改日期"。为 6 只已知完整周期票生成
系统自动分段的完整时间线（2023 年以来），主人只需在每段后标 ✓/✗ 并改起止日期。
票池=主人例证 3 只（海螺水泥/万向德农/日发精机）+ 当日六阶段各态代表 3 只
（四川成渝=顶部回撤例证/中远海控=上涨+顶部预警例证/恒立液压=横盘例证）。
名称校验=stock_name_lookup 断言；报告走 verify_stock_names 格式（名(码)）。
输出: reports/six_stage_labeling_worksheet_20261208.md（本地留存）
"""
import io
import sys

import sys as _sys
_sys.path.insert(0, r"D:\zcodesj\analysis")
_sys.path.insert(0, r"D:\zcodesj")
import six_stage_rules as SR  # noqa: E402

OUT = r"D:\zcodesj\reports\six_stage_labeling_worksheet_20261208.md"
SINCE = "20230101"
POOL = [("600585", "海螺水泥"), ("600371", "万向德农"), ("002520", "日发精机"),
        ("601107", "四川成渝"), ("601919", "中远海控"), ("601100", "恒立液压")]


def main():
    lines = []
    lines.append("# 六阶段标注工作底稿（2026-12-08）")
    lines.append("")
    lines.append("用法：逐段核对下面 6 只票的系统自动分段（2023 年以来），对的打 ✓，错的把起止日期改对。")
    lines.append("改完把本文件交给任意会话即可完成标注样本复核（待办④）。")
    lines.append("")
    for code, name in POOL:
        got = SR.get_name(code)
        if got != name:
            print("❌ 名称校验失败 %s: 期望 %s 实际 %s -> exit 2" % (code, name, got))
            return 2
        r = SR.analyze(code, name)
        lines.append("## %s(%s)  今日=%s" % (name, code, r["today"]["phase"]))
        lines.append("")
        lines.append("| 阶段 | 起 | 止 | 天数 | 段涨跌 | 量能注记 | 主人核 |")
        lines.append("|---|---|---|---|---|---|---|")
        for sg in r["segments"]:
            if sg["start"] < SINCE:
                continue
            lines.append("| %s | %s | %s | %d | %+.1f%% | %s |  |" % (
                sg["phase"], sg["start"], sg["end"], sg["days"], sg["ret_pct"], sg["note"]))
        lines.append("")
    lines.append("---")
    lines.append("*零交易权；分段=v1.2 冻结口径自动生成；主人只填最后一列。*")
    with io.open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("标注工作底稿完成 -> %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())