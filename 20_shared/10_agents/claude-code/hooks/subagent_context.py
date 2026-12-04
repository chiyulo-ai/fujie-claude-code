# 用途：SubagentStart hook：把 baseline 開場包當 additionalContext 交給子代理（子代理收不到啟動參數注入的文字）
# 用法：由角色設定檔的 hooks.SubagentStart 呼叫；stdin 收 JSON；stdout 印 additionalContext。開場包讀 usage\bundles\baseline.md（啟動器每次啟動重組）；沒有就當場組
# 結束碼：恆 0；任何錯誤靜默放行
import importlib.util
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

CAP = 9500   # Claude Code caps additionalContext at 10,000 characters


def build_now(pp):
    path = pp.cli / 'bundle' / 'bundle.py'
    spec = importlib.util.spec_from_file_location('ai_bundle', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    res = mod.build(pp.root, 'baseline', session='subagent')
    return res['text'] if res.get('ok') else ''


def load(pp):
    f = pp.bundles / 'baseline.md'
    try:
        text = f.read_text(encoding='utf-8')
    except OSError:
        text = ''
    if not text.strip():
        text = build_now(pp)
        if text.strip():
            try:
                common.write_text(f, text)
            except OSError:
                pass
    return text


def main():
    p = common.read_input()
    if not p:
        return
    pp = common.paths()
    text = load(pp).strip()
    if not text:
        return
    if len(text) > CAP:
        text = text[:CAP].rstrip() + '\n（已截斷；全文在 20_shared\\20_work\\usage\\bundles\\baseline.md）'
    common.emit_context('SubagentStart', text)


def run():
    try:
        main()
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(run())
