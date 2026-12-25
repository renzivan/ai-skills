"""The meepo lock: Claude Code hooks that make the commander hand work to workers.

While a session is in meepo mode, its main conversation may not change files or repos, run heavy
commands, or pull large dumps into its context. Subagents and all other sessions are left alone.
State: one file per session in ~/.claude/meepo/.lock/. README.md has the settings entries.

This stops the ordinary ways, it is not a sandbox. It does not catch:
- shell aliases and functions, unknown programs on PATH that write files, a script's own imports,
  and code that builds a command or a path at run time;
- MCP tools that change things themselves (for example a GitHub server);
- a worker that is told to edit the lock's state, script or settings;
- long output from other tools, from a Bash command that fails, or from a file with very long lines;
- a forked session (it has a new id: load the skill again there).
A failure in here lets the call through and prints the error.
"""
import fnmatch
import json
import os
import re
import sys
import time
from bisect import bisect
from itertools import islice

MAX_LINES, MAX_CHARS, STALE_DAYS = 200, 6000, 90
HOME = os.path.expanduser("~")
MEEPO = os.path.realpath(HOME + "/.claude/meepo")
LOCK = MEEPO + "/.lock"
PROJECTS = {os.path.realpath(d + "/projects") for d in (HOME + "/.claude", os.environ.get("CLAUDE_CONFIG_DIR")) if d}


class Refuse(Exception):
    pass


# ---------- what the user says ----------

STOP = re.compile(r"(?:(?:ok|okay|yes|please|hey|now|and|thanks)[ ,]+)*stop meepo(?:[ ,]+(?:mode|now|please|thanks|for now|for today))*", re.I)
ONCE = re.compile(r"meepo[ ,:]+do (?:it|this) yourself\b", re.I)


def tag_names(run):
    """What `[\\w-]+\\b` can match at the start of a tag, longest first."""
    after = run[1:] + "-"
    return [run[:n + 1] for n in range(len(run) - 1, -1, -1) if (run[n] == "-") != (after[n] == "-")]


def drop_blocks(text):
    """re.sub(r"<([\\w-]+)\\b[^>]*>.*?</\\1[^>]*>", "", text, flags=re.S), which takes minutes on a huge paste."""
    tags = text[:text.rfind(">") + 1]
    names = {run: tag_names(run) for run in set(re.findall(r"<([\w-]+)", tags))}
    sizes = {len(name) for found in names.values() for name in found}
    closers, kept, done, opened = {}, [], 0, -1
    for m in re.finditer(r"</([\w-]+)", tags):
        for size in sizes:
            if size <= len(m[1]):
                closers.setdefault(m[1][:size], []).append(m.start())
    for m in re.finditer(r"<([\w-]+)", tags):
        if m.start() < done:
            continue
        if opened < m.end():
            opened = tags.find(">", m.end())
        for name in names[m[1]]:
            places = closers.get(name, ())
            nearest = bisect(places, opened)
            if nearest < len(places):
                kept.append(text[done:m.start()])
                done = tags.find(">", places[nearest]) + 1
                break
    return "".join(kept) + text[done:]


def own_words(prompt):
    """The prompt without what the user did not type: tagged blocks, code, quotes, messages from agents."""
    if prompt.lstrip().startswith("[T3 Code: the agent"):
        return ""
    text = drop_blocks(prompt)
    text = re.sub(r"```.*?(```|\Z)", "", text, flags=re.S)
    # `|(\s+)` steps over a run of blank lines once, instead of once from each of its lines
    text = re.sub(r"(?m)^(?:\s*>.*$|(\s+))", r"\1", text)
    return re.sub(r"(?ms)^(?:\s*<[\w-]+\b.*|(\s+))", r"\1", text).strip()  # a block that never closes


def says_stop(text):
    return any(end != "?" and STOP.fullmatch(s.strip(" \t*_,")) for s, end in re.findall(r"([^.!?\n]+)([.!?\n]|$)", text))


# ---------- where the main session may write ----------

def inside(path, root):
    path, root = path.lower(), root.lower()  # macOS file names ignore case
    return path == root or path.startswith(root + "/")


def in_memory(path):
    return any(inside(path, r) and re.match(r"/[^/]+/memory(/|$)", path[len(r):], re.I) for r in PROJECTS)


