#!/usr/bin/env python3
"""Self-check for the scripts in this folder: python3 scripts/test_build_report.py"""
import json
import os
import shutil
import struct
import sys
import tempfile
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.dont_write_bytecode = True  # keep __pycache__ out of the skill folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_report import ManifestError, build  # noqa: E402
import run as e2e_run  # noqa: E402
from android_steps import parse, pick, shell_text  # noqa: E402
from ios_steps import collect  # noqa: E402


def png(path, w, h):
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    raw = b''.join(b'\x00' + b'\xff\x00\x00' * w for _ in range(h))
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


def run(tmp, manifest):
    mp = os.path.join(tmp, 'manifest.json')
    json.dump(manifest, open(mp, 'w'))
    out = os.path.join(tmp, 'out', 'Demo test - LOCAL.html')
    build(mp, out)
    return open(out, encoding='utf-8').read()


def expect_error(tmp, manifest, needle):
    try:
        run(tmp, manifest)
    except ManifestError as err:
        assert needle in str(err), f'expected {needle!r} in {err}'
        return
    raise AssertionError(f'expected an error mentioning {needle!r}')


def main():
    tmp = tempfile.mkdtemp()
    png(os.path.join(tmp, 'desk.png'), 64, 40)   # 1280x800 viewport at 1/20 scale
    png(os.path.join(tmp, 'phone.png'), 39, 84)  # 390x840
    desk = {'src': 'desk.png', 'label': 'Desktop 1280', 'viewport': {'w': 1280, 'h': 800},
            'marks': [{'x': 320, 'y': 200, 'w': 128, 'h': 40}]}
    base = {'title': 'Demo <test>', 'env': 'local', 'base_url': 'http://localhost:3000', 'commit': 'abc1234',
            'summary': 'Adds a thing.', 'console_errors': [], 'failed_requests': ['GET /api/x 500'],
            'steps': [
                {'title': 'Home loads', 'status': 'pass', 'url': 'http://localhost:3000/',
                 'shots': [desk, {'src': 'phone.png', 'label': 'Phone 390', 'viewport': {'w': 390, 'h': 840}}],
                 'proof': 'GET / 200'},
                {'title': 'Save works', 'status': 'FAIL', 'caption': 'Clicked Save',
                 'shots': [{**desk, 'label': 'After'}, {**desk, 'label': 'Before', 'marks': []}]},
                {'title': 'Info only', 'status': 'NOTE'},
            ]}

    page = run(tmp, base)
    assert '<strong>FAIL</strong><span>1 passed, 1 failed, 1 note</span>' in page, 'banner counts'
    assert 'class="banner fail"' in page
    assert 'data:image/png;base64,' in page and 'src="desk.png"' not in page, 'images embedded'
    assert 'left:25.000%;top:25.000%;width:10.000%;height:5.000%' in page, 'mark as percentages'
    assert 'Demo &lt;test&gt;' in page and 'Demo <test>' not in page, 'escaped'
    assert page.index('>Before<') < page.index('>After<'), 'before renders left of after'
    assert 'GET /api/x 500' in page and 'Console errors (0)' in page and 'class="none">none' in page
    assert 'http' not in page.split('<style>')[1].split('</style>')[0], 'no external resources in CSS'

    ok = {**base, 'steps': [base['steps'][0]]}
    assert '<strong>PASS</strong><span>1 passed, 0 failed</span>' in run(tmp, ok)

    assert 'Base URL' in page and 'Console errors (0)' in page and '>Device<' not in page, 'web meta unchanged'

    # A mobile run that could not go on: BLOCKED banner, device and build in the meta, app log heading.
    png(os.path.join(tmp, 'ios.png'), 67, 146)  # a 402x874 pt screen at 1/6 scale
    ios = {'src': 'ios.png', 'label': 'iPhone 17 Pro · iOS 26.4 · Simulator', 'viewport': {'w': 402, 'h': 874},
           'marks': [{'x': 20, 'y': 437, 'w': 362, 'h': 44}]}
    mobile = {k: v for k, v in base.items() if k != 'base_url'}
    mobile.update(device='iPhone 17 Pro · iOS 26.4 · Simulator', build='Debug, dev server',
                  console_errors=['app crashed'],
                  steps=[{'title': 'Opens', 'status': 'PASS', 'shots': [ios]},
                         {'title': 'Find the plugged-in phone', 'status': 'blocked', 'caption': 'No iPhone found.'}])
    page = run(tmp, mobile)
    assert '<strong>BLOCKED</strong><span>1 passed, 0 failed, 1 blocked</span>' in page, 'blocked banner'
    assert 'class="banner blocked"' in page and 'class="step blocked"' in page
    assert '<dt>Device</dt><dd>iPhone 17 Pro · iOS 26.4 · Simulator</dd>' in page and '<dt>Build</dt>' in page
    assert 'Base URL' not in page and 'App log errors (1)' in page, 'mobile meta and log heading'
    assert '--r:0.4600' in page and 'top:50.000%' in page, 'portrait shot capped, marks in points'
    assert 'Failed network requests (1)' in page
    unchecked = run(tmp, {k: v for k, v in mobile.items() if k != 'failed_requests'})
    assert 'Failed network requests (not collected)' in unchecked and 'class="none">none' not in unchecked, \
        'a list nobody collected never reads as clean'
    failed_and_blocked = {**mobile, 'steps': mobile['steps'] + [{'title': 'y', 'status': 'FAIL'}]}
    assert '<strong>FAIL</strong>' in run(tmp, failed_and_blocked), 'a failure outranks blocked'

    bad_status = {**base, 'steps': [{'title': 'x', 'status': 'MAYBE'}]}
    expect_error(tmp, bad_status, "status 'MAYBE' must be one of PASS, FAIL, NOTE, BLOCKED")
    expect_error(tmp, {**base, 'steps': [{'title': 'x', 'status': 'PASS', 'shots': [{'src': 'nope.png'}]}]},
                 'image not found')
    expect_error(tmp, {**base, 'steps': [{'title': 'x', 'status': 'PASS',
                                          'shots': [{'src': 'desk.png', 'marks': [{'x': 1, 'y': 1, 'w': 1, 'h': 1}]}]}]},
                 'need "viewport"')
    expect_error(tmp, {**base, 'steps': [{'title': 'x', 'status': 'PASS',
                                          'shots': [{**desk, 'viewport': {'w': 1280, 'h': 4000}}]}]},
                 'marks would be misplaced')
    expect_error(tmp, {k: v for k, v in base.items() if k != 'env'}, 'missing "env"')
    expect_error(tmp, {**base, 'steps': [{'title': 'x', 'status': 'PASS',
                                          'shots': [{**desk, 'marks': [{'x': 10, 'y': 820, 'w': 50, 'h': 20}]}]}]},
                 'outside the 1280x800 screenshot')
    check_stats(tmp, base)
    check_token_reader(Path(tmp) / 'projects')
    check_finish_and_index(Path(tmp))
    check_mobile_steps(Path(tmp))
    shutil.rmtree(tmp)
    print('ok: self-check passed')


