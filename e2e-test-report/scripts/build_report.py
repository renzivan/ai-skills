#!/usr/bin/env python3
"""Build a self-contained HTML end-to-end test report from a JSON manifest.

    python3 build_report.py manifest.json "out/Checkout test - STAGING.html"

Screenshots are embedded as base64, so the report opens from disk with no
network. Marks are {x, y, w, h, label?} in the units of the shot's viewport
(CSS px on the web, points on iOS, pixels on Android) and are drawn as an HTML
overlay positioned in percentages, so they stay on the clicked element at any
display size. Image paths are relative to the
manifest's folder. See SKILL.md for the manifest format.
"""
import base64
import html
import json
import os
import struct
import sys
from datetime import datetime

STATUSES = ('PASS', 'FAIL', 'NOTE', 'BLOCKED')
MIME = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp'}


class ManifestError(Exception):
    pass


def image_size(data):
    """(width, height) in pixels for PNG or JPEG bytes, else None."""
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return struct.unpack('>II', data[16:24])
    if data[:2] == b'\xff\xd8':
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack('>HH', data[i + 5:i + 9])
                return w, h
            i += 2 + struct.unpack('>H', data[i + 2:i + 4])[0]
    # shortcut: WebP size is not parsed, so a WebP shot with marks needs "viewport"; parse VP8/VP8L if that bites.
    return None


def load_shot(shot, where, base):
    if not isinstance(shot, dict) or not shot.get('src'):
        raise ManifestError(f'{where}: every shot needs a "src" image path')
    path = os.path.join(base, shot['src'])
    ext = os.path.splitext(path)[1].lower()
    if ext not in MIME:
        raise ManifestError(f'{where}: {shot["src"]} is not a .png, .jpg or .webp image')
    if not os.path.isfile(path):
        raise ManifestError(f'{where}: image not found: {path}')
    data = open(path, 'rb').read()
    px = image_size(data)
    vp = shot.get('viewport')
    if vp is not None and not (isinstance(vp, dict) and _num(vp.get('w')) > 0 and _num(vp.get('h')) > 0):
        raise ManifestError(f'{where}: "viewport" must be {{"w": <px>, "h": <px>}}')
    marks = shot.get('marks') or []
    if marks and vp is None:
        raise ManifestError(f'{where}: shots with marks need "viewport" (CSS px the screenshot covers)')
    if vp is None and px is None:
        raise ManifestError(f'{where}: cannot read the size of {shot["src"]}; add "viewport"')
    w, h = (vp['w'], vp['h']) if vp else px
    if marks and px and abs(px[0] / px[1] - w / h) > 0.03 * (w / h):
        raise ManifestError(
            f'{where}: {shot["src"]} is {px[0]}x{px[1]} px but viewport is {w}x{h}; '
            'the marks would be misplaced (full-page shot? use a viewport shot or set viewport to the page size)')
    for j, m in enumerate(marks, 1):
        if not isinstance(m, dict) or not all(_num(m.get(k)) is not None for k in 'xywh'):
            raise ManifestError(f'{where}, mark {j}: needs numeric x, y, w, h')
        if m['x'] >= w or m['y'] >= h or m['x'] + m['w'] <= 0 or m['y'] + m['h'] <= 0:
            raise ManifestError(f'{where}, mark {j}: lies outside the {w}x{h} screenshot; scroll it into view before the shot')
    uri = f'data:{MIME[ext]};base64,' + base64.b64encode(data).decode()
    return {'uri': uri, 'w': w, 'h': h, 'label': shot.get('label', ''), 'marks': marks}


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _order(shots):
    # Before always sits left of after, whatever order the manifest lists them in.
    rank = lambda s: 0 if s['label'].lower().startswith('before') else 1 if s['label'].lower().startswith('after') else 0
    return sorted(shots, key=rank)