class Places:
    def __init__(self, hook):
        self.scratch = hook.get("scratchpad_dir") and os.path.realpath(hook["scratchpad_dir"])
        ws = os.environ.get("CLAUDE_PROJECT_DIR") or hook.get("cwd") or HOME
        self.files = [os.path.realpath(os.path.join(ws, n)).lower() for n in ("CLAUDE.md", "CLAUDE.local.md")]

    def check(self, path, what):
        """Refuse unless `path` (absolute, or None when it cannot be told) is a place the commander writes to."""
        if path and re.match(r"/dev/(null|stdout|stderr|tty|fd/\d+)$", path):
            return
        real = path and os.path.realpath(path)
        if real and (inside(real, LOCK) or inside(LOCK, real) or
                     inside(real, MEEPO) and fnmatch.fnmatch(".lock", (real[len(MEEPO) + 1:].split("/")[0]).lower())):
            raise Refuse(what + " touches the lock itself, which only the user switches")
        if not real or "{" in real or not (
                inside(real, MEEPO) or in_memory(real) or self.scratch and inside(real, self.scratch) or real.lower() in self.files):
            raise Refuse(what + " writes outside the commander's own files")


# ---------- shell commands ----------

def words(s):
    return set(s.split())


GIT_READS = words("""status log diff show fetch rev-parse rev-list ls-files ls-tree ls-remote cat-file blame annotate grep
    shortlog describe merge-base merge-tree name-rev for-each-ref show-ref show-branch cherry diff-tree diff-index diff-files range-diff
    count-objects check-ignore check-attr var version help whatchanged --version --help""")
GIT_SUB_READS = {  # subcommands that read with these first words; "" = with none
    "stash": words("list show"), "worktree": words("list"), "remote": words("-v show get-url") | {""},
    "reflog": words("show exists") | {""}, "notes": words("list show") | {""}, "submodule": words("status summary") | {""},
    "bisect": words("log view"), "config": words("get list -l --list --get --get-all --get-regexp --show-origin"),
}
LISTING = re.compile(r"-[arvl]+$|-n\d*$|--(list|all|remotes|show-current|contains|no-contains|merged|no-merged|points-at|sort|format|column|no-column|color|no-color|verbose|abbrev|ignore-case)(=|$)")
LIST_ARG = re.compile(r"-[arv]*l$|-n\d*$|--(list|contains|no-contains|merged|no-merged|points-at|sort|format)$")
GH_READS = words("view list ls status checks diff watch search")

# Builds, tests, installs, servers, deploys: refused, except with these first words.
ASK = words("--version -version --help help version -list -showsdks -list-avds")
NODE = words("-v view info show ls list outdated whoami why explain search")
HEAVY = dict.fromkeys(words("""npx bunx pnpx corepack vitest jest mocha ava cypress playwright tsc tsx ts-node eslint prettier
    biome turbo nx vite next astro webpack rollup esbuild nodemon serve http-server make gmake cmake ninja swiftc swiftlint
    swiftformat xcodebuild xcodegen fastlane pod pytest tox nox pip pip3 pipx uv uvx poetry pdm rustc mvn ant ansible
    ansible-playbook deno rake rspec bundle gem composer php clang gcc cc emulator maestro sls netlify firebase act
    ed ex vi vim nvim nano emacs patch parallel pre-commit"""), set())
HEAVY.update(dict.fromkeys(words("npm pnpm yarn bun"), NODE))
HEAVY.update({
    "docker": words("-v ps logs images inspect stats info top port diff history"), "docker-compose": words("ps logs ls top images config"),
    "podman": words("ps logs images inspect stats info top port"), "wrangler": words("-v whoami tail"),
    "gradle": words("-v"), "gradlew": words("-v"), "mvnw": set(), "cargo": words("-V tree metadata search"), "go": words("env list doc"),
    "swift": set(), "brew": words("list ls info search outdated deps uses config doctor --prefix"),
    "terraform": words("show output"), "kubectl": words("get describe logs top"), "helm": words("list status get"),
    "vercel": words("ls list inspect logs whoami"), "adb": words("devices logcat get-state"),
    "tmux": words("ls list-sessions list-windows list-panes capture-pane has-session"),
})
ADB_CHANGES = re.compile(r">|\b(rm|mv|cp|mkdir|touch|install|uninstall|clear|grant|revoke|am|input|svc|put|delete|setprop|reboot|kill|stop|start|monkey|sh)\b")
GROUPS = {"docker": (words("compose container image volume network system"), words("ps logs ls list inspect stats top images config df"))}

# Commands that run another one: the short options that take a value, and how many plain words come before the command.
WRAPPERS = {"sudo": ("ugCphrtT", 0), "doas": ("uC", 0), "env": ("uCP", 0), "time": ("", 0), "gtime": ("fo", 0), "nohup": ("", 0),
            "nice": ("n", 0), "timeout": ("ks", 1), "gtimeout": ("ks", 1), "command": ("", 0), "builtin": ("", 0), "exec": ("a", 0),
            "caffeinate": ("tw", 0), "stdbuf": ("ioe", 0), "lockf": ("t", 1), "flock": ("wE", 1), "setsid": ("", 0),
            "arch": ("", 0), "script": ("t", 1), "watch": ("n", 0), "xargs": ("InPLdsERJS", 0)}
