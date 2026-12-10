#!/usr/bin/env python3
"""negatrap: find .gitignore rules that never decide anything.

Evaluates every path in a repo with real gitignore semantics (last match wins,
an excluded parent directory cannot be re-included) and reports, per rule,
whether it is ever the deciding rule.
"""
import argparse, json, os, re, subprocess, sys

SECRET = re.compile(r"(\.env($|\.)|\.pem$|\.key$|id_rsa|secret|credential|\.p12$|\.pfx$|\.npmrc$|\.netrc$)", re.I)


class Rule:
    def __init__(self, line, no, text):
        self.no, self.raw, self.neg, self.dir_only = no, text, False, False
        p = line
        if p.startswith("!"):
            self.neg, p = True, p[1:]
        if p.endswith("/"):
            self.dir_only, p = True, p.rstrip("/")
        self.anchored = "/" in p
        p = p.lstrip("/")
        self.rx = re.compile("^" + ("" if self.anchored else "(?:.*/)?") + glob_rx(p) + "$")
        self.decided = 0
        self.matched = 0

    def match(self, path, is_dir):
        if self.dir_only and not is_dir:
            return False
        return bool(self.rx.match(path))


def glob_rx(p):
    out, i = [], 0
    while i < len(p):
        c = p[i]
        if p.startswith("**/", i):
            out.append("(?:.*/)?"); i += 3; continue
        if p.startswith("/**", i) and i + 3 == len(p):
            out.append("/.*"); i += 3; continue
        if c == "*":
            if p.startswith("**", i):
                out.append(".*"); i += 2; continue
            out.append("[^/]*")
        elif c == "?":
            out.append("[^/]")
        elif c == "[":
            j = p.find("]", i + 2)
            if j < 0:
                out.append(re.escape(c))
            else:
                body = p[i + 1:j].replace("\\", "\\\\")
                if body.startswith("!"):
                    body = "^" + body[1:]
                out.append("[" + body + "]"); i = j
        elif c == "\\" and i + 1 < len(p):
            i += 1; out.append(re.escape(p[i]))
        else:
            out.append(re.escape(c))
        i += 1
    return "".join(out)


def parse(text):
    rules = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip("\n")
        if not line.strip() or line.startswith("#"):
            continue
        stripped = re.sub(r"(?<!\\)\s+$", "", line)
        rules.append(Rule(stripped, n, raw))
    return rules


def decide(rules, path, is_dir):
    """Return (deciding_rule or None, ignored). Last match wins; excluded parent wins."""
    parts = path.split("/")
    for k in range(1, len(parts)):
        d = "/".join(parts[:k])
        r, ign = last(rules, d, True)
        if ign:
            return r, True, d
    r, ign = last(rules, path, is_dir)
    return r, ign, None


def last(rules, path, is_dir):
    hit = None
    for r in rules:
        if r.match(path, is_dir):
            r.matched += 1
            hit = r
    return hit, bool(hit and not hit.neg)


def list_paths(root):
    tracked = set()
    try:
        out = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, check=True).stdout
        tracked = {x for x in out.decode("utf-8", "replace").split("\0") if x}
    except Exception:
        pass
    paths = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d != ".git"]
        rel = os.path.relpath(dp, root)
        for d in dns:
            paths.append(((d if rel == "." else rel + "/" + d), True))
        for f in fns:
            paths.append(((f if rel == "." else rel + "/" + f), False))
    return paths, tracked


def analyze(root, ignore_file=None):
    f = ignore_file or os.path.join(root, ".gitignore")
    rules = parse(open(f, encoding="utf-8", errors="replace").read())
    paths, tracked = list_paths(root)
    findings = []
    for path, is_dir in paths:
        r, ign, parent = decide(rules, path, is_dir)
        if r is not None:
            r.decided += 1
        if parent is None:
            continue
    # dead negations: negation rules that match a path whose parent is excluded
    for path, is_dir in paths:
        _, ign, parent = decide(rules, path, is_dir)
        if parent:
            for r in rules:
                if r.neg and r.match(path, is_dir):
                    findings.append(dict(kind="dead-negation", severity="high", line=r.no, rule=r.raw.strip(),
                        path=path, detail="cannot re-include %s: parent directory %s/ is excluded" % (path, parent)))
        if not is_dir and ign and path in tracked:
            sev = "high" if SECRET.search(path) else "medium"
            findings.append(dict(kind="tracked-but-ignored", severity=sev, line=None, rule="", path=path,
                detail="tracked by git, so the ignore rule has no effect (run git rm --cached)"))
    seen = set()
    dead = {x["line"] for x in findings if x["kind"] == "dead-negation"}
    for r in rules:
        if r.decided or r.no in dead:
            continue
        kind = "stale" if r.matched == 0 else "overridden"
        detail = ("matches no path in the tree" if kind == "stale"
                  else "matches paths but a later rule or an excluded parent always decides instead")
        key = (kind, r.no)
        if key not in seen:
            seen.add(key)
            findings.append(dict(kind=kind, severity="low", line=r.no, rule=r.raw.strip(), path="", detail=detail))
    dedup, keys = [], set()
    for x in findings:
        k = (x["kind"], x["line"], x["path"])
        if k not in keys:
            keys.add(k); dedup.append(x)
    return dedup


ORDER = {"high": 0, "medium": 1, "low": 2}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="negatrap", description=__doc__)
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--ignore-file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--fail-on", choices=["high", "medium", "low", "never"], default="never")
    a = ap.parse_args(argv)
    fs = sorted(analyze(a.root, a.ignore_file), key=lambda x: (ORDER[x["severity"]], x["line"] or 0, x["path"]))
    if a.format == "json":
        print(json.dumps(fs, indent=2))
    else:
        for x in fs:
            loc = ("line %s " % x["line"]) if x["line"] else ""
            print("[%s] %s: %s%s %s" % (x["severity"], x["kind"], loc, x["rule"] or x["path"], "- " + x["detail"]))
        if not fs:
            print("negatrap: every ignore rule decides something")
    if a.fail_on != "never" and any(ORDER[x["severity"]] <= ORDER[a.fail_on] for x in fs):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