def check_stats(tmp, base):
    stats = {'started': '2026-12-21T14:30:00+08:00', 'ended': '2026-12-21T14:36:12+08:00', 'duration_s': 372,
             'input_tokens': 2000, 'cache_write_tokens': 20000, 'cache_read_tokens': 162000, 'output_tokens': 0,
             'cost_usd': 0.4123, 'tool_calls': 38}
    page = run(tmp, {**base, 'stats': stats})
    assert '<p class="stats">⏱ 6m 12s (14:30–14:36) · 184k tokens (162k cached) · ~$0.41 est. · 38 tool calls</p>' in page, 'stats line'
    no_tokens = {k: stats[k] for k in ('started', 'ended', 'duration_s')}
    assert '⏱ 6m 12s (14:30–14:36) · tokens: not available on this tool</p>' in run(tmp, {**base, 'stats': no_tokens})
    unknown_cost = {**stats, 'cost_usd': None}
    assert '(162k cached) · 38 tool calls' in run(tmp, {**base, 'stats': unknown_cost}), 'no cost for an unknown model'
    assert 'class="stats"' not in run(tmp, base), 'no stats, no line'


def check_token_reader(projects):
    started = datetime.now(timezone.utc) - timedelta(seconds=5)
    run_id = f'e2e-run-{started:%Y%m%dT%H%M%SZ}-feedbeef'
    usage = lambda i, w, r, o, **x: {'input_tokens': i, 'cache_creation_input_tokens': w,
                                      'cache_read_input_tokens': r, 'output_tokens': o, **x}
    msg = lambda mid, model, u, *blocks: {'type': 'assistant', 'timestamp': '2026-12-21T10:00:01Z', 'message': {
        'id': mid, 'model': model, 'usage': u, 'content': [{'type': t, 'id': i} for t, i in blocks]}}
    marker = {'type': 'user', 'timestamp': '2026-12-21T10:00:00Z', 'message': {
        'content': [{'type': 'tool_result', 'content': f'{run_id} start ...'}]}}
    write = lambda path, *rows: (path.parent.mkdir(parents=True, exist_ok=True),
                                 path.write_text(''.join(json.dumps(r) + '\n' for r in rows)))
    b = usage(10, 100, 1000, 50, cache_creation={'ephemeral_1h_input_tokens': 0})
    write(projects / 'proj' / 'sess.jsonl',
          msg('before', 'claude-opus-5-5', usage(9999, 9999, 9999, 9999), ('tool_use', 't0')),  # before the marker
          marker,
          msg('B', 'claude-opus-5-5', b, ('thinking', None)),  # one API message, written as two lines
          msg('B', 'claude-opus-5-5', b, ('tool_use', 't1')),
          {'type': 'assistant', 'message': {'id': 'S', 'model': '<synthetic>', 'usage': usage(1, 1, 1, 1)}},
          msg('C', 'claude-opus-5-5', usage(5, 0, 2000, 20), ('tool_use', 't2')))
    sub = projects / 'proj' / 'sess' / 'subagents'
    write(sub / 'agent-x.jsonl', msg('D', 'claude-haiku-5-5', usage(1, 0, 500, 5), ('tool_use', 't3')))
    (sub / 'agent-x.meta.json').write_text(json.dumps({'toolUseId': 't2'}))  # spawned during the run: counted
    write(sub / 'agent-y.jsonl', msg('E', 'claude-opus-5-5', usage(7777, 0, 0, 7777)))
    (sub / 'agent-y.meta.json').write_text(json.dumps({'toolUseId': 't0'}))  # spawned before the run: not counted
    later = {**marker, 'timestamp': '2026-12-21T11:00:00Z'}
    write(projects / 'proj' / 'other.jsonl', later, msg('F', 'claude-opus-5-5', usage(8888, 0, 0, 8888)))

    got = e2e_run.claude_code(run_id, started, projects, session=None)
    assert got and {k: got[k] for k in ('input_tokens', 'cache_write_tokens', 'cache_read_tokens', 'output_tokens',
                                        'model_calls', 'tool_calls')} == {
        'input_tokens': 16, 'cache_write_tokens': 100, 'cache_read_tokens': 3500, 'output_tokens': 75,
        'model_calls': 3, 'tool_calls': 3}, f'token sums: {got}'
    # opus 5.5: 10*4 + 100*5 + 1000*0.2 + 50*20 and 5*4 + 2000*0.2 + 20*20; haiku 5.5: 1*0.1 + 500*0.01 + 5*0.5
    assert got['cost_usd'] == round((1740 + 820 + 7.6) / 1e6, 4) and got['models'] == ['claude-haiku-5-5', 'claude-opus-5-5']
    assert e2e_run.claude_code(run_id, started, projects, session='sess')['model_calls'] == 3, 'session id narrows the search'
    assert e2e_run.claude_code('e2e-run-nope', started, projects, session=None) is None, 'no marker, no tokens'
    write(sub / 'agent-x.jsonl', msg('D', 'claude-unknown-9', usage(1, 0, 500, 5)))
    assert e2e_run.claude_code(run_id, started, projects, session=None)['cost_usd'] is None, 'unknown model: no cost'
    assert e2e_run.message_cost('claude-opus-5-5', usage(0, 0, 0, 1000, speed='fast')) == 0.04, 'fast mode is 2x'


