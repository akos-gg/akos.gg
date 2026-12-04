#!/usr/bin/env python3
"""Agent Wrapped: turn your local coding-agent history into stats, then into a story page.

Standard library only. Reads local files only and sends nothing anywhere.

  python3 collect.py                          # writes wrapped-stats.json + wrapped-prompts.txt
  python3 collect.py --claude-ai ~/Downloads/claude-export   # also read a claude.ai data export
  python3 collect.py --render template.html --extras extras.json --out wrapped.html

Sources it understands:
  Claude Code  ~/.claude/projects/**/*.jsonl and ~/.claude/history.jsonl
  Codex CLI    ~/.codex/sessions/**/*.jsonl
  claude.ai    the conversations.json from Settings > Privacy > Export data (optional)
"""
import argparse, collections, datetime as dt, difflib, glob, json, os, random, re, statistics, sys

C = collections.Counter
HOME = os.path.expanduser("~")
LOCAL_TZ = dt.datetime.now().astimezone().tzinfo

# Words that say something about how a person talks. The signature word is the most used of these.
EXPRESSIVE = """why alright okay ok please wait actually hmm lol nice cool perfect great awesome again still
really seriously wtf damn oops sorry thanks hey wow basically literally honestly maybe sure exactly
weird interesting love hate ugh yay hmmm bro dude lets""".split()
STOP = set("""the a an to and of i in is it this that for on be with you we can my what are do so if not have me
its it's as at from or but there all just they by how should was will which also then one our these any did does
need want use run add would make get now than them up out like dont don't only about when where your yes no
im i'm there's thats that's whats what's into some more here other been has had could after before over can't
cant us he she his her their it'll i'll you're were being too very much many also e g t s d c b f x y n""".split())
LANG = {".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript", ".jsx": "JavaScript",
        ".cjs": "JavaScript", ".mjs": "JavaScript", ".md": "Markdown", ".html": "HTML", ".css": "CSS",
        ".go": "Go", ".rs": "Rust", ".java": "Java", ".kt": "Kotlin", ".swift": "Swift", ".rb": "Ruby",
        ".php": "PHP", ".sql": "SQL", ".tf": "Terraform", ".sh": "Shell", ".yml": "YAML", ".yaml": "YAML",
        ".json": "JSON", ".astro": "Astro", ".vue": "Vue", ".svelte": "Svelte", ".c": "C", ".cpp": "C++",
        ".cs": "C#", ".dart": "Dart", ".ex": "Elixir", ".scala": "Scala", ".lua": "Lua"}


# Harness text that lands in the user turn but was not typed by the person.
NOT_TYPED = re.compile(r"^(This session is being continued|Context handoff|\[Assistant quote\]|Claude is unauthenticated|"
                       r"T3 Code stopped watching|Delegated task|Overnight prep|Command id)|<system-reminder>")
NOISE = re.compile(r"\[(Attached image|Pasted text|Image)[^\]]*\]|https?://\S+|(~|/)[\w./@-]*/[\w.@-]+|`[^`]*`")


SWEARS = re.compile(r"\b(fuck\w*|shit\w*|damn\w*|wtf|crap|bullshit|ffs|bloody|bastard\w*|goddamn)\b", re.I)
ANNOYED = re.compile(r"\b(again|still|wtf|seriously|not working|doesn'?t work|broken|failing|failed|why (is|does|did)|stop)\b|!{2,}", re.I)
HAPPY = re.compile(r"\b(thanks|thank you|perfect|great|nice|awesome|love|amazing|works|beautiful|cool)\b", re.I)
SHOUT = re.compile(r"\b[A-Z]{3,}\b(\s+\b[A-Z]{2,}\b){2,}")
# Moments the agent got it wrong, in the person's words. Fuel for "make no mistakes".
OOPS = re.compile(r"\b(no,? no|that'?s (not|wrong)|this is wrong|you (broke|deleted|removed|forgot|missed|ignored|did a)|"
                  r"why (did|would|have) you|i (said|told you|asked)|not what i|revert|undo|roll ?back|stop doing|"
                  r"don'?t do that|never do|you'?re wrong|still (not|broken|failing|wrong)|again\?|wtf|what the f|"
                  r"you (said|claimed) .{0,40}but|it'?s broken|made (it|this) worse)\b", re.I)