KEYWORDS = words("if then else elif do while until ! { } fi done esac")
SHELLS = words("sh bash zsh dash ksh fish")
INTERPRETER = re.compile(r"(python|node|ruby|perl|osascript|pypy)[\d.]*$")
# File commands: "all" = every operand is written, "last" = only the last one. Letters = short options that take a value.
WRITERS = {"rm": ("all", ""), "rmdir": ("all", ""), "unlink": ("all", ""), "trash": ("all", ""), "mkdir": ("all", "m"),
           "touch": ("all", "trdA"), "truncate": ("all", "sr"), "shred": ("all", "ns"), "tee": ("all", ""), "mv": ("all", ""),
           "chmod": ("mode", ""), "chown": ("mode", ""), "chgrp": ("mode", ""), "chflags": ("mode", ""),
           "cp": ("last", ""), "install": ("last", "mog"), "rsync": ("last", "e"), "ditto": ("last", ""), "ln": ("last", ""),
           "link": ("last", ""), "scp": ("last", "PiFoJ")}
ARCHIVES = {"tar": "t", "bsdtar": "t", "unzip": "lpZt", "zip": "", "gzip": "clt", "gunzip": "clt", "bzip2": "ct", "xz": "clt", "7z": "l"}
# In a script's code: what names a file to write (group 1), and what removes files, starts programs or serves.
CODE_WRITES = re.compile(r"""
    open\(([^\n]*?),\s*(?:mode\s*=\s*)?['"](?:[wax][bt+]*|r[bt]*\+[bt]*|\+?>)
    | (\w+|Path\([^()\n]*\))\.write_(?:text|bytes)\(
    | (?:(?:write|append)File(?:Sync)?|createWriteStream)\(([^,)\n]+)""", re.X)
CODE_RUNS = re.compile(r"""
    copyFile | File\.write | \b(?:rm|cp|mkdir|rename|unlink|rmdir|write|exec|spawn|execFile|symlink|truncate)Sync\b
    | \bfs(?:\.promises)?\.(?:rm|cp|mkdir|rename|unlink|rmdir)\b | \.(?:unlink|touch|mkdir|rmdir|rename|symlink_to|hardlink_to)\(
    | \bshutil\b | \bsubprocess\b | child_process | \bPopen\b | \bpty\b
    | \bos\.(?:system|popen|exec\w*|spawn\w*|posix_spawn|remove|unlink|rename|replace|rmdir|removedirs|mkdir|makedirs|chmod|truncate|link|symlink)\b
    | (?<![.\w])(?:exec|system|spawn|unlink)\b\s*[(\s]['"$\w] | do\ shell\ script | \.listen\( | createServer
    | lock\.py | meepo/\.lock""", re.X)
SQL_CHANGES = re.compile(r"\b(insert|update|delete|drop|alter|create|truncate|replace|vacuum)\b", re.I)
UNCLEAR = re.compile(r">|\b(commit|push|merge|rebase|reset|checkout|switch|restore|clean|stash|apply|cherry-pick|install|test|build|deploy|rm|mv|cp|tee|sed)\b")


