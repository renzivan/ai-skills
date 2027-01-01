"""Drive an Android app through adb, one evidence-keeping step at a time (standard library only).

    sys.path.insert(0, '<skill-dir>/scripts')
    from android_steps import Phone

    with Phone('<serial>', 'com.example.app', '<workdir>') as p:
        p.launch()
        with p.step('A new note is saved'):
            p.tap('New note')
            p.type('Milk', into='Title')
            p.tap('Save')
            p.see('Milk')

Things are found by their words: a node's text or content description. Each step leaves pictures before every tap
and after the last one, with a box on what was tapped; a failed step is recorded and the next one still runs.
Leaving the `with` writes <workdir>/steps.json (the report's steps) and <workdir>/app-log-errors.json.
"""
import json
import os
import re
import shutil
import struct
import subprocess
import time
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from pathlib import Path

HEADS_UP = ('global', 'heads_up_notifications_enabled')
SYSTEM_QUESTIONS = ('com.android.permissioncontroller', 'com.google.android.permissioncontroller')


def find_adb():
    for home in (os.environ.get('ANDROID_HOME'), Path.home() / 'Library/Android/sdk', Path.home() / 'Android/Sdk'):
        if home and (Path(home) / 'platform-tools/adb').exists():
            return str(Path(home) / 'platform-tools/adb')
    return shutil.which('adb') or 'adb'


def parse(xml):
    """Every node of a uiautomator dump: words, box (x1, y1, x2, y2), clickable, focused, editable."""
    out = []
    for n in ET.fromstring(xml).iter('node'):
        box = tuple(map(int, re.findall(r'-?\d+', n.get('bounds', ''))))
        if len(box) == 4 and box[2] > box[0] and box[3] > box[1]:
            text = None if n.get('password') == 'true' else n.get('text')  # a failed step prints what was on screen
            out.append({'words': [w for w in (text, n.get('content-desc')) if w], 'box': box,
                        'clickable': n.get('clickable') == 'true', 'focused': n.get('focused') == 'true',
                        'editable': 'EditText' in n.get('class', '')})
    return out


def pick(nodes, words, contains=False):
    """The node with these words, or the button around it: the smallest clickable box, when it holds nothing else
    (Compose keeps the words on a child; a web list is clickable as a whole, and its middle is another option).
    Found more than once (a heading and a button), the button goes first."""
    found = [n for n in nodes if any(words in w if contains else words == w for w in n['words'])]
    inside = lambda n, o: (n['box'][0] >= o['box'][0] and n['box'][1] >= o['box'][1]
                           and n['box'][2] <= o['box'][2] and n['box'][3] <= o['box'][3])
    size = lambda n: (n['box'][2] - n['box'][0], n['box'][3] - n['box'][1])
    found = [n for n in found if min(size(n)) > 12] or found  # a web select keeps its words on a 1 px input too
    for n in found:
        box = min((o for o in nodes if o['clickable'] and inside(n, o)), key=lambda o: size(o)[0] * size(o)[1], default=None)
        if box and all(o in found for o in nodes if o['words'] and min(size(o)) > 12 and inside(o, box)):
            return box
    return found[0] if found else None


def shell_text(text):
    """What `input text` needs so that the phone's shell types it as it is."""
    if not text.isascii() or not text.isprintable():
        raise ValueError(f'adb can only type plain ASCII, not {text!r}')
    return re.sub(r'([^\w%.,:/@+=-])', r'\\\1', text.replace(' ', '%s'))