PERFECT = re.compile(r"make no mistakes?|don'?t make (any )?mistakes|no mistakes|be careful|carefully|double[- ]check|"
                     r"triple[- ]check|make sure", re.I)
APPROVALS = {"yes", "y", "ok", "okay", "go", "continue", "proceed", "do it", "yes please", "sure", "yep", "yeah",
             "go ahead", "lgtm", "ship it", "yes lets do it", "yes lets do it now", "alright", "done"}


def typos(words):
    """Rare words one keystroke away from a word the person types all the time."""
    vocab = [w for w, c in words.items() if c >= 8 and len(w) >= 4]
    out = []
    for w, c in words.items():
        if c > 2 or len(w) < 5 or w in STOP:
            continue
        m = difflib.get_close_matches(w, vocab, n=1, cutoff=0.86)
        if not m or words[m[0]] < 15 * c or w.startswith(m[0]) or m[0].startswith(w) or w.endswith(m[0]):
            continue  # real words like plurals and "theme"/"them" are not typos
        out.append((words[m[0]], w, m[0], c))
    return [{"typo": w, "meant": m, "count": c} for _, w, m, c in sorted(out, reverse=True)[:12]]


def ts_parse(v):
    if v is None:
        return None
    try:
        if isinstance(v, (int, float)):
            return dt.datetime.fromtimestamp(v / 1000 if v > 1e11 else v, LOCAL_TZ)
        return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(LOCAL_TZ)
    except Exception:
        return None


def project_name(path):
    if not path:
        return None
    p = path.rstrip("/")
    if "/worktrees/" in p:
        return p.split("/worktrees/")[1].split("/")[0]
    if p in (HOME, "/") or "/scratch" in p or p.startswith(("/tmp", "/private/tmp", "/var/folders")):
        return None
    return os.path.basename(p)


def bash_word(cmd):
    s = cmd.strip()
    for _ in range(5):
        s = re.sub(r"^cd\s+\S+\s*(&&|;)\s*", "", s)
        s = re.sub(r"^(\w+=\S*\s+)+", "", s)
        s = re.sub(r"^(sudo|time|timeout\s+\S+|env|exec|nohup)\s+", "", s)
    w = os.path.basename(s.split()[0]) if s.split() else ""
    shell_words = {"for", "while", "if", "until", "do", "then", "export", "echo", "set", "source", "true", "test",
                   "local", "printf", "read", "case", "eval", "wait", "sleep"}
    return w if re.fullmatch(r"[\w.+-]{1,24}", w) and w not in shell_words else None


def pretty_tool(n):
    if n.startswith("mcp__"):
        parts = n.split("__")
        srv = re.sub(r"^claude_ai_", "", parts[1]).replace("_", " ")
        tool = re.sub(rf"^{re.escape(parts[1].split('_')[-1].lower())}[-_]", "", parts[-1].lower()).replace("_", " ").replace("-", " ")
        return f"{srv}: {tool}" if len(parts) > 2 else srv
    return {"shell": "Shell", "exec_command": "Shell", "local_shell": "Shell", "apply_patch": "Edit"}.get(n, n)