class Shell:
    """Reads a command line the way a shell would and judges each simple command in it."""

    def __init__(self, places, cwd, remote=False):
        self.places, self.cwd, self.remote = places, cwd, remote
        self.vars, self.written, self.depth = {"HOME": HOME}, set(), 0

    # -- reading --

    def run(self, text):
        self.depth += 1
        if self.depth > 6:
            raise Refuse("a command nested this deep")
        try:
            self.parse(text, 0, None)
        except (IndexError, ValueError):  # not readable as shell
            if UNCLEAR.search(text):
                raise Refuse("this command cannot be read and names something that changes files")
        self.depth -= 1

    def parse(self, s, i, stop):
        """Judge every command from s[i] to the closing `stop` character; returns the index after it."""
        cmd, writes, docs, waiting, cwds = [], [], [], [], []
        word = want = feed = None
        piped = False

        def end_word():
            nonlocal word, want, feed
            if word is None:
                return
            if want is None:
                cmd.append(word)
            elif want.startswith("<<<"):
                feed = word
            elif want.startswith("<<"):
                docs.append((word, want == "<<-"))
            elif want == "<":
                feed = feed or "?"
            elif not (want == ">&" and re.fullmatch(r"\d*-?", word)):
                writes.append(word)
            word = want = None

        def end_command(pipe=False):
            nonlocal cmd, writes, docs, feed, piped
            end_word()
            if cmd or writes:
                item = (cmd, writes, feed or ("?" if piped else None))
                if docs:
                    waiting.append((docs, item))
                else:
                    self.command(*item)
            cmd, writes, docs, feed, piped = [], [], [], None, pipe

        while i < len(s):
            c = s[i]
            if c == stop and not cwds:
                end_command()
                return i + 1
            if c == "\n":
                end_command()
                i += 1
                for delims, item in waiting:
                    body = ""
                    for delim, tabs in delims:
                        lines = []
                        while i < len(s):
                            end = s.find("\n", i) % (len(s) + 1)
                            line, i = s[i:end], end + 1
                            if (line.lstrip("\t") if tabs else line) == delim:
                                break
                            lines.append(line)
                        body = "\n".join(lines)
                    self.command(item[0], item[1], body)
                waiting = []
            elif c in " \t\r":
                end_word()
                i += 1
            elif c == "#" and word is None:
                i = s.find("\n", i) % (len(s) + 1)
            elif s.startswith("((", i) and word is None and not cmd:
                i = s.index("))", i) + 2
            elif c in "<>" and s[i + 1:i + 2] == "(":
                end_word()
                i = self.nested(s, i + 2, ")")
                word = "/dev/fd/9"
            elif c in "<>" or s.startswith("&>", i):
                if word is not None and word.isdigit():
                    word = None
                end_word()
                want = re.match(r"&>>?|<<<|<<-?|<>|<&|<|>>|>\||>&|>", s[i:]).group()
                i += len(want)
                want = "<" if want == "<&" else want
            elif c in ";&|()":
                if c == "(":
                    cwds.append(self.cwd)
                end_command(pipe=c == "|" and s[i + 1:i + 2] != "|" and s[i - 1:i] != "|")
                if c == ")" and cwds:
                    self.cwd = cwds.pop()
                i += 1
            else:
                part, i, quoted = self.piece(s, i)
                pieces = [part] if quoted or not re.search(r"\s", part) else part.split()
                for n, p in enumerate(pieces):  # an unquoted variable splits into words
                    if n:
                        end_word()
                    word = (word or "") + p
        if stop:
            raise ValueError("never closed")
        end_command()
        for _, item in waiting:
            self.command(*item)
        return i

    def nested(self, s, i, stop):
        cwd = self.cwd
        i = self.parse(s, i, stop)
        self.cwd = cwd
        return i

    def piece(self, s, i):
        """One quoted, escaped, expanded or plain bit of a word: (text, next index, whether it was quoted)."""
        c = s[i]
        if c == "\\":
            return ("" if s[i + 1:i + 2] == "\n" else s[i + 1:i + 2]), i + 2, True
        if c == "'" or s.startswith("$'", i):
            start = i + (2 if c == "$" else 1)
            end = s.index("'", start)
            return s[start:end], end + 1, True
        if c == '"' or s.startswith('$"', i):
            out, i = "", i + (2 if c == "$" else 1)
            while s[i] != '"':
                if s[i] == "\\":
                    out, i = out + s[i + 1].replace("\n", ""), i + 2
                elif s[i] in "$`":
                    part, i = self.expand(s, i)
                    out += part
                else:
                    out, i = out + s[i], i + 1
            return out, i + 1, True
        if c in "$`":
            part, i = self.expand(s, i)
            return part, i, False
        return c, i + 1, True

    def expand(self, s, i):
        """A `$` or backtick; a value that cannot be told keeps its `$`, which no path check accepts."""
        if s[i] == "`":
            return "$()", self.nested(s, i + 1, "`")
        if s.startswith("$((", i):
            return "$()", s.index("))", i) + 2
        if s.startswith("$(", i):
            return "$()", self.nested(s, i + 2, ")")
        m = re.compile(r"\$(?:(\w+)|\{(\w+)\})").match(s, i)
        if m:
            return self.vars.get(m[1] or m[2], m[0]), m.end()
        return "$", i + 1

    # -- judging --

    def path(self, name):
        name = re.sub(r"^~(?=/|$)", lambda _: HOME, name)
        if self.remote or "$" in name or name.startswith("~") or not (name.startswith("/") or self.cwd):
            return None
        return os.path.join(self.cwd or "/", name)

    def write(self, name, what):
        path = self.path(name)
        self.places.check(path, what)
        self.written.add(os.path.realpath(path))

    def command(self, cmd, writes, feed):
        if cmd[:1] == ["[["]:
            return
        for name in writes:
            self.write(name, "a redirect")
        self.judge(cmd, feed)

    def judge(self, cmd, feed=None):
        while cmd and cmd[0] in KEYWORDS:
            cmd = cmd[1:]
        if cmd and cmd[0] in ("export", "local", "declare", "typeset", "readonly"):
            cmd = [w for w in cmd[1:] if "=" in w]
        while cmd and re.match(r"\w+\+?=", cmd[0]):
            key, _, value = cmd[0].partition("=")
            self.vars[key] = value
            cmd = cmd[1:]
        if not cmd or cmd[0] in ("for", "case", "select", "function"):
            return
        full, args = cmd[0], cmd[1:]
        if "$" in full:
            raise Refuse("a command whose name is only known when it runs")
        name = os.path.basename(full).lower()
        plain = [a for a in args if not a.startswith("-")]

        if name in WRAPPERS:
            self.wrapper(name, args, feed)
        elif name in ("cd", "pushd", "popd"):
            self.cwd = None if name == "popd" or args[:1] == ["-"] else self.path(plain[0]) if plain else HOME
        elif name == "eval":
            self.run(" ".join(args))
        elif name in ("source", "."):
            self.file(args[0] if args else "$", "sh")
        elif name in SHELLS:
            self.shell(args, feed)
        elif INTERPRETER.match(name):
            self.interpreter(name, args, feed)
        elif name == "git":
            self.git(args)
        elif name == "gh":
            self.gh(args)
        elif name in HEAVY:
            first, second = (args + [""])[0], (plain + ["", ""])[1]
            group, reads = GROUPS.get(name, ((), ()))
            if name == "adb":  # which device, and looking at it
                rest = self.skip(args, "stHP", 0)
                first = (rest + [""])[0]
                if first == "shell" and rest[1:] and not ADB_CHANGES.search(" ".join(rest)):
                    return
            if not (first in ASK or first in HEAVY[name] or plain[:1] and plain[0] in HEAVY[name] or first in group and second in reads):
                raise Refuse("`%s` runs heavy or changing work" % " ".join([name] + args[:1]))
        elif name == "xcrun":
            if not words("list info --version --show-sdk-path --show-sdk-version --find -find -f") & set(args):
                raise Refuse("`xcrun` runs heavy or changing work")
        elif name in WRITERS:
            self.writer(name, args)
        elif name == "sed":
            if any(re.match(r"-[nErlsuz]*i|--in-place", a) for a in args):
                for a in {p for p in plain if p and self.path(p) and os.path.exists(self.path(p))} | {(plain or ["$"])[-1]}:
                    self.write(a, "`sed -i`")
        elif re.fullmatch(r"[gmn]?awk", name):
            if re.search(r'>\s*"|system\(|\|\s*"|inplace', " ".join(args)):
                raise Refuse("an `awk` that writes or runs something")
        elif name == "sort":
            for n, a in enumerate(args):
                if re.match(r"-[a-zA-Z]*o|--output", a):
                    self.write(a.partition("=")[2] or (args[n + 1:] + ["$"])[0], "`sort -o`")
        elif name in ("find", "gfind", "fd"):
            self.find(args)
        elif name == "curl":
            self.curl(args)
        elif name == "wget":
            if not re.search(r"(^| )-\w*O ?(-|/dev/null)( |$)|--spider", " ".join(args)):
                raise Refuse("`wget` saves a file")
        elif name in ARCHIVES:
            flags = (args or [""])[0]
            flags = flags if "tar" in name or flags.startswith("-") else ""
            if flags not in ("--list", "--help", "--version") and (
                    not set(flags) & set(ARCHIVES[name]) or "tar" in name and set(flags) & set("xcru")):
                raise Refuse("`%s` packs or unpacks files" % name)
        elif name == "dd":
            for a in args:
                if a.startswith("of="):
                    self.write(a[3:], "`dd`")
        elif name in ("sqlite3", "psql", "mysql"):
            if feed == "?" or SQL_CHANGES.search(" ".join(args) + " " + (feed or "")):
                raise Refuse("a database change")
        elif name == "ssh":
            rest = self.skip(args, "BbcDEeFIiJLlmOopQRSWw", 1)
            if rest or feed:
                Shell(self.places, None, remote=True).shell(["-c", " ".join(rest)] if rest else [], feed)
        elif name == "sftp":
            raise Refuse("`sftp` copies files")
        elif "/" in full and not re.match(r"/(usr|bin|sbin|opt|System|Applications)/", full):
            self.file(full, None)

    @staticmethod
    def skip(args, valued, positionals):
        """What is left after a command's own options and its first plain words."""
        i = 0
        while i < len(args):
            a = args[i]
            if a.startswith("-") and a != "-":
                i += 2 if not a.startswith("--") and a[-1] in valued else 1
            elif positionals:
                positionals, i = positionals - 1, i + 1
            else:
                break
        return args[i:]

    def wrapper(self, name, args, feed):
        if name == "command" and args[:1] and args[0] in ("-v", "-V"):
            return
        if name == "env" and any(a.startswith(("-S", "--split")) for a in args):
            raise Refuse("`env -S` hides the command it runs")
        rest = self.skip(args, *WRAPPERS[name])
        if name == "flock" and "-c" in args or name == "watch":
            return self.run(rest[-1] if name == "flock" and rest else args[args.index("-c") + 1] if "-c" in args else " ".join(rest))
        if name == "xargs" and rest:
            rest, feed = rest + ["$input"], None
        self.judge(rest, feed)

    def shell(self, args, feed):
        it = iter(args)
        for a in it:
            if a in ("-o", "+o", "-O"):
                next(it, None)
            elif re.match(r"-[a-z]*c", a):
                return self.run(next(it, ""))
            elif a == "-s" or a == "-":
                break
            elif not a.startswith(("-", "+")):
                return self.file(a, "sh")
        if feed == "?":
            raise Refuse("a script piped into a shell")
        if feed:
            self.run(feed)

    def interpreter(self, name, args, feed):
        it, quick = iter(args), False
        for a in it:
            if name.startswith(("perl", "ruby")) and re.match(r"-[a-z]*i", a):
                raise Refuse("an in-place edit")
            if a in ("--test", "--watch"):
                raise Refuse("a test or server run")
            if a in ("-m", "-Im"):
                module = next(it, "")
                if module != "json.tool":
                    raise Refuse("`%s -m %s`" % (name, module))
                return
            if a in ("--version", "-V", "-v", "--help"):
                quick = True
            elif a in ("-X", "-W", "-l", "-r", "--require", "--import"):
                next(it, None)
            elif re.match(r"-[a-zA-Z]*[ceEp]$|--(eval|print)$", a):
                return self.code(next(it, ""))
            elif a == "-":
                break
            elif not a.startswith("-"):
                return self.file(a, "code")
        if feed == "?":
            raise Refuse("a script piped into `%s`" % name)
        if feed and not quick:
            self.code(feed)

    def code(self, text):
        runs = CODE_RUNS.search(text)
        if runs:
            raise Refuse("a script that removes files, starts programs or serves (`%s`)" % runs[0].strip())
        for m in CODE_WRITES.finditer(text):
            for name in self.written_by(next(g for g in m.groups() if g is not None).split("open(")[-1], text):
                self.write(name, "a script")

    def written_by(self, expr, text, depth=0):
        """The file names an expression in a script can stand for; "$" when that cannot be told."""
        names = [""]
        for term in expr.split("+"):
            quoted = re.findall(r"""'([^'\n]*)'|"([^"\n]*)\"""", term)
            if len(quoted) == 1 and re.fullmatch(r"""[\w.()\s]*(['"]).*\1[()\s]*""", term):
                found = ["".join(quoted[0])]
            elif re.fullmatch(r"\s*\w+\s*", term) and depth < 4:
                values = re.findall(r"(?:^|[;\n])\s*(?:const |let |var )?%s\s*=(?!=)\s*([^;\n]+)" % term.strip(), text)
                found = [n for v in values for n in self.written_by(v, text, depth + 1)] or ["$"]
            else:
                found = ["$"]
            names = [a + b for a in names for b in found][:50]
        return names

    def file(self, name, kind):
        """A script file is judged by what is in it."""
        path = self.path(name)
        try:
            if not path or os.path.realpath(path) in self.written or not os.path.isfile(path):
                raise OSError
            with open(path, "rb") as f:
                data = f.read(4096)
                if b"\0" in data:
                    return  # a compiled program
                text = (data + f.read(1000000)).decode("utf-8", "replace")
        except OSError:
            raise Refuse("a script that cannot be read beforehand")
        if kind == "code" or kind is None and re.match(r"#!.*(python|node|ruby|perl|osascript)", text):
            self.code(text)
        else:
            self.run(text)

    def git(self, args):
        rest = args
        while rest and rest[0].startswith("-") and rest[0] not in GIT_READS:
            rest = rest[2 if rest[0] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1:]
        if not rest:
            return
        sub, more = rest[0], rest[1:]
        first = (more + [""])[0]
        plain = [a for a in more if not a.startswith("-")]
        if sub in GIT_READS:
            for n, a in enumerate(more):
                if a.startswith("--output") and not a.startswith("--output-indicator"):
                    self.write(a.partition("=")[2] or (more[n + 1:] + ["$"])[0], "`git --output`")
            return
        if sub in ("branch", "tag"):
            if all(LISTING.match(a) for a in more if a.startswith("-")) and (not plain or any(LIST_ARG.match(a) for a in more)):
                return
        elif sub == "symbolic-ref":
            if len(plain) == 1 and not {"-d", "--delete"} & set(more):
                return
        elif first in GIT_SUB_READS.get(sub, ()) or sub == "config" and len(more) == 1 and plain:
            return
        raise Refuse("`git %s`" % " ".join([sub] + ([first] if sub in GIT_SUB_READS and first else [])))

    def gh(self, args):
        rest = self.skip(args, "R", 0)
        group, more = (rest + [""])[0], rest[1:]
        verb = (self.skip(more, "R", 0) + [""])[0]
        if group == "api":
            return self.gh_api(more)
        if group in ("", "search", "status", "version", "help") or verb in GH_READS or (group, verb) == ("auth", "switch") \
                or {"--help", "--version"} & set(args):
            return
        raise Refuse("`gh %s %s`" % (group, verb))

    @staticmethod
    def gh_api(args):
        text = "\n".join(args)
        method = re.search(r"(?m)^(?:-X|--method)[=\n]?(\w+)", text)
        body = re.search(r"(?m)^(-[fF]|--field|--raw-field|--input)", text)
        if "graphql" in args:
            if re.search(r"\bmutation\b|=@|^--input", text, re.M):
                raise Refuse("a `gh api` write")
        elif method[1].upper() not in ("GET", "HEAD") if method else body:
            raise Refuse("a `gh api` write")

    def writer(self, name, args):
        if args and args[0] in ("--help", "--version"):
            return
        kind, valued = WRITERS[name]
        operands, it = [], iter(args)
        for a in it:
            if a.startswith("-") and a != "-":
                if not a.startswith("--") and a[-1] in valued:
                    next(it, None)
            else:
                operands.append(a)
        if kind == "mode":
            operands = operands[1:]
        if kind == "last":
            operands = operands[-1:] if len(operands) > 1 else []
        if not operands and name != "tee":
            raise Refuse("`%s` changes files" % name)
        for a in operands:
            self.write("$" if ":" in a and name in ("rsync", "scp") else a, "`%s`" % name)

    def find(self, args):
        starts = []
        for a in args:
            if a.startswith(("-", "(", "!")):
                break
            starts.append(a)
        for n, a in enumerate(args):
            if a == "-delete":
                for p in starts or ["."]:
                    self.write(p, "`find -delete`")
            elif a.startswith(("-fprint", "-fls")):
                self.write((args[n + 1:] + ["$"])[0], "`find %s`" % a)
            elif a in ("-exec", "-execdir", "-ok", "-okdir", "-x", "-X", "--exec", "--exec-batch"):
                inner = []
                for w in args[n + 1:]:
                    if w in (";", "+"):
                        break
                    inner.append(w.replace("{}", "$found"))
                self.judge(inner)

    def curl(self, args):
        method, body, get, saves = None, False, False, []
        it = iter(args)
        for a in it:
            if a.startswith("--"):
                key, _, value = a[2:].partition("=")
                if key in ("output", "cookie-jar", "dump-header", "output-dir"):
                    saves.append(value or next(it, "$"))
                elif key == "remote-name":
                    saves.append(".")
                elif key == "request":
                    method = value or next(it, "")
                elif key == "get":
                    get = True
                elif key.startswith(("data", "form", "upload-file", "json", "config")):
                    body = True
            elif a.startswith("-"):
                for n, c in enumerate(a[1:], 2):
                    if c == "O":
                        saves.append(".")
                    elif c == "G":
                        get = True
                    elif c in "AbcCdDeEFhHKmoPQrtTuUwxXyYz":
                        value = a[n:] or next(it, "")
                        if c in "ocD":
                            saves.append(value)
                        elif c == "X":
                            method = value
                        elif c in "dFTK":
                            body = True
                        break
        if method and method.upper() not in ("GET", "HEAD", "OPTIONS") or body and not get:
            raise Refuse("a `curl` that sends or changes data")
        for name in saves:
            if name != "-":
                self.write(name, "`curl`")


