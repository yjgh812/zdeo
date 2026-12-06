# -*- coding: utf-8 -*-
"""
score_weight_tier_shadow fixture 数学测试(2026-10-16)
覆盖: 带权边界(含等值)/归一化/切点零前视+守卫/链式超额闭式对照/门限与kill粘滞/prereg参数装载。
纯函数直测, 零 DB/零子进程/零交易权。全过 exit 0, 任一失败 exit 2。
"""
import sys, json

sys.path.insert(0, r"D:\zcodesj")
import score_weight_tier_shadow as swt

W = {"high": 1.5, "mid": 1.0, "low": 0.5}
errs = []

# T1 带权边界: s==hi 归高带, s==lo 归低带; Σ=1; 单调
batch = [{"code": "A", "score": 0.999, "name": "甲", "close0": 10.0},
         {"code": "B", "score": 0.995, "name": "乙", "close0": 20.0},   # ==hi → 高带
         {"code": "C", "score": 0.993, "name": "丙", "close0": 5.0},    # 中带
         {"code": "D", "score": 0.991, "name": "丁", "close0": 8.0},    # ==lo → 低带
         {"code": "E", "score": 0.982, "name": "戊", "close0": 3.0}]
w = swt.compute_weights(batch, 0.991, 0.995, W)
if abs(sum(w.values()) - 1.0) > 1e-12:
    errs.append(f"T1 Σw={sum(w.values())} != 1")
if not (w["A"] > w["C"] > w["D"] > 0 and abs(w["A"] - w["B"]) < 1e-12):
    errs.append(f"T1 带权单调/等值边界失败: {w}")
exp = {"A": 1.5, "B": 1.5, "C": 1.0, "D": 0.5, "E": 0.5}
tot = sum(exp.values())
if any(abs(w[c] - exp[c] / tot) > 1e-12 for c in exp):
    errs.append(f"T1 权重值与闭式不符: {w}")

# T2 切点: 零前视(当月剔除) + 分位位置 + 底史守卫
hist = {"202501": [0.98] * 200, "202502": [0.99] * 200, "202503": [1.0] * 200,
        "202611": [0.5] * 500}  # 当月=202611 必须0贡献
lo, hi, n = swt.cuts_from_prior(hist, "202611")
if n != 600 or lo != 0.99 or hi != 1.0:  # sorted[200]=0.99, sorted[400]=1.0
    errs.append(f"T2 切点/池数错: lo={lo} hi={hi} n={n}")
try:
    swt.cuts_from_prior({"202501": [0.99] * 10}, "202611")
    errs.append("T2 底史<300 未 fail-closed")
except SystemExit:
    pass

# T3 链式超额: 闭式对照 Π(1+x)-1
series = [0.001, -0.002, 0.0035, 0.0002]
closed = 1.0
for x in series:
    closed *= (1 + x)
closed -= 1
if abs(swt.chain(series) - closed) > 1e-15:
    errs.append("T3 链式与闭式不符")

# T4 门限: G1 武装日/阈值, G2/G3 触发与粘滞(kill_flags 传入保持 True)
params = {"window_days": 60, "gates": {"g1_promote_cum_pp": 1.0, "g2_kill_roll20_pp": -1.5,
                                        "g3_kill_roll40_pp": -1.0}}
g = swt.gates_state(59, 0.02, -0.001, -0.005, {}, params)
if g["G1_promote"]["armed"] or g["G1_promote"]["pass"]:
    errs.append("T4 G1 未满窗口不应武装")
g = swt.gates_state(60, 0.02, -0.001, -0.005, {}, params)
if not (g["G1_promote"]["armed"] and g["G1_promote"]["pass"]):
    errs.append("T4 G1 满窗+2%应 pass")
g = swt.gates_state(30, 0.0, -0.02, -0.005, {}, params)
if not g["G2_kill"]["triggered"] or g["G3_kill"]["triggered"]:
    errs.append(f"T4 G2 应触发/G3 不应: {g}")
g = swt.gates_state(30, 0.0, -0.001, -0.005, {"G3": "20261020"}, params)  # 历史kill粘滞
if not g["G3_kill"]["triggered"]:
    errs.append("T4 kill 粘滞失败")

# T5 prereg 参数装载(真件集成): 必需字段齐 + 权重和恒定
p = swt.load_params()
if not all(k in p for k in ("weights", "activation_since", "window_days", "gates", "window_hard_cap")):
    errs.append("T5 prereg 必需字段缺失")
if abs(sum(p["weights"].values()) - 3.0) > 1e-9:
    errs.append("T5 权重基准和!=3.0")

if errs:
    print("❌ fixture 失败:")
    for e in errs:
        print("  ", e)
    sys.exit(2)
print("✅ fixture 全过: T1 带权边界+归一化 / T2 切点零前视+守卫 / T3 链式闭式 / T4 门限+粘滞 / T5 prereg 装载")