def validate(m, base):
    if not isinstance(m, dict):
        raise ManifestError('manifest must be a JSON object')
    for k in ('title', 'env', 'steps'):
        if not m.get(k):
            raise ManifestError(f'manifest is missing "{k}"')
    if not isinstance(m['steps'], list):
        raise ManifestError('"steps" must be a list')
    steps = []
    for i, s in enumerate(m['steps'], 1):
        where = f'step {i}'
        if not isinstance(s, dict) or not s.get('title'):
            raise ManifestError(f'{where}: needs a "title"')
        status = str(s.get('status', '')).upper()
        if status not in STATUSES:
            raise ManifestError(f'{where}: status {s.get("status")!r} must be one of {", ".join(STATUSES)}')
        shots = [load_shot(sh, f'{where}, shot {j}', base) for j, sh in enumerate(s.get('shots') or [], 1)]
        steps.append({**s, 'status': status, 'shots': _order(shots)})
    for k in ('console_errors', 'failed_requests'):
        if m.get(k) is not None and not isinstance(m[k], list):
            raise ManifestError(f'"{k}" must be a list of strings')
    return steps


def outcome(steps):
    # A failure with evidence outranks a run that could not go on.
    statuses = {s['status'] for s in steps}
    return 'FAIL' if 'FAIL' in statuses else 'BLOCKED' if 'BLOCKED' in statuses else 'PASS'


def fmt_k(n):
    return f'{n}' if n < 1000 else f'{n / 1000:.0f}k' if n < 999_500 else f'{n / 1e6:.1f}M'


def fmt_duration(s):
    s = int(round(s))
    return f'{s // 3600}h {s % 3600 // 60}m' if s >= 3600 else f'{s // 60}m {s % 60}s' if s >= 60 else f'{s}s'


def stats_line(st):
    """'⏱ 6m 12s (14:30–14:36) · 184k tokens (162k cached) · ~$0.41 est. · 38 tool calls', or '' without stats."""
    if not isinstance(st, dict) or _num(st.get('duration_s')) is None:
        return ''
    clock = lambda k: datetime.fromisoformat(st[k]).strftime('%H:%M') if st.get(k) else '?'
    parts = [f'⏱ {fmt_duration(st["duration_s"])} ({clock("started")}–{clock("ended")})']
    if _num(st.get('output_tokens')) is None:
        parts.append('tokens: not available on this tool')
    else:
        total = sum(st.get(k) or 0 for k in ('input_tokens', 'cache_write_tokens', 'cache_read_tokens', 'output_tokens'))
        parts.append(f'{fmt_k(total)} tokens ({fmt_k(st.get("cache_read_tokens") or 0)} cached)')
        if _num(st.get('cost_usd')) is not None:
            parts.append(f'~${st["cost_usd"]:.2f} est.')
        parts.append(f'{st.get("tool_calls") or 0} tool calls')
    return ' · '.join(parts)


def pct(v, whole):
    return f'{v / whole * 100:.3f}%'


def render_shot(shot, alt):
    e = html.escape
    # The badge sits outside the box on its left (right when the box hugs the left edge), so it never hides the target or its label.
    marks = ''.join(
        f'<div class="mark" style="left:{pct(mk["x"], shot["w"])};top:{pct(mk["y"], shot["h"])};'
        f'width:{pct(mk["w"], shot["w"])};height:{pct(mk["h"], shot["h"])}">'
        f'<span class="{"left" if mk["x"] >= 34 else "right"}">{e(str(mk.get("label") or n))}</span></div>'
        for n, mk in enumerate(shot['marks'], 1))
    label = f'<figcaption>{e(shot["label"])}</figcaption>' if shot['label'] else ''
    # flex-grow = aspect ratio, so shots in one row share a height (a phone shot sits narrow beside a desktop one).
    # --r caps the width so a tall phone shot is never taller than the window.
    return (f'<figure style="flex:{shot["w"] / shot["h"]:.4f} 1 0;--r:{shot["w"] / shot["h"]:.4f}">{label}'
            f'<div class="frame"><img src="{shot["uri"]}" alt="{e(alt)}">{marks}</div></figure>')