def check_finish_and_index(tmp):
    root = tmp / 'reports'
    started = datetime.now(timezone.utc) - timedelta(seconds=75)
    run_id = f'e2e-run-{started:%Y%m%dT%H%M%SZ}-0badcafe'
    work = tmp / f'{run_id}-abc'
    (work / 'shots').mkdir(parents=True)
    png(str(work / 'shots' / 'a.png'), 64, 40)
    manifest = {'title': 'Checkout: pay/confirm', 'env': 'staging', 'base_url': 'https://staging.example.com',
                'steps': [{'title': 'Pay', 'status': 'PASS', 'shots': [{'src': 'shots/a.png'}]},
                          {'title': 'Info', 'status': 'NOTE'}]}
    (work / 'manifest.json').write_text(json.dumps(manifest))
    out, stats = e2e_run.finish(run_id, str(work / 'manifest.json'), root=root, readers=[lambda *a: None])
    local = started.astimezone()
    assert out == root / 'staging.example.com' / f'{local:%Y-%m-%d %H%M} Checkout- pay-confirm - STAGING - PASS.html', out
    assert 'tokens: not available on this tool' in out.read_text() and 70 <= stats['duration_s'] <= 120
    assert not work.exists(), 'working folder deleted'
    rec = json.loads((root / 'runs.jsonl').read_text())
    assert (rec['project'], rec['outcome'], rec['passed'], rec['notes'], rec['screenshots'], rec['output_tokens'] if 'output_tokens' in rec else None) == (
        'staging.example.com', 'PASS', 1, 1, 1, None), rec

    # An older run filed elsewhere, with tokens, appended later: the index still lists newest first.
    other = {**rec, 'date': '2020-01-02T03:04:05+00:00', 'feature': 'Older <run>', 'report': '/elsewhere/Old run.html',
             'input_tokens': 1000, 'cache_write_tokens': 0, 'cache_read_tokens': 9000, 'output_tokens': 400,
             'cost_usd': 0.0123, 'tool_calls': 4, 'outcome': 'FAIL'}
    with open(root / 'runs.jsonl', 'a') as f:
        f.write(json.dumps(other) + '\n')
    e2e_run.write_index(root)
    index = (root / 'index.html').read_text()
    assert index.index('Checkout: pay/confirm') < index.index('Older &lt;run&gt;'), 'newest first, escaped'
    assert f'href="staging.example.com/{local:%Y-%m-%d}%20' in index, 'relative link inside the reports folder'
    assert 'href="file:///elsewhere/Old%20run.html"' in index, 'absolute link outside it'
    assert '<td>10k</td><td>9k</td><td>~$0.01</td><td>4</td>' in index and '<td>—</td><td>—</td><td>—</td><td>—</td>' in index
    assert '2 runs, newest first' in index


