#!/usr/bin/env python3
"""Start and finish an e2e run: time it, count its tokens, file the report, update the run index.

    python3 run.py start
        Prints "e2e-run-<id> start <time>" and a fresh working folder for manifest.json and shots/.
        The marker line lands in the session transcript, which is how finish finds this run's tokens.
    python3 run.py finish <run-id> <workdir>/manifest.json [--out-dir DIR]
        Adds the run's stats, builds the report into ~/e2e-reports/<project>/ (or DIR), appends
        ~/e2e-reports/runs.jsonl, regenerates ~/e2e-reports/index.html and deletes the working folder.
"""
import html
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

sys.dont_write_bytecode = True  # keep __pycache__ out of the skill folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_report import ManifestError, build, fmt_duration, fmt_k, outcome, stats_line  # noqa: E402

ROOT = Path.home() / 'e2e-reports'

# USD per million tokens: (input, 5m cache write, 1h cache write, cache read, output).
# Prices as of 2026-12-21, source https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    'claude-fable-5-2': (8, 10, 16, 0.20, 40), 'claude-mythos-5-2': (8, 10, 16, 0.20, 40),
    'claude-fable-5-1': (10, 12.5, 20, 0.25, 50), 'claude-mythos-5-1': (10, 12.5, 20, 0.25, 50),
    'claude-fable-5': (10, 12.5, 20, 1, 50), 'claude-mythos-5': (10, 12.5, 20, 1, 50),
    'claude-opus-5-5': (4, 5, 8, 0.20, 20), 'claude-opus-5': (5, 6.25, 10, 0.50, 25),
    'claude-opus-4-8': (5, 6.25, 10, 0.50, 25), 'claude-opus-4-7': (5, 6.25, 10, 0.50, 25),
    'claude-opus-4-6': (5, 6.25, 10, 0.50, 25), 'claude-opus-4-5': (5, 6.25, 10, 0.50, 25),
    'claude-sonnet-5-5': (2, 2.5, 4, 0.10, 10), 'claude-sonnet-5': (2, 2.5, 4, 0.20, 10),
    'claude-sonnet-4-6': (3, 3.75, 6, 0.30, 15),
    'claude-haiku-5-5': (0.10, 0.125, 0.20, 0.01, 0.50), 'claude-haiku-5-5 long': (0.50, 0.625, 1, 0.05, 2.50),
    'claude-haiku-4-5': (1, 1.25, 2, 0.10, 5),
}


def message_cost(model, u):
    """Estimated API dollars for one model call, or None for a model without a known price."""
    name = re.sub(r'-\d{8}$', '', model or '')
    inp, write, read, out = (u.get(k) or 0 for k in (
        'input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens', 'output_tokens'))
    if name == 'claude-haiku-5-5' and inp + write + read > 100_000:
        name += ' long'  # Haiku 5.5 prices each request by its prompt length
    p = PRICES.get(name)
    if p is None:
        return None
    w1h = (u.get('cache_creation') or {}).get('ephemeral_1h_input_tokens') or 0
    cost = (inp * p[0] + (write - w1h) * p[1] + w1h * p[2] + read * p[3] + out * p[4]) / 1e6
    # Fast mode is 2x on every listed model; US-only inference is 1.1x.
    return cost * (2 if u.get('speed') == 'fast' else 1) * (1.1 if u.get('inference_geo') == 'us' else 1)


def _entries(path, skip=0):
    with open(path, encoding='utf-8', errors='replace') as f:
        for n, line in enumerate(f):
            if n < skip:
                continue
            try:
                yield n, line, json.loads(line)
            except ValueError:  # a line still being written
                continue


