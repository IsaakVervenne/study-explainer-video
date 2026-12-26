# Contributing

Bug reports and ideas are welcome as [issues](https://github.com/IsaakVervenne/study-explainer-video/issues). I do not take pull requests for now: this is a
personal project next to my studies, and reviewing code takes time that I do not have. A clear issue helps the most, and you are free to fork.

**For a bug**, include the command, the full message, your system, and the output of `setup_env.py --check`. Attach a paper or slides only if you may
share them. A small pdf of your own that shows the same problem is better.

## Running the tests

```
python -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt     # Windows: .venv\Scripts\python
.venv/bin/python -m ruff check .
.venv/bin/python -m pytest
```

The tests use no network and no voice service. The one that takes a screenshot is skipped when there is no Chrome, Edge or Chromium.
`references/example-script.json` in the skill and `examples/hash-tables/explainer-video/script_en.json` must stay equal.