def render(m, steps):
    e = html.escape
    passed = sum(s['status'] == 'PASS' for s in steps)
    failed = sum(s['status'] == 'FAIL' for s in steps)
    notes = sum(s['status'] == 'NOTE' for s in steps)
    blocked = sum(s['status'] == 'BLOCKED' for s in steps)
    result = outcome(steps)
    counts = (f'{passed} passed, {failed} failed' + (f', {blocked} blocked' if blocked else '')
              + (f', {notes} note{"s" * (notes != 1)}' if notes else ''))
    date = m.get('date') or datetime.now().strftime('%Y-%m-%d %H:%M')
    base_url = m.get('base_url', '')
    device = m.get('device')
    meta = [('Environment', e(m['env']))]
    if device:
        meta.append(('Device', e(device)))
    if base_url or not device:
        meta.append(('Base URL', f'<a href="{e(base_url)}">{e(base_url)}</a>' if base_url else '—'))
    meta.append(('Commit', f'<code>{e(m.get("commit") or "unknown")}</code>'))
    if m.get('build'):
        meta.append(('Build', e(m['build'])))
    meta.append(('Date', e(date)))
    cards = []
    for i, s in enumerate(steps, 1):
        shots = ''.join(render_shot(sh, f'{s["title"]}: {sh["label"]}'.rstrip(': ')) for sh in s['shots'])
        cards.append(
            f'<section class="step {s["status"].lower()}" id="step-{i}">'
            f'<header><span class="num">{i}</span><h2>{e(s["title"])}</h2>'
            f'<span class="badge">{s["status"]}</span></header>'
            + (f'<p class="caption">{e(s["caption"])}</p>' if s.get('caption') else '')
            + (f'<p class="url"><a href="{e(s["url"])}">{e(s["url"])}</a></p>' if s.get('url') else '')
            + (f'<div class="shots">{shots}</div>' if shots else '')
            + (f'<pre class="proof">{e(s["proof"])}</pre>' if s.get('proof') else '')
            + '</section>')

    def issues(title, items):
        if items is None:  # left out of the manifest: nobody looked, which is not the same as none
            return f'<h3>{title} (not collected)</h3><ul><li class="none">not collected in this run</li></ul>'
        body = ''.join(f'<li><code>{e(str(x))}</code></li>' for x in items) if items else '<li class="none">none</li>'
        return f'<h3>{title} ({len(items)})</h3><ul>{body}</ul>'

    stats = stats_line(m.get('stats'))
    toc = ''.join(f'<a class="{s["status"].lower()}" href="#step-{i}" aria-label="Step {i}: {s["status"]}">{i}</a>' for i, s in enumerate(steps, 1))
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{e(m["title"])} - {e(m["env"])}</title>
<style>{CSS}</style></head>
<body><main>
<header class="top">
<h1>{e(m["title"])}</h1>
<dl>{"".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in meta)}</dl>
<div class="banner {result.lower()}"><strong>{result}</strong><span>{counts}</span><nav>{toc}</nav>{f'<p class="stats">{e(stats)}</p>' if stats else ""}</div>
{f'<p class="summary">{e(m["summary"])}</p>' if m.get("summary") else ""}
</header>
{"".join(cards)}
<section class="issues">
<h2>{"App log" if device else "Console"} and network</h2>
{issues("App log errors" if device else "Console errors", m.get("console_errors"))}
{issues("Failed network requests", m.get("failed_requests"))}
</section>
</main></body></html>
'''


CSS = '''
:root{--bg:#f6f7f9;--card:#fff;--text:#16181d;--muted:#5d6472;--line:#e3e6eb;--code:#f0f2f5;
--pass:#1a7f37;--pass-bg:#e6f4ea;--fail:#c62828;--fail-bg:#fdecea;--note:#5b5f97;--note-bg:#eceefa;--blocked:#8a5a00;--blocked-bg:#fdf3dc;--mark:#e11d48}
@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#171a21;--text:#e7e9ee;--muted:#9aa1ad;--line:#2a2f3a;
--code:#1f232c;--pass:#4ade80;--pass-bg:#12301d;--fail:#f87171;--fail-bg:#3a1618;--note:#a5b4fc;--note-bg:#1e2140;--blocked:#fbbf24;--blocked-bg:#33280d;--mark:#fb3b64}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1200px;margin:0 auto;padding:32px 20px 64px}
a{color:inherit}
code,pre{font:12.5px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
h1{font-size:26px;margin:0 0 12px;letter-spacing:-.01em}
dl{display:flex;flex-wrap:wrap;gap:6px 28px;margin:0 0 18px}
dl div{min-width:0}dt{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}
dd{margin:0;overflow-wrap:anywhere}
.banner{display:flex;align-items:center;flex-wrap:wrap;gap:8px 16px;padding:14px 18px;border-radius:12px;color:#fff}
.banner.pass{background:#1a7f37}.banner.fail{background:#c62828}.banner.blocked{background:#8a5a00}
.banner strong{font-size:22px;letter-spacing:.04em}.banner span{font-size:16px}
.banner nav{margin-left:auto;display:flex;flex-wrap:wrap;gap:4px}
.banner nav a{display:inline-grid;place-items:center;min-width:26px;height:26px;padding:0 6px;border-radius:6px;
background:rgba(255,255,255,.18);text-decoration:none;font-size:13px;font-weight:600}
.banner .stats{flex-basis:100%;margin:0;font-size:14px;opacity:.92}
.banner nav a.fail{background:#fff;color:#c62828}.banner nav a.blocked{background:#fff;color:#8a5a00}
.summary{margin:18px 0 0;max-width:75ch}
.step{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--pass);border-radius:12px;padding:18px 20px;margin-top:20px}
.step.fail{border-left-color:var(--fail)}.step.note{border-left-color:var(--note)}.step.blocked{border-left-color:var(--blocked)}
.step header{display:flex;align-items:center;gap:12px}
.step h2{font-size:17px;margin:0;flex:1}
.num{display:inline-grid;place-items:center;width:28px;height:28px;border-radius:50%;background:var(--code);font-weight:700;font-size:14px;flex:none}
.badge{font-size:12px;font-weight:700;letter-spacing:.06em;padding:3px 10px;border-radius:999px;color:var(--pass);background:var(--pass-bg)}
.fail .badge{color:var(--fail);background:var(--fail-bg)}.note .badge{color:var(--note);background:var(--note-bg)}
.blocked .badge{color:var(--blocked);background:var(--blocked-bg)}
.caption{margin:10px 0 0}
.url{margin:4px 0 0;font-size:13px;color:var(--muted);overflow-wrap:anywhere}
.shots{display:flex;gap:16px;margin-top:14px;align-items:flex-start}
figure{margin:0;min-width:0;max-width:calc(min(75vh,760px) * var(--r,9))}
figcaption{font-size:12px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.05em;margin-bottom:6px}
.frame{position:relative;border:1px solid var(--line);border-radius:8px;line-height:0}
.frame img{width:100%;height:auto;display:block;border-radius:7px}
.mark{position:absolute;outline:3px solid var(--mark);outline-offset:2px;border-radius:4px;box-shadow:0 0 0 7px rgba(255,255,255,.55)}
.mark span{position:absolute;top:50%;transform:translateY(-50%);min-width:22px;height:22px;padding:0 6px;border-radius:11px;
background:var(--mark);color:#fff;font:700 12px/22px system-ui,sans-serif;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,.35)}
.mark .left{right:calc(100% + 8px)}.mark .right{left:calc(100% + 8px)}
.proof{margin:14px 0 0;padding:10px 12px;background:var(--code);border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere}
.issues{margin-top:28px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px}
.issues h2{font-size:17px;margin:0}.issues h3{font-size:14px;margin:14px 0 6px}
.issues ul{margin:0;padding-left:20px}.issues li{margin:2px 0;overflow-wrap:anywhere}.none{color:var(--muted)}
@media (max-width:700px){.shots{flex-direction:column}figure{width:100%}}
'''


def build(manifest_path, out_path, extra=None):
    """Write the report; extra (e.g. {"stats": ...}) is merged over the manifest. Returns (manifest, steps)."""
    try:
        m = json.load(open(manifest_path, encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as err:
        raise ManifestError(f'cannot read manifest {manifest_path}: {err}')
    if isinstance(m, dict):
        m.update(extra or {})
    steps = validate(m, os.path.dirname(os.path.abspath(manifest_path)))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(render(m, steps))
    return m, steps


def main():
    if len(sys.argv) != 3:
        sys.exit('usage: build_report.py <manifest.json> <out.html>')
    try:
        _, steps = build(sys.argv[1], sys.argv[2])
    except ManifestError as err:
        sys.exit(f'build_report: {err}')
    failed = sum(s['status'] == 'FAIL' for s in steps)
    print(f'{outcome(steps)}: {len(steps)} steps, {failed} failed -> {sys.argv[2]}')


if __name__ == '__main__':
    main()