def check_mobile_steps(tmp):
    node = lambda b, text='', click='false': f'<node text="{text}" content-desc="" class="V" clickable="{click}" focused="false" bounds="{b}"/>'
    nodes = parse('<hierarchy>' + node('[0,0][100,200]', click='true') + node('[10,10][90,50]', click='true')
                  + node('[20,20][60,40]', 'Save &amp; close') + node('[0,0][0,0]', 'Hidden') + '</hierarchy>')
    assert pick(nodes, 'Save & close')['box'] == (10, 10, 90, 50), 'the smallest clickable box around the words'
    twice = parse('<hierarchy>' + node('[0,0][100,200]', click='true') + node('[10,10][90,30]', 'Sign in')
                  + node('[10,40][90,60]', 'Email') + node('[10,80][90,120]', click='true') + node('[20,90][60,110]', 'Sign in') + '</hierarchy>')
    assert pick(twice, 'Sign in')['box'] == (10, 80, 90, 120), 'the button, not the heading with the same words'
    options = parse('<hierarchy>' + node('[0,0][100,90]', click='true') + node('[0,0][100,30]', 'Small')
                    + node('[0,60][100,90]', 'Large') + node('[5,65][6,66]', 'Large', click='true') + '</hierarchy>')
    assert pick(options, 'Large')['box'] == (0, 60, 100, 90), 'a list that is clickable as a whole: the option, not the list or its 1 px input'
    assert pick(nodes, 'Save') is None and pick(nodes, 'Save', contains=True) and pick(nodes, 'Hidden') is None
    secret = parse('<hierarchy><node text="hunter2" content-desc="Password" class="V" password="true" bounds="[0,0][9,9]"/></hierarchy>')
    assert secret[0]['words'] == ['Password'], 'what was typed into a password field never reaches a report'
    assert shell_text("it's $5 & up") == "it\\'s%s\\$5%s\\&%sup"
    try:
        shell_text('Añejo')
        raise AssertionError('non-ASCII text must be refused')
    except ValueError:
        pass

    att, work = tmp / 'att', tmp / 'ios-work'
    att.mkdir()
    png(str(att / 'A.png'), 67, 146)
    step = lambda at, title: json.dumps({'at': at, 'title': title, 'status': 'PASS', 'proof': '', 'shots': [
        {'src': 'shots/e2e-testX-01-shot1.png', 'label': 'After', 'viewport': {'w': 402, 'h': 874}}]})
    (att / 'B.txt').write_text(step(2, 'Second'))
    (att / 'C.txt').write_text(step(1, 'First'))
    name = lambda n, f, ext: {'exportedFileName': f, 'suggestedHumanReadableName': f'{n}_0_6F1B2C3D-0000-4000-8000-000000000000.{ext}'}
    (att / 'manifest.json').write_text(json.dumps([{'attachments': [
        name('e2e-testX-02-result', 'B.txt', 'txt'), name('e2e-testX-01-result', 'C.txt', 'txt'),
        name('e2e-testX-01-shot1', 'A.png', 'png'), name('Screenshot', 'A.png', 'png'),
        name('e2e-testX-00-start', 'C.txt', 'txt'), name('e2e-testX-02-end', 'C.txt', 'txt'),
        name('e2e-testY-00-start', 'C.txt', 'txt')]}]))
    steps = collect(att, work)
    assert steps.pop()['title'] == 'testY ran to its end', 'a test that never ended is BLOCKED'
    assert [s['title'] for s in steps] == ['First', 'Second'] and 'at' not in steps[0], 'in the order they ran'
    (work / 'manifest.json').write_text(json.dumps({'title': 't', 'env': 'local', 'steps': steps}))
    build(str(work / 'manifest.json'), str(work / 'out.html'))


if __name__ == '__main__':
    main()
