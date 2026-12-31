#!/usr/bin/env python3
"""Turn the attachments an E2ECase test left into the report's steps.

    xcrun xcresulttool export attachments --path run.xcresult --output-path att
    python3 ios_steps.py att <workdir>      # writes <workdir>/steps.json and <workdir>/shots/
"""
import json
import re
import shutil
import sys
from pathlib import Path


def collect(att, workdir):
    att, workdir = Path(att), Path(workdir)
    (workdir / 'shots').mkdir(parents=True, exist_ok=True)
    steps, started, ended = [], set(), set()
    for test in json.loads((att / 'manifest.json').read_text()):
        for a in test['attachments']:
            # Xcode adds "_<n>_<uuid>.<ext>" to the name the test gave.
            m = re.match(r'(e2e-(.+)-\d+-(result|tree|start|end|shot\d+))_\d+_', a['suggestedHumanReadableName'])
            if not m:
                continue
            src = att / a['exportedFileName']
            if m[3] in ('start', 'end'):
                (started if m[3] == 'start' else ended).add(m[2])
            elif m[3] == 'result':
                steps.append(json.loads(src.read_text()))
            elif m[3] == 'tree':
                shutil.copy(src, workdir / f'{m[1]}.txt')
            else:
                shutil.copy(src, workdir / 'shots' / f'{m[1]}{src.suffix}')
    steps.sort(key=lambda s: s.pop('at'))
    # Without this a run that crashed halfway would read as a shorter run that passed.
    steps += [{'title': f'{test} ran to its end', 'status': 'BLOCKED', 'shots': [],
               'proof': 'The test stopped before its last step: a crash of the test itself, or the device went away.'}
              for test in sorted(started - ended)]
    (workdir / 'steps.json').write_text(json.dumps(steps, indent=2, ensure_ascii=False))
    return steps


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    found = collect(sys.argv[1], sys.argv[2])
    if not found:
        sys.exit('ios_steps: no E2ECase steps in these attachments (did the test run?)')
    for s in found:
        print(f'{s["status"]}: {s["title"]}')