def claude_code(run_id, started, projects=Path.home() / '.claude' / 'projects',
                session=os.environ.get('CLAUDE_CODE_SESSION_ID')):
    """Token usage after the marker in Claude Code transcripts, or None when no transcript has it.

    Transcripts are <project>/<session>.jsonl, with sub-agents in <project>/<session>/subagents/agent-*.jsonl
    (+ .meta.json naming the toolUseId that spawned it). One API message is written as one line per content
    block, each repeating the same message.id and usage, so calls are counted once per message.id.
    """
    if not projects.is_dir():
        return None
    cutoff = started.timestamp() - 60
    # Claude Code tells its shell the session id: read only that session's files; otherwise search every session.
    sid = session or '*'
    hits = []
    for p in [*projects.glob(f'*/{sid}.jsonl'), *projects.glob(f'*/{sid}/subagents/*.jsonl')]:
        if p.stat().st_mtime < cutoff:
            continue
        for n, line, d in _entries(p):
            if run_id in line:
                hits.append((d.get('timestamp') or '', str(p), n))
                break
    if not hits:
        return None
    # The earliest sighting is the tool output of "start"; later ones are reports quoting it.
    _, first, line_no = min(hits)
    first = Path(first)
    sub_dir = first.parent if first.parent.name == 'subagents' else first.with_suffix('') / 'subagents'
    todo, seen_files, calls, tools = [(first, line_no)], set(), {}, set()
    while todo:
        path, skip = todo.pop()
        seen_files.add(path)
        spawned = set()
        for n, _, d in _entries(path, skip):
            msg = d.get('message') if d.get('type') == 'assistant' else None
            if not isinstance(msg, dict) or msg.get('model') == '<synthetic>':
                continue
            calls.setdefault(msg.get('id') or d.get('uuid') or f'{path}:{n}', (msg.get('model'), msg.get('usage') or {}))
            for block in msg.get('content') or []:
                if isinstance(block, dict) and block.get('type') == 'tool_use':
                    tools.add(block.get('id'))
                    spawned.add(block.get('id'))
        # Sub-agents this transcript started during the run count too.
        for meta in sub_dir.glob('*.meta.json'):
            child = meta.with_name(meta.name[:-len('.meta.json')] + '.jsonl')
            try:
                parent_tool = json.loads(meta.read_text()).get('toolUseId')
            except (OSError, ValueError):
                continue
            if parent_tool in spawned and child.is_file() and child not in seen_files:
                todo.append((child, 0))
    sums = {k: sum(u.get(k) or 0 for _, u in calls.values()) for k in (
        'input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens', 'output_tokens')}
    costs = [message_cost(model, u) for model, u in calls.values()]
    return {'tool': 'Claude Code', 'input_tokens': sums['input_tokens'],
            'cache_write_tokens': sums['cache_creation_input_tokens'],
            'cache_read_tokens': sums['cache_read_input_tokens'], 'output_tokens': sums['output_tokens'],
            'model_calls': len(calls), 'tool_calls': len(tools),
            'models': sorted({m for m, _ in calls.values() if m}),
            'cost_usd': None if None in costs else round(sum(costs), 4)}


# One reader per agent tool; each returns token stats or None when the run is not in its transcripts.
READERS = [claude_code]


def run_stats(run_id, ended=None, readers=READERS):
    started = datetime.strptime(run_id.split('-')[2], '%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
    ended = ended or datetime.now(timezone.utc)
    stats = {'started': started.astimezone().isoformat(timespec='seconds'),
             'ended': ended.astimezone().isoformat(timespec='seconds'),
             'duration_s': round((ended - started).total_seconds())}
    for reader in readers:
        tokens = reader(run_id, started)
        if tokens:
            return {**stats, **tokens}
    return stats


def report_name(m, steps, started):
    feature = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '-', m['title']).strip(' .-') or 'Run'
    return f'{started:%Y-%m-%d %H%M} {feature} - {m["env"].upper()} - {outcome(steps)}.html'


def finish(run_id, manifest_path, out_dir=None, root=ROOT, readers=READERS):
    stats = run_stats(run_id, readers=readers)
    started = datetime.fromisoformat(stats['started'])
    m = json.load(open(manifest_path, encoding='utf-8'))
    project = m.get('project') or urlparse(m.get('base_url') or '').hostname
    if not project:
        raise ManifestError('manifest needs "project" (the repo name; for a URL-only run, the site host)')
    out_dir = Path(out_dir).expanduser() if out_dir else root / re.sub(r'[\\/:]+', '-', project)
    tmp = out_dir / f'.{run_id}.html'  # the name needs the outcome, known only once the manifest is checked
    m, steps = build(manifest_path, str(tmp), {'stats': stats, 'date': f'{started:%Y-%m-%d %H:%M}'})
    name = report_name(m, steps, started)
    out, n = out_dir / name, 2
    while out.exists():
        out, n = out_dir / f'{name[:-5]} ({n}).html', n + 1
    os.replace(tmp, out)
    count = lambda st: sum(s['status'] == st for s in steps)
    record = {'date': stats['started'], 'project': project, 'feature': m['title'], 'env': m['env'],
              'device': m.get('device'), 'outcome': outcome(steps), 'passed': count('PASS'),
              'failed': count('FAIL'), 'blocked': count('BLOCKED'), 'notes': count('NOTE'), 'steps': len(steps),
              'screenshots': sum(len(s['shots']) for s in steps), **stats,
              'report': str(out.resolve())}
    root.mkdir(parents=True, exist_ok=True)
    with open(root / 'runs.jsonl', 'a', encoding='utf-8') as f:
        f.write(json.dumps(record) + '\n')
    write_index(root)
    # Only the folder "start" made (named after this run) is deleted; the report embeds every image.
    work = Path(manifest_path).resolve().parent
    if work.name.startswith(run_id):
        shutil.rmtree(work)
    return out, stats