class Phone:
    def __init__(self, serial, package, workdir, test_app=False):
        self.serial, self.package, self.workdir, self.test_app = serial, package, Path(workdir), test_app
        self.front = package  # the app that must be in front; change it while a step is meant to be in another one
        self.bin, self.steps, self._step = find_adb(), [], None

    def __enter__(self):
        (self.workdir / 'shots').mkdir(parents=True, exist_ok=True)
        # On someone's own phone a pop-up notification can take a tap or land in a picture: off for the run, then put back.
        self._heads_up = self.sh('settings', 'get', *HEADS_UP).strip()
        self.sh('settings', 'put', *HEADS_UP, '0')
        self.sh('logcat', '-c')
        return self

    def __exit__(self, kind, err, trace):
        if kind:  # stopped outside a step: say so, or the steps so far would read as the whole run
            self.steps.append({'title': 'The run went to its end', 'status': 'BLOCKED', 'shots': [], 'proof': f'{kind.__name__}: {err}'})
            (self.workdir / 'steps.json').write_text(json.dumps(self.steps, indent=2, ensure_ascii=False))
        if self._heads_up == 'null':
            self.sh('settings', 'delete', *HEADS_UP)
        else:
            self.sh('settings', 'put', *HEADS_UP, self._heads_up)
        (self.workdir / 'steps.json').write_text(json.dumps(self.steps, indent=2, ensure_ascii=False))
        # --uid covers every process the app had, a crashed one too.
        uid = re.search(r'\buserId=(\d+)|\bappId=(\d+)', self.sh('dumpsys', 'package', self.package))
        if uid:
            log = self.sh('logcat', '-d', '-v', 'brief', f'--uid={uid[1] or uid[2]}', '*:E')
            errors = [line.strip() for line in log.splitlines() if line.strip() and not line.startswith('-----')]
            (self.workdir / 'app-log-errors.json').write_text(json.dumps(errors, indent=2, ensure_ascii=False))

    def adb(self, *args, text=True):
        done = subprocess.run([self.bin, '-s', self.serial, *args], capture_output=True, timeout=120)
        if done.returncode:
            raise RuntimeError(f'adb {" ".join(args)[:80]}: {(done.stderr or done.stdout).decode(errors="replace").strip()}')
        return done.stdout.decode('utf-8', 'replace') if text else done.stdout

    def sh(self, *args):
        return self.adb('shell', *args)

    def launch(self, fresh=False, *extras):
        """Starts the app from closed. `fresh` wipes its data first: emulators and separate test apps only."""
        self.sh('input', 'keyevent', 'KEYCODE_WAKEUP')
        self.sh('wm', 'dismiss-keyguard')
        self.sh('am', 'force-stop', self.package)
        if fresh:
            if not (self.test_app or self.serial.startswith('emulator-')):
                raise RuntimeError('refusing to wipe the data of an app on a real phone; say test_app=True for a separate test app')
            self.sh('pm', 'clear', self.package)
        activity = self.sh('cmd', 'package', 'resolve-activity', '--brief', '-c', 'android.intent.category.LAUNCHER',
                           self.package).split()[-1]
        self.sh('am', 'start', '-W', '-n', activity, *extras)
        time.sleep(1.5)

    @contextmanager
    def step(self, title):
        self._step = {'title': title, 'status': 'PASS', 'shots': []}
        proof = self._proof = []
        try:
            yield
        except Exception as err:  # a failed check is a result, not the end of the run
            self._step['status'] = 'FAIL'
            proof.insert(0, str(err) or repr(err))
        time.sleep(0.6)  # the last change settles before its picture
        try:
            self._shot('After')
        except Exception as err:
            self._step['status'] = 'FAIL'
            proof.append(f'no After picture: {err}')
        self._step['proof'] = '\n'.join(proof)
        self.steps.append(self._step)
        print(f'{self._step["status"]}: {title}', flush=True)

    def nodes(self):
        for tries in range(12):  # a dump fails while something animates
            out = self.adb('exec-out', 'uiautomator', 'dump', '/dev/tty')
            end = out.rfind('</hierarchy>')
            if end > 0:
                return parse(out[out.index('<'):end + len('</hierarchy>')])
            time.sleep(0.4)
        raise RuntimeError('the screen could not be read (still animating?)')

    def find(self, words, contains=False, timeout=10):
        until = time.time() + timeout
        while True:
            nodes = self.nodes()
            node = pick(nodes, words, contains)
            if node or time.time() > until:
                return node, nodes
            time.sleep(0.4)

    def tap(self, words, contains=False):
        node, nodes = self.find(words, contains)
        for _ in range(6):
            if node:
                break
            self.scroll()
            node, nodes = self.find(words, contains, timeout=0)
        if not node:
            raise AssertionError(self._never(words, nodes))
        self._shot('Before', node['box'])
        x1, y1, x2, y2 = node['box']
        self.sh('input', 'tap', str((x1 + x2) // 2), str((y1 + y2) // 2))
        time.sleep(0.5)

    def type(self, text, into=None):
        if into:
            self.tap(into)
        for _ in range(20):
            if any(n['focused'] and n['editable'] for n in self.nodes()):
                break
            time.sleep(0.25)
        else:
            raise AssertionError(f'no text field has the cursor to type {text!r}')
        if into:  # a tap puts the cursor where it landed, which can be inside what is already there
            self.sh('input', 'keyevent', 'KEYCODE_MOVE_END')
        for i in range(0, len(text), 40):  # a busy phone drops letters from one long burst
            self.sh('input', 'text', shell_text(text[i:i + 40]))

    def see(self, words, contains=False, timeout=10):
        """The proof of a step: this is on screen."""
        node, nodes = self.find(words, contains, timeout)
        if not node:
            raise AssertionError(self._never(words, nodes))
        self._proof.append(f'On screen: {words}')

    def gone(self, words, contains=False, timeout=10):
        until = time.time() + timeout
        while pick(self.nodes(), words, contains):
            if time.time() > until:
                raise AssertionError(f'still on screen: {words}')
            time.sleep(0.4)
        self._proof.append(f'No longer on screen: {words}')

    def back(self):
        self.sh('input', 'keyevent', 'KEYCODE_BACK')
        time.sleep(0.5)

    def scroll(self):
        self._calm()
        w, h = map(int, re.findall(r'(\d+)x(\d+)', self.sh('wm', 'size'))[-1])
        self.sh('input', 'swipe', str(w // 2), str(int(h * .7)), str(w // 2), str(int(h * .3)), '300')
        time.sleep(0.6)

    def _never(self, words, nodes):
        return f'never on screen: {words}\nthe screen had: ' + ' | '.join(w for n in nodes for w in n['words'])

    def _calm(self):
        top = re.search(r'(?:topResumedActivity|mResumedActivity|ResumedActivity)[=:].*?\s([\w.]+)/',
                        self.sh('dumpsys', 'activity', 'activities'))
        if not top or top[1] not in (self.front, *SYSTEM_QUESTIONS):
            raise RuntimeError(f'the app is not in front ({top[1] if top else "nothing"} is): closed or crashed?')

    def _shot(self, label, box=None):
        self._calm()
        png = self.adb('exec-out', 'screencap', '-p', text=False)
        w, h = struct.unpack('>II', png[16:24])
        shots = self._step['shots']
        name = f'{len(self.steps) + 1:02d}-{len(shots) + 1}.png'
        (self.workdir / 'shots' / name).write_bytes(png)
        shot = {'src': f'shots/{name}', 'label': f'{label} {len(shots) + 1}' if label == 'Before' and shots else label,
                'viewport': {'w': w, 'h': h}}
        if box:
            shot['marks'] = [{'x': box[0], 'y': box[1], 'w': box[2] - box[0], 'h': box[3] - box[1]}]
        shots.append(shot)
