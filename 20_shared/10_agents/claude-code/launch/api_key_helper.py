# 用途：Claude Code 的 apiKeyHelper。執行時讀帳密夾的 API 金鑰檔，只把值印到 stdout 給 Claude Code；不寫檔、不寫 log、不進環境變數
# 用法：由 launch.py --billing api 寫進該 session 設定檔的 apiKeyHelper 呼叫；python api_key_helper.py [--key-file <路徑>]（--key-file 只給測試用）
# 結束碼：0 印出金鑰｜1 金鑰檔不在、讀不到或是空的（stderr 只寫路徑，不寫值；Claude Code 會報 apiKeyHelper 失敗、請求停下）
import argparse
import sys
from pathlib import Path

TOOL = 'api_key_helper'
KEY_FILE = '20_shared/40_identity/10_使用者/40_API金鑰/anthropic-key.txt'   # same key file as clean_review.py; the user writes it (sc-07)


def find_root(start):
    for d in [start] + list(start.parents):
        if (d / '10_rulebook').is_dir() and (d / '20_shared').is_dir():
            return d
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(prog=TOOL)
    ap.add_argument('--key-file', help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.key_file:
        path = Path(a.key_file).resolve()
    else:
        root = find_root(Path(__file__).resolve().parent)
        if not root:
            sys.stderr.write('[%s] FAIL 找不到根目錄\n' % TOOL)
            return 1
        path = root / KEY_FILE
    try:
        value = path.read_text(encoding='utf-8-sig').strip()
    except OSError:
        value = ''
    if not value or '\n' in value:
        sys.stderr.write('[%s] FAIL 金鑰檔不在、讀不到、是空的或不只 1 行：%s\n' % (TOOL, path))
        return 1
    sys.stdout.write(value)
    return 0


if __name__ == '__main__':
    sys.exit(main())