class Stats:
    def __init__(self):
        self.prompts = []          # (datetime, project, text, source)
        self.tools, self.apps, self.bash, self.models = C(), C(), C(), C()
        self.files, self.langs, self.slash = C(), C(), C()
        self.tokens = C()
        self.sessions, self.subagents, self.workflows = 0, 0, 0
        self.commits, self.prs, self.edits, self.interrupts = 0, 0, 0, 0
        self.spans, self.session_tools = [], []
        self.sources = set()

    def tool(self, name, inp, counter):
        self.tools[pretty_tool(name)] += 1
        counter[0] += 1
        if name.startswith("mcp__"):
            self.apps[re.sub(r"^claude_ai_", "", name.split("__")[1]).replace("_", " ")] += 1
        if name in ("Agent", "Task", "spawn_agent", "delegate_task") or name.endswith("delegate_task"):
            self.subagents += 1
        if name == "Workflow":
            self.workflows += 1
        cmd = None
        if name == "Bash":
            cmd = inp.get("command", "")
        elif name in ("shell", "exec_command", "local_shell"):
            c = inp.get("command") or inp.get("cmd") or ""
            cmd = c[-1] if isinstance(c, list) and c else str(c)
        if cmd:
            w = bash_word(cmd)
            if w:
                self.bash[w] += 1
            self.commits += len(re.findall(r"\bgit\b[^|;&]*\bcommit\b", cmd))
            self.prs += cmd.count("gh pr create")
        if name in ("Edit", "Write", "MultiEdit", "NotebookEdit", "apply_patch"):
            self.edits += 1
            paths = [inp.get("file_path") or inp.get("path") or ""]
            if name == "apply_patch":
                paths = re.findall(r"\*\*\* (?:Update|Add) File: (\S+)", json.dumps(inp))
            for p in paths:
                if p:
                    self.files[os.path.basename(p)] += 1
                    self.langs[LANG.get(os.path.splitext(p)[1].lower(), None)] += 1


def read_jsonl(path):
    try:
        with open(path, errors="ignore") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except Exception:
                    pass
    except OSError:
        return


