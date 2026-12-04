# launch.py card L#### D5: a reviewer that came up logs 送審 on the task card through card.py send-review; failure only warns.
import importlib.util
import shutil
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_launch import REAL, card, root  # noqa: E402,F401  (root is a fixture)

LAUNCH = Path(__file__).resolve().parents[1]
CARD_TOOL = REAL / '20_shared/30_tools/cli/card'


def load():
    spec = importlib.util.spec_from_file_location('launch_n09', LAUNCH / 'launch.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def with_card_tool(root):
    shutil.copytree(CARD_TOOL, root / '20_shared/30_tools/cli/card', ignore=shutil.ignore_patterns('tests', '__pycache__'))


def pp_of(root):
    return types.SimpleNamespace(root=root, cli=root / '20_shared/30_tools/cli')


def test_send_review_logs_on_task_card(root, capsys):
    with_card_tool(root)
    c = card(root)
    assert load().send_review(pp_of(root), {'path': c}, 'reviewer-L0002') is True
    assert '送審（reviewer-L0002）：結果檔 20_shared/20_work/cards/reviews/L0002.md' in c.read_text(encoding='utf-8')
    assert '[launch] OK 已送審：' in capsys.readouterr().out


def test_send_review_failure_only_warns(root, capsys):
    c = card(root)                      # no card tool under this root
    before = c.read_bytes()
    assert load().send_review(pp_of(root), {'path': c}, 'reviewer-L0002') is False
    out = capsys.readouterr().out
    assert '[launch] WARN 送審沒記進任務卡' in out and 'send-review' in out and '--reviewer reviewer-L0002 --apply' in out
    assert c.read_bytes() == before


@pytest.mark.parametrize('argv, sent', [
    (['reviewer', '--card', 'L0002'], True),
    (['worker', '--card', 'L0002', '--type', 'reviewer'], True),
    (['worker', '--card', 'L0002', '--type', 'builder'], False),
    (['reviewer', '--card', 'L0002', '--resume', 'abc'], False),
])
def test_main_sends_only_for_new_reviewer(root, monkeypatch, argv, sent):
    card(root)
    monkeypatch.setenv('AI_ROOT', str(root))
    mod = load()
    calls = []
    monkeypatch.setattr(mod, 'open_window', lambda *a, **k: 0)
    monkeypatch.setattr(mod, 'wait_receipt', lambda *a, **k: {'pid': 7, 'exited_at': ''})
    monkeypatch.setattr(mod, 'send_review', lambda pp, c, s: calls.append(s))
    assert mod.main(argv + ['--mode', 'console', '--no-remote']) == 0
    assert calls == (['reviewer-L0002'] if sent else [])
