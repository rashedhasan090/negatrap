# negatrap

Find the .gitignore rules that never do anything.

Most ignore linters check syntax. negatrap evaluates every path in your tree with real gitignore semantics (last match wins, an excluded parent directory can never be re-included) and asks, for each rule, whether it is ever the deciding one.

## What it flags

- **dead-negation** (high): `!build/keep.txt` after `build/`. Git cannot re-include a file whose parent directory is excluded, so the negation silently does nothing.
- **tracked-but-ignored** (high for secret-looking names like .env, *.pem, id_rsa, else medium): the file matches an ignore rule but is already tracked, so the rule gives false comfort.
- **overridden** (low): rule matches paths but a later rule or excluded parent always decides instead.
- **stale** (low): rule matches nothing in the tree.

## Install and run

Pure Python 3 standard library, no dependencies.

```
python3 negatrap.py [repo] [--ignore-file F] [--format text|json] [--fail-on high|medium|low|never]
python3 -m unittest -v
```

## Demo

```
$ printf 'build/\n!build/keep.txt\n*.log\n' > .gitignore
$ python3 negatrap.py .
[high] dead-negation: line 2 !build/keep.txt - cannot re-include build/keep.txt: parent directory build/ is excluded
[low] stale: line 3 *.log - matches no path in the tree
```

Use `--fail-on high` as a CI gate. Limits: only the root .gitignore (or --ignore-file), no global excludes or nested ignore files.

MIT licensed.
