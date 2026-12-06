# Worker and reviewer get the silent rule every turn; the final-reply shape comes from settings.
import json

import pytest

import common
from conftest import run_script


def ctx(out):
    return json.loads(out)['hookSpecificOutput']['additionalContext']


def put_format(root, fmt):
    d = root / '10_rulebook' / '50_settings' / 'common'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'reply.json').write_text(json.dumps({'common.reply.worker_final_format': fmt}, ensure_ascii=False), encoding='utf-8')


def test_constants():
    assert common.SILENT_RULE_ROLES == ('worker', 'reviewer')
    assert common.FINAL_FORMAT_KEY == 'common.reply.worker_final_format'
    assert "The user hasn't heard from you" in common.SILENT_RULE and '\n' not in common.SILENT_RULE


@pytest.mark.parametrize('role', ['worker', 'reviewer'])
def test_worker_gets_rule_with_format(root, role):
    put_format(root, 'HH:mm <事> 已結案｜Next：無')
    text = ctx(run_script('turn_line', {'prompt': 'x'}, {'AI_ROLE': role})[1])
    assert common.SILENT_RULE + '：HH:mm <事> 已結案｜Next：無' in text and '\n' not in text


def test_worker_without_setting_gets_rule_only(root):
    text = ctx(run_script('turn_line', {'prompt': 'x'}, {'AI_ROLE': 'worker'})[1])
    assert text.endswith(common.SILENT_RULE) or (common.SILENT_RULE + '｜') in text


@pytest.mark.parametrize('role', ['lead', 'sub-lead', ''])
def test_other_roles_get_no_rule(root, role):
    put_format(root, 'HH:mm')
    assert common.SILENT_RULE not in ctx(run_script('turn_line', {'prompt': 'x'}, {'AI_ROLE': role})[1])
