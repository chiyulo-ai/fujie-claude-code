# L####：pay_guard scope_paths 的絕對路徑（L#### F05）、repeat_note 讀 block_retry_limit（F06）、root_guard 的 /c/ 轉換只在 Windows（F16）、REASON 由 ALLOW 產生（F21）
import os

import common
from conftest import load, make_card
from conftest import C_DRIVE, D_DRIVE, IDN  # noqa: E402,F401

pg = load('pay_guard')
rg = load('root_guard')


def test_scope_paths_absolute_inside_root(root, monkeypatch):
    abs_root = str(root).replace('\\', '/')
    card = make_card(root, scope='- 可寫：`%s/30_workspace/30_projects/p`、`20_shared/20_work/scratch/x`' % abs_root)
    monkeypatch.setenv('AI_CARD', str(card))
    assert pg.scope_paths(common.paths(root)) == ['30_workspace/30_projects/p', '20_shared/20_work/scratch/x']


def test_scope_paths_posix_absolute_outside_root_is_dropped(root, monkeypatch):
    card = make_card(root, scope='- 可寫：`/opt/other/thing`、`30_workspace/a`')
    monkeypatch.setenv('AI_CARD', str(card))
    assert pg.scope_paths(common.paths(root)) == ['30_workspace/a']


def test_repeat_note_follows_block_retry_limit(root, monkeypatch):
    pp = common.paths(root)
    pp.blocked.parent.mkdir(parents=True, exist_ok=True)
    pp.blocked.write_text('t\ts1\tpay_guard:push\tx\ty\tz\n', encoding='utf-8')     # 1 prior block
    monkeypatch.setattr(common, 'setting_int', lambda pp_, sid, d: 3 if sid == 'common.autonomy.block_retry_limit' else d)
    assert pg.repeat_note(pp, 's1', 'pay_guard:push') == ''                         # 2nd block < limit 3
    pp.blocked.write_text('t\ts1\tpay_guard:push\tx\ty\tz\n' * 2, encoding='utf-8')
    assert '第 3 次' in pg.repeat_note(pp, 's1', 'pay_guard:push')


def test_root_guard_drive_conversion_only_on_windows():
    got = rg.resolve('/c/x', os.getcwd())
    if os.name == 'nt':
        assert got == os.path.normcase(os.path.abspath(f'{C_DRIVE.lower()}/x'))
    else:
        assert got == os.path.normcase(os.path.abspath('/c/x'))


def test_root_guard_reason_lists_every_allow_item():
    assert all(name in rg.REASON for name in rg.ALLOW)
