# 用途：亂碼偵測 hook（Stop）。末則回覆含長串無空白編碼時，叫 AI 不重貼、改用工具或報卡住後停手
# 用法：由角色設定檔的 hooks.Stop 呼叫；stdin 收 JSON；命中時 stdout 印 systemMessage 與 additionalContext
# 規格：https://code.claude.com/docs/en/hooks.md（2026-11-21 查；Stop 輸入含 last_assistant_message、stop_hook_active）
# 判：(1) [A-Za-z0-9+/=_-] 連續 ≥ENC_MIN 且含字母與數字；(2) 無空白、無中日韓字的連續串 ≥RUN_MIN
# 命中：stop_hook_active 為假 → additionalContext 續 1 輪＋systemMessage；為真 → 只 systemMessage（防迴圈）
# 記：<狀態夾>\garble\<session_id>.log；子代理略過
# 結束碼：恆 0；任何錯誤靜默
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

ENC_MIN = 200
RUN_MIN = 400
ENC = re.compile(r'[A-Za-z0-9+/=_\-]{%d,}' % ENC_MIN)
RUN = re.compile(r'\S{%d,}' % RUN_MIN)
CJK = re.compile(r'[　-〿぀-ヿ㐀-䶿一-鿿가-힯＀-￯]')


def find(t):
    """回傳最長可疑串長度；無則 0"""
    best = 0
    for m in ENC.finditer(t):
        s = m.group(0)
        if re.search(r'[A-Za-z]', s) and re.search(r'\d', s):
            best = max(best, len(s))
    for m in RUN.finditer(t):
        if not CJK.search(m.group(0)):
            best = max(best, len(m.group(0)))
    return best


def log(sid, n, active):
    try:
        d = common.state_dir('garble')
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, sid + '.log'), 'a', encoding='utf-8') as o:
            o.write('%s 長串 %d 字 active=%s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), n, active))
    except Exception:
        pass


def main():
    p = common.read_input()
    if not p or p.get('hook_event_name') != 'Stop' or p.get('agent_id'):
        return
    t = p.get('last_assistant_message')
    n = find(t) if isinstance(t, str) else 0
    if not n:
        return
    log(common.safe_id(p.get('session_id')) or 'unknown', n, bool(p.get('stop_hook_active')))
    warn = '亂碼偵測：上則回覆含 %d 字無空白編碼串，疑工具呼叫失敗' % n
    out = {'systemMessage': warn}
    if not p.get('stop_hook_active'):
        out['hookSpecificOutput'] = {
            'hookEventName': 'Stop',
            'additionalContext': warn + '。不得重貼該串；要做的動作改用工具呼叫，做不到則以 1 行報卡住原因後停手',
        }
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode('utf-8'))


def run():
    try:
        main()
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