def write_index(root=ROOT):
    runs = []
    for line in open(root / 'runs.jsonl', encoding='utf-8'):
        try:
            runs.append(json.loads(line))
        except ValueError:
            continue
    runs.sort(key=lambda r: datetime.fromisoformat(r['date']), reverse=True)
    e = lambda v: html.escape('—' if v is None or v == '' else str(v))
    num = lambda v: '—' if v is None else fmt_k(v)
    rows = []
    for r in runs:
        report = Path(r['report'])
        try:
            href = quote(report.relative_to(root.resolve()).as_posix())
        except ValueError:
            href = report.as_uri()
        tokens = None if r.get('output_tokens') is None else sum(r.get(k) or 0 for k in (
            'input_tokens', 'cache_write_tokens', 'cache_read_tokens', 'output_tokens'))
        cost = '—' if r.get('cost_usd') is None else f'~${r["cost_usd"]:.2f}'
        rows.append(
            f'<tr><td>{e(r["date"][:16].replace("T", " "))}</td><td>{e(r["project"])}</td>'
            f'<td><a href="{e(href)}">{e(r["feature"])}</a></td><td>{e(r["env"])}</td><td>{e(r.get("device"))}</td>'
            f'<td class="{e(r["outcome"]).lower()}">{e(r["outcome"])}</td>'
            f'<td>{r["passed"]}/{r["failed"]}/{r["blocked"]}/{r["notes"]}</td><td>{r["screenshots"]}</td>'
            f'<td>{e(fmt_duration(r["duration_s"]))}</td><td>{num(tokens)}</td><td>{num(r.get("cache_read_tokens"))}</td>'
            f'<td>{cost}</td><td>{e(r.get("tool_calls"))}</td></tr>')
    (root / 'index.html').write_text(f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark"><title>E2E test runs</title>
<style>
body{{margin:0;padding:24px;font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}}
h1{{font-size:22px;margin:0 0 4px}}p{{margin:0 0 16px;color:GrayText}}
table{{border-collapse:collapse;width:100%}}th,td{{padding:6px 10px;border-bottom:1px solid #8884;text-align:left;white-space:nowrap}}
th{{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:GrayText}}td:nth-child(3){{white-space:normal}}
.pass{{color:#1a7f37}}.fail{{color:#c62828}}.blocked{{color:#8a5a00}}.pass,.fail,.blocked{{font-weight:700}}
@media (prefers-color-scheme:dark){{.pass{{color:#4ade80}}.fail{{color:#f87171}}.blocked{{color:#fbbf24}}}}
</style></head><body>
<h1>E2E test runs</h1>
<p>{len(runs)} run{"s" * (len(runs) != 1)}, newest first. Steps are passed/failed/blocked/notes. Cost is an API-price estimate.</p>
<div style="overflow-x:auto"><table>
<thead><tr><th>Date</th><th>Project</th><th>Feature</th><th>Env</th><th>Device</th><th>Result</th><th>Steps</th>
<th>Shots</th><th>Time</th><th>Tokens</th><th>Cached</th><th>Cost (est.)</th><th>Tool calls</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>
</body></html>
''', encoding='utf-8')


def main():
    args = sys.argv[1:]
    if args == ['start']:
        now = datetime.now(timezone.utc)
        run_id = f'e2e-run-{now:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}'
        work = Path(tempfile.mkdtemp(prefix=run_id + '-'))
        (work / 'shots').mkdir()
        print(f'{run_id} start {now.astimezone().isoformat(timespec="seconds")}\nworkdir {work}')
    elif len(args) in (3, 5) and args[0] == 'finish' and (len(args) == 3 or args[3] == '--out-dir'):
        try:
            out, stats = finish(args[1], args[2], args[4] if len(args) == 5 else None)
        except ManifestError as err:
            sys.exit(f'run: {err}')
        print(f'{stats_line(stats)}\nreport {out}\nindex  {ROOT / "index.html"}')
    else:
        sys.exit('usage: run.py start | run.py finish <run-id> <manifest.json> [--out-dir DIR]')


if __name__ == '__main__':
    main()
