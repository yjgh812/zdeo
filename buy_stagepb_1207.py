# -*- coding: utf-8 -*-
"""stage_pb_v1 方法验证买入批（主人 2026-12-05 令「模拟盘买入后验证，标注选股方法」）。

三只=双体系共振（区域扫描器 C 强势回踩池 ∩ stage_pb_v1 八层判据）：
  海油发展 600968 / 黔源电力 002039 / 华测检测 300012
各 100 股（实验臂惯例），source=manual_confirmed（主人特批通道）+ source-method stage_pb_v1（方法戳记）。
不含 --owner-approve-r37：情绪闸周一实时重判，弱档日不新开仓（体系纪律）。
"""
import io
import subprocess
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

ORDERS = [
    ('600968', '海油发展', '石油石化', '4.25'),
    ('002039', '黔源电力', '公用事业', '19.99'),
    ('300012', '华测检测', '医药生物', '15.77'),
]

def main():
    for code, name, sector, ref_price in ORDERS:
        cmd = [
            sys.executable, '-u', r'D:\zcodesj\trade_executor.py', 'buy',
            '--code', code, '--name', name,
            '--source', 'manual_confirmed', '--source-method', 'stage_pb_v1',
            '--volume', '100', '--price', ref_price, '--sector', sector,
            '--owner-approve-paper-obs',
        ]
        print('=== BUY %s %s ===' % (code, name))
        r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
        out = (r.stdout or '') + (r.stderr or '')
        # 打印关键判定行
        for line in out.splitlines():
            if any(k in line for k in ('gate_verdict', 'verdict', 'FILLED', 'submitted', 'REJECT', '订单', '委托')):
                print('  ', line.strip()[:150])
        print('   rc=%d' % r.returncode)
    print('batch done')

if __name__ == '__main__':
    main()