def claude_code(S):
    root = os.path.join(HOME, ".claude", "projects")
    seen = set()
    for f in glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True):
        sub = "/subagents/" in f
        first = last = None
        counter = [0]
        for e in read_jsonl(f):
            T = ts_parse(e.get("timestamp"))
            if not T:
                continue
            if not sub:
                first = first or T
                last = T
            m = e.get("message") or {}
            if e.get("type") == "assistant":
                u = m.get("usage") or {}
                S.tokens["input"] += u.get("input_tokens") or 0
                S.tokens["output"] += u.get("output_tokens") or 0
                S.tokens["cache_read"] += u.get("cache_read_input_tokens") or 0
                S.tokens["cache_write"] += u.get("cache_creation_input_tokens") or 0
                if m.get("model") and not m["model"].startswith("<"):
                    S.models[m["model"]] += 1
                for c in m.get("content") or []:
                    if isinstance(c, dict) and c.get("type") == "tool_use":
                        S.tool(c.get("name", "?"), c.get("input") or {}, counter)
            elif e.get("type") == "user" and not sub and not e.get("isMeta") and not e.get("isSidechain"):
                c = m.get("content")
                if isinstance(c, list):
                    if any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
                        continue
                    c = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
                if not isinstance(c, str) or not c.strip():
                    continue
                sc = re.search(r"<command-name>(/[\w:-]+)</command-name>", c)
                if sc:
                    S.slash[sc.group(1)] += 1
                    continue
                if "[Request interrupted" in c:
                    S.interrupts += 1
                    continue
                if c.lstrip().startswith(("<", "Caveat:")):
                    continue
                key = (c[:80], int(T.timestamp()) // 300)
                if key in seen:  # resumed sessions copy earlier turns into the new file
                    continue
                seen.add(key)
                S.prompts.append((T, project_name(e.get("cwd")), c, "claude-code"))
        if first and not sub:
            S.sessions += 1
            S.spans.append((last - first).total_seconds() / 3600)
            S.session_tools.append(counter[0])
            S.sources.add("Claude Code")
    for e in read_jsonl(os.path.join(HOME, ".claude", "history.jsonl")):
        T, txt = ts_parse(e.get("timestamp")), e.get("display") or ""
        if not T or not txt.strip():
            continue
        if txt.startswith("/"):
            S.slash[txt.split()[0]] += 1
            continue
        b = int(T.timestamp()) // 300
        if any((txt[:80], b + d) in seen for d in (-1, 0, 1)):
            continue
        S.prompts.append((T, project_name(e.get("project")), txt, "claude-code"))
        S.sources.add("Claude Code")


def codex(S):
    for f in glob.glob(os.path.join(HOME, ".codex", "sessions", "**", "*.jsonl"), recursive=True):
        first = last = None
        cwd, counter, tok = None, [0], None
        for e in read_jsonl(f):
            T = ts_parse(e.get("timestamp"))
            p = e.get("payload") or {}
            if T:
                first = first or T
                last = T
            t = e.get("type")
            if t in ("session_meta", "turn_context"):
                cwd = p.get("cwd") or cwd
                if p.get("model"):
                    S.models[p["model"]] += 1
            elif t == "event_msg" and p.get("type") == "user_message" and T:
                msg = p.get("message") or ""
                if msg.strip() and not msg.lstrip().startswith("<"):
                    S.prompts.append((T, project_name(cwd), msg, "codex"))
            elif t == "event_msg" and p.get("type") == "token_count":
                tok = ((p.get("info") or {}).get("total_token_usage")) or tok
            elif t == "response_item" and p.get("type") in ("function_call", "custom_tool_call", "local_shell_call"):
                args = p.get("arguments") or p.get("input") or p.get("action") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {"patch": args}
                S.tool(p.get("name") or "local_shell", args if isinstance(args, dict) else {}, counter)
        if tok:
            S.tokens["input"] += tok.get("input_tokens", 0) - tok.get("cached_input_tokens", 0)
            S.tokens["cache_read"] += tok.get("cached_input_tokens", 0)
            S.tokens["output"] += tok.get("output_tokens", 0)
        if first:
            S.sessions += 1
            S.spans.append((last - first).total_seconds() / 3600)
            S.session_tools.append(counter[0])
            S.sources.add("Codex")


def claude_ai(S, path):
    if os.path.isdir(path):
        path = os.path.join(path, "conversations.json")
    try:
        convs = json.load(open(path))
    except Exception as ex:
        print(f"could not read claude.ai export at {path}: {ex}", file=sys.stderr)
        return
    for cv in convs:
        msgs = cv.get("chat_messages") or []
        times = [ts_parse(m.get("created_at")) for m in msgs if m.get("created_at")]
        if times:
            S.sessions += 1
            S.spans.append((max(times) - min(times)).total_seconds() / 3600)
            S.session_tools.append(0)
        for m in msgs:
            T = ts_parse(m.get("created_at"))
            txt = m.get("text") or " ".join(c.get("text", "") for c in m.get("content") or [] if isinstance(c, dict))
            if m.get("sender") == "human" and T and txt.strip():
                S.prompts.append((T, "claude.ai", txt, "claude.ai"))
    S.sources.add("claude.ai")


def personality(d):
    p = max(d["prompts"], 1)
    h = d["hours"]
    night = (sum(h[22:]) + sum(h[:5])) / p
    early = sum(h[5:9]) / p
    weekend = (d["dow"][5] + d["dow"][6]) / p
    why = d["word_counts"].get("why", 0) / p
    please = d["please"] / p
    scores = {
        "conductor": d["subagents"] / 150 + d["workflows"] / 40,
        "shipper": (d["commits"] + 3 * d["prs"]) / 400,
        "detective": why / 0.05,
        "night_owl": night / 0.18,
        "early_bird": early / 0.2,
        "novelist": d["median_words"] / 45,
        "speedrunner": 7 / max(d["median_words"], 1),
        "diplomat": please / 0.07,
        "explorer": len(d["projects_all"]) / 12,
        "weekend_warrior": weekend / 0.25,
    }
    order = sorted(scores, key=scores.get, reverse=True)
    return order[0], order[1]


def collect(args):
    S = Stats()
    claude_code(S)
    codex(S)
    if args.claude_ai:
        claude_ai(S, os.path.expanduser(args.claude_ai))
    # drop automated prompts: the same opening repeated many times is a bot, not a person
    # side chats wrap the person's message; keep only what they typed
    S.prompts = [(T, pr, txt.split("User message:", 1)[1].strip() if txt.startswith("You are in a side chat") and "User message:" in txt else txt, src)
                 for T, pr, txt, src in S.prompts]
    heads = C(t[2][:40] for t in S.prompts)
    P = sorted((t for t in S.prompts if heads[t[2][:40]] <= 15 and not NOT_TYPED.search(t[2])), key=lambda t: t[0])
    if args.since:
        since = dt.date.fromisoformat(args.since)
        P = [t for t in P if t[0].date() >= since]
    if not P:
        sys.exit("No prompts found. Is this the machine where you use your agent?")
    texts = [t[2] for t in P]
    words = C(w for x in texts if len(x) < 1200 for w in re.findall(r"[a-z']+", NOISE.sub(" ", x).lower()))
    hours, dow, days = [0] * 24, [0] * 7, C()
    for T, *_ in P:
        hours[T.hour] += 1
        dow[T.weekday()] += 1
        days[T.date()] += 1
    nights = [t for t in P if t[0].hour < 5]
    latest = max(nights, key=lambda t: (t[0].hour, t[0].minute)) if nights else None
    projects = C(t[1] for t in P if t[1])
    bd, bn = days.most_common(1)[0]
    sig = max(EXPRESSIVE, key=lambda w: words[w])
    cloud = [w for w, _ in words.most_common(400) if w not in STOP and len(w) > 2 and w != sig][:11]
    lens = [len(x.split()) for x in texts]
    d = {
        "generated": dt.date.today().isoformat(),
        "sources": sorted(S.sources),
        "range": {"first": P[0][0].date().isoformat(), "last": P[-1][0].date().isoformat()},
        "prompts": len(P),
        "active_days": len(days),
        "median_words": int(statistics.median(lens)),
        "longest_words": max(lens),
        "total_words": sum(lens),
        "questions": sum("?" in x for x in texts),
        "hours": hours,
        "dow": dow,
        "busiest_day": {"date": bd.isoformat(), "count": bn,
                        "topics": [t[2][:90] for t in P if t[0].date() == bd][:12]},
        "latest_night": {"time": latest[0].strftime("%H:%M"), "date": latest[0].date().isoformat()} if latest else None,
        "after_midnight": len(nights),
        "weekend": dow[5] + dow[6],
        "projects": [{"name": n, "count": c} for n, c in projects.most_common(6)],
        "projects_all": list(projects),
        "tools": [{"name": n, "count": c} for n, c in S.tools.most_common(8)],
        "tool_calls": sum(S.tools.values()),
        "apps": [{"name": n, "count": c} for n, c in S.apps.most_common(6)],
        "bash": [{"cmd": n, "count": c} for n, c in S.bash.most_common(8)],
        "commits": S.commits, "prs": S.prs, "edits": S.edits,
        "top_file": dict(zip(("name", "count"), S.files.most_common(1)[0])) if S.files else None,
        "langs": [{"name": n, "count": c} for n, c in S.langs.most_common(7) if n][:5],
        "models": [{"name": n, "count": c} for n, c in S.models.most_common(5)],
        "tokens": dict(S.tokens),
        "sessions": S.sessions, "subagents": S.subagents, "workflows": S.workflows,
        "longest_session_hours": round(max(S.spans), 1) if S.spans else 0,
        "max_tools_in_session": max(S.session_tools) if S.session_tools else 0,
        "signature": {"word": sig, "count": words[sig]},
        "cloud": [{"word": w, "count": words[w]} for w in cloud],
        "word_counts": {w: words[w] for w in EXPRESSIVE if words[w]},
        "please": words["please"] + words["pls"], "thanks": words["thanks"] + words["thank"] + words["thx"],
        "slash": [{"cmd": n, "count": c} for n, c in S.slash.most_common(5)],
        "interrupts": S.interrupts,
        "repeats": [{"text": n, "count": c} for n, c in C(x.strip().lower() for x in texts if 2 < len(x) < 30).most_common(6) if c > 2],
    }
    months = collections.OrderedDict()
    for T, _, x, _ in P:
        m = months.setdefault(T.strftime("%Y-%m"), {"month": T.strftime("%Y-%m"), "prompts": 0, "annoyed": 0, "happy": 0})
        m["prompts"] += 1
        m["annoyed"] += bool(ANNOYED.search(x) or SWEARS.search(x) or SHOUT.search(x))
        m["happy"] += bool(HAPPY.search(x))
    d["moods"] = [m for m in months.values() if m["prompts"] >= 10]
    d["swears"] = sum(len(SWEARS.findall(x)) for x in texts)
    d["shouts"] = sum(bool(SHOUT.search(x)) for x in texts)
    d["exclaims"] = sum(x.count("!") for x in texts)
    d["approvals"] = sum(x.strip().lower().rstrip(".!") in APPROVALS for x in texts)
    d["typos"] = typos(words)
    oops = [t for t in P if OOPS.search(t[2])]
    d["mistakes"] = {"count": len(oops), "asked_perfect": sum(bool(PERFECT.search(x)) for x in texts),
                     "worst_month": C(t[0].strftime("%Y-%m") for t in oops).most_common(1)[0][0] if oops else None}
    d["personality"], d["personality_runner_up"] = personality(d)
    json.dump(d, open(args.out_stats, "w"), indent=1, default=str)
    # a sample for the agent to pick quotes from; stays on this machine
    rnd = random.Random(7)
    pool = [t for t in P if 25 < len(t[2]) < 260]
    pick = rnd.sample(pool, min(120, len(pool)))
    spicy = [t for t in P if re.search(r"\b(why|wtf|seriously|damn|shit|fuck|lol|love|again|still)\b", t[2].lower())]
    pick += rnd.sample(spicy, min(40, len(spicy)))
    line = lambda t: f"{t[0]:%Y-%m-%d %H:%M} [{t[1] or '-'}] {' '.join(t[2].split())[:240]}\n"
    with open(args.out_prompts, "w") as f:
        f.write("## Random sample\n")
        f.writelines(line(t) for t in sorted(set(pick), key=lambda t: t[0]))
        f.write("\n## When things went south (candidates for happy little accidents)\n")
        f.writelines(line(t) for t in sorted(rnd.sample(oops, min(60, len(oops))), key=lambda t: t[0]))
    print(f"wrote {args.out_stats} and {args.out_prompts}: {d['prompts']} prompts, {d['range']['first']} to "
          f"{d['range']['last']}, sources {', '.join(d['sources'])}, personality {d['personality']}")


def render(args):
    data = json.load(open(args.out_stats))
    data["extras"] = json.load(open(args.extras)) if args.extras else {}
    html = open(args.render).read()
    blob = json.dumps(data, default=str).replace("</", "<\\/")
    if "/*__WRAPPED_DATA__*/null" not in html:
        sys.exit("template is missing the /*__WRAPPED_DATA__*/null placeholder")
    open(args.out, "w").write(html.replace("/*__WRAPPED_DATA__*/null", blob))
    print(f"wrote {os.path.abspath(args.out)}")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--claude-ai", help="path to a claude.ai export folder or its conversations.json")
    a.add_argument("--since", help="only count prompts from this date (YYYY-MM-DD)")
    a.add_argument("--out-stats", default="wrapped-stats.json")
    a.add_argument("--out-prompts", default="wrapped-prompts.txt")
    a.add_argument("--render", help="template.html to fill")
    a.add_argument("--extras", help="extras.json written by the agent")
    a.add_argument("--out", default="wrapped.html")
    args = a.parse_args()
    render(args) if args.render else collect(args)