# ---------- the hooks ----------

def check_read(tool):
    path = os.path.realpath(tool.get("file_path") or "")
    if inside(path, MEEPO) or in_memory(path) or not os.path.isfile(path) or path.lower().endswith(".pdf"):
        return
    start, limit = max(int(tool.get("offset") or 1) - 1, 0), tool.get("limit")
    if limit is not None and int(limit) <= MAX_LINES:
        return
    with open(path, "rb") as f:
        if b"\0" in f.read(4096):
            return  # an image or another binary
        f.seek(0)
        if sum(1 for _ in islice(f, start, start + MAX_LINES + 1)) > MAX_LINES:
            raise Refuse("reading more than %d lines: send a scout, or read a part (offset and limit)" % MAX_LINES)


def before_tool(hook):
    name, tool, places = hook.get("tool_name", ""), hook.get("tool_input") or {}, Places(hook)
    if name in ("Edit", "Write", "NotebookEdit"):
        path = tool.get("file_path") or tool.get("notebook_path") or ""
        places.check(os.path.join(hook.get("cwd") or "/", path), "`%s`" % name)
    elif name in ("Bash", "Monitor", "PowerShell"):
        Shell(places, hook.get("cwd")).run(tool.get("command") or "")
    elif name == "Read":
        check_read(tool)
    elif any(isinstance(v, str) and (says_stop(v) or ONCE.match(v.strip())) for v in tool.values()):
        raise Refuse("a message that would switch the lock off, which only the user does")


