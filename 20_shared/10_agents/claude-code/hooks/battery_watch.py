# 用途：電量監看 hook（UserPromptSubmit、PostToolUse）。危險才提示，平時不輸出
# 用法：由角色設定檔的 hooks.UserPromptSubmit 呼叫；stdin 收 JSON；危險時 stdout 印 additionalContext
# 判定：用電池 ≤ machines.laptop.battery_floor（20%）危險；插電仍淨耗連續 ≥5 分＝耗大於充；插電低於門檻且淨充 <5W＝充太慢
# 資訊行「用電池 <40%」只在 machines.laptop.battery_info_line 為 true 時印；數值讀 machines.laptop.battery_alert
# 省 token：同一提示 10 分內不重複；讀數 60 秒內重用（讀 1 次約 1.4 秒）
# 狀態：<狀態夾>\battery\state.json；可刪，下次自建；env CC_BATTERY_STATE 可覆寫
# CLI 測試：python battery_watch.py --dry-run [--state <json>] [--fake "online,pct,net_mW"]
# 結束碼：恆 0；任何錯誤靜默；子代理不輸出；平台：只 Windows（powershell＋WMI），Mac、Linux 讀不到電量、不提示
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

CACHE_SEC = 60
WINDOW_SEC = 15 * 60
NEG_MIN_SEC = 5 * 60
ALERT_GAP_SEC = 10 * 60
LOW_PCT = 40
CRIT_PCT = 20
SLOW_MW = 5000
INFO_LINE = False


def defaults():
    return {'low': LOW_PCT, 'crit': CRIT_PCT, 'slow': SLOW_MW, 'neg': NEG_MIN_SEC, 'gap': ALERT_GAP_SEC,
            'cache': CACHE_SEC, 'window': WINDOW_SEC, 'info': INFO_LINE}


def load_cfg():
    """Thresholds from settings machines.laptop.battery_floor / battery_alert / battery_info_line; module defaults otherwise."""
    cfg = defaults()
    try:
        pp = common.paths()
        a = common.get_setting(pp, 'machines.laptop.battery_alert', None)
        if isinstance(a, dict):
            for k, key in (('low', 'info_below_pct'), ('crit', 'warn_below_pct'), ('slow', 'slow_charge_mw'),
                           ('gap', 'alert_gap_seconds'), ('neg', 'drain_min_seconds'), ('cache', 'cache_seconds'),
                           ('window', 'window_seconds')):
                if isinstance(a.get(key), (int, float)) and not isinstance(a.get(key), bool):
                    cfg[k] = a[key]
        floor = common.get_setting(pp, 'machines.laptop.battery_floor', None)
        if isinstance(floor, (int, float)) and not isinstance(floor, bool):
            cfg['crit'] = floor
        info = common.get_setting(pp, 'machines.laptop.battery_info_line', None)
        if isinstance(info, bool):
            cfg['info'] = info
    except Exception:
        pass
    return cfg

PS = ("$b=Get-CimInstance -Namespace root\\wmi -ClassName BatteryStatus;"
      "$f=(Get-CimInstance -Namespace root\\wmi -ClassName BatteryFullChargedCapacity).FullChargedCapacity;"
      "'{0},{1},{2},{3},{4}' -f [int]$b.PowerOnline,[int]$b.Charging,$b.ChargeRate,$b.DischargeRate,"
      "[math]::Round(100*$b.RemainingCapacity/$f)")


def read_now():
    out = subprocess.run(['powershell', '-NoProfile', '-Command', PS],
                         capture_output=True, text=True, timeout=4).stdout.strip()
    online, charging, cr, dr, pct = (int(x) for x in out.split(','))
    return {'t': time.time(), 'online': online, 'pct': pct, 'net': cr if charging else -dr}


def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get('samples'), list):
            return d
    except (OSError, ValueError):
        pass
    return {'samples': [], 'alert_t': 0, 'alert_msg': ''}


def judge(samples, cfg=None):
    cfg = cfg or defaults()
    s = samples[-1]
    if not s['online']:
        if s['pct'] <= cfg['crit']:
            return f"WARN: 電量 {s['pct']}%，未插電，危險；請插電"
        if cfg['info'] and s['pct'] < cfg['low']:
            return f"電量 {s['pct']}%，未插電"
        return ''
    neg_start = None
    for x in reversed(samples):
        if x['online'] and x['net'] < 0:
            neg_start = x['t']
        else:
            break
    if neg_start is not None and s['t'] - neg_start >= cfg['neg']:
        return f"WARN: 插電中仍耗大於充 {s['net']/1000:+.1f}W 已 {int((s['t']-neg_start)/60)} 分，電量 {s['pct']}%"
    if s['pct'] < cfg['crit'] and s['net'] < cfg['slow']:
        return f"WARN: 電量 {s['pct']}%，插電淨充僅 {s['net']/1000:+.1f}W，充太慢"
    return ''


def check(path, fake=None, dry=False, now=None, cfg=None):
    """回傳要輸出的 1 行或 ''；更新狀態檔"""
    cfg = cfg or defaults()
    now = now or time.time()
    st = load(path)
    samples = st['samples']
    if fake:
        samples.append({'t': now, 'online': fake[0], 'pct': fake[1], 'net': fake[2]})
    elif not samples or now - samples[-1]['t'] >= cfg['cache']:
        samples.append(read_now())
    samples = [x for x in samples if samples[-1]['t'] - x['t'] <= cfg['window']]
    st['samples'] = samples
    msg = judge(samples, cfg)
    s = samples[-1]
    if dry:
        msg = msg or f"OK: {'插電' if s['online'] else '電池'} {s['pct']}% 淨 {s['net']/1000:+.1f}W"
    elif msg:
        key = msg.split('，')[0]
        if key == st.get('alert_msg') and now - st.get('alert_t', 0) < cfg['gap']:
            msg = ''
        else:
            st['alert_t'], st['alert_msg'] = now, key
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(st, f)
    return msg


def main(argv):
    path = os.environ.get('CC_BATTERY_STATE') or common.state_dir('battery', 'state.json')
    if '--state' in argv:
        path = argv[argv.index('--state') + 1]
    if '--dry-run' in argv or '--fake' in argv:
        fake = tuple(int(x) for x in argv[argv.index('--fake') + 1].split(',')) if '--fake' in argv else None
        msg = check(path, fake, '--dry-run' in argv, cfg=load_cfg())
        if msg:
            print(msg)
        return
    p = common.read_input()
    if not p or common.is_subagent(p):
        return
    msg = check(path, cfg=load_cfg())
    if msg:
        common.emit_context(p.get('hook_event_name', 'PostToolUse'), '電量提示：' + msg)


def run():
    try:
        main(sys.argv[1:])
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
