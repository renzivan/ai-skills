#!/usr/bin/env python3
"""Self-check for build_report.py: python3 scripts/test_build_report.py"""
import json
import os
import struct
import sys
import tempfile
import zlib

sys.dont_write_bytecode = True  # keep __pycache__ out of the skill folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_report import ManifestError, build  # noqa: E402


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

    bad_status = {**base, 'steps': [{'title': 'x', 'status': 'MAYBE'}]}
    expect_error(tmp, bad_status, "status 'MAYBE' must be one of PASS, FAIL, NOTE")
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
    print('ok: build_report self-check passed')


if __name__ == '__main__':
    main()