def shorten(text, room):
    if len(text) <= room:
        return text
    head = room * 2 // 3
    return "%s\n\n[meepo lock: %d characters cut here; have a worker read the rest]\n\n%s" % (
        text[:head], len(text) - room, text[head - room:])


def after_bash(hook):
    out = hook.get("tool_response")
    if not isinstance(out, dict) or out.get("isImage") or out.get("persistedOutputPath"):
        return None  # very long output already reaches Claude as a file path and a short preview
    stdout, stderr = out.get("stdout") or "", out.get("stderr") or ""
    if len(stdout) + len(stderr) <= MAX_CHARS:
        return None
    stderr = shorten(stderr, MAX_CHARS // 3)
    return dict(out, stdout=shorten(stdout, MAX_CHARS - min(len(stderr), MAX_CHARS // 3)), stderr=stderr)


def reminder():
    skill = os.path.join(os.path.dirname(os.path.abspath(__file__)), "SKILL.md")
    with open(skill, encoding="utf-8") as f:
        rules = re.search(r"(?ms)^## Hard rules\n(.*?)(?=^## )", f.read())[1].strip()
    return ("This session is in meepo mode: it is the commander, and workers do the work. "
            "The hard rules, word for word; no summary may loosen them or add exceptions:\n\n%s\n\n"
            "The rest of the role is in %s: it is reread now, then the board, before anything else." % (rules, skill))


def switch_on(state):
    os.makedirs(LOCK, mode=0o700, exist_ok=True)
    for old in os.scandir(LOCK):
        if time.time() - old.stat().st_mtime > STALE_DAYS * 86400:
            os.remove(old.path)
    with open(state, "w") as f:
        f.write("{}")


def main():
    hook = json.load(sys.stdin)
    if hook.get("agent_id"):  # a worker inside this session
        return
    event, state = hook["hook_event_name"], os.path.join(LOCK, os.path.basename(hook["session_id"]))
    answer = {"hookEventName": event}

    if event == "UserPromptSubmit":
        prompt, on = hook.get("prompt") or "", os.path.exists(state)
        if not on and "/meepo" not in prompt:
            return
        text = own_words(prompt)
        if re.match(r"/meepo(\s|$)", text):
            return switch_on(state)
        if not on:
            return
        os.utime(state)
        if says_stop(text):
            os.remove(state)
            answer["additionalContext"] = "The user ended meepo mode: the meepo lock is off for this session."
        elif ONCE.match(text):
            with open(state, "w") as f:
                json.dump({"lifted": hook.get("prompt_id")}, f)
            answer["additionalContext"] = "The user lifted the meepo lock for this turn only."
        else:
            return
    elif event == "PostToolUse" and hook.get("tool_name") == "Skill":
        if (hook.get("tool_input") or {}).get("skill") == "meepo":
            switch_on(state)
        return
    elif not os.path.exists(state):
        return
    elif event == "SessionStart":
        answer["additionalContext"] = reminder()
    else:
        with open(state) as f:
            lifted = json.load(f).get("lifted")
        if lifted and lifted == hook.get("prompt_id"):
            return
        if event == "PostToolUse":
            answer["updatedToolOutput"] = after_bash(hook)
            if not answer["updatedToolOutput"]:
                return
        else:
            try:
                return before_tool(hook)
            except Refuse as why:
                answer.update(permissionDecision="deny", permissionDecisionReason=(
                    "Meepo lock: %s. The commander does not do this itself: hand this to a worker, "
                    "and do not look for another way around." % why))
    print(json.dumps({"hookSpecificOutput": answer}))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # a broken lock never blocks the session
        print("meepo lock failed, call let through: %r" % e, file=sys.stderr)
        sys.exit(1)
