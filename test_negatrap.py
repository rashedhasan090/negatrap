import os, subprocess, tempfile, unittest
import negatrap as n


def mk(tree, ignore, track=()):
    d = tempfile.mkdtemp()
    for p in tree:
        fp = os.path.join(d, p); os.makedirs(os.path.dirname(fp), exist_ok=True); open(fp, "w").write("x")
    open(os.path.join(d, ".gitignore"), "w").write(ignore)
    if track:
        subprocess.run(["git", "init", "-q", d], check=True)
        subprocess.run(["git", "-C", d, "add", "-f", *track], check=True)
    return d


def kinds(fs):
    return {(f["kind"], f["line"] or f["path"]) for f in fs}


class T(unittest.TestCase):
    def test_dead_negation(self):
        d = mk(["build/keep.txt", "a.py"], "build/\n!build/keep.txt\n")
        self.assertIn(("dead-negation", 2), kinds(n.analyze(d)))

    def test_working_negation(self):
        d = mk(["build/keep.txt", "build/x.o"], "build/*\n!build/keep.txt\n")
        self.assertFalse([f for f in n.analyze(d) if f["kind"] == "dead-negation"])

    def test_stale(self):
        d = mk(["a.py"], "*.log\n")
        self.assertIn(("stale", 1), kinds(n.analyze(d)))

    def test_overridden(self):
        d = mk(["a.log"], "*.log\n!a.log\n*.log\n")
        self.assertIn(("overridden", 1), kinds(n.analyze(d)))

    def test_tracked_secret(self):
        d = mk([".env", "a.py"], ".env\n", track=[".env"])
        f = [x for x in n.analyze(d) if x["kind"] == "tracked-but-ignored"]
        self.assertEqual(f[0]["severity"], "high")

    def test_dir_only_and_anchor(self):
        d = mk(["src/out", "out/a"], "/out/\n")
        self.assertEqual(n.analyze(d), [])

    def test_doublestar(self):
        d = mk(["a/b/c/x.tmp"], "**/c/*.tmp\n")
        self.assertEqual(n.analyze(d), [])

    def test_cli_fail_on(self):
        d = mk(["build/k"], "build/\n!build/k\n")
        self.assertEqual(n.main([d, "--fail-on", "high"]), 1)
        self.assertEqual(n.main([d]), 0)


if __name__ == "__main__":
    unittest.main()
