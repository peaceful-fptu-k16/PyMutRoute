# BugsInPy Benchmark Subset (26 Verified Real-World Regressions)

## 1. Source and Pinned Commit
- **Upstream repository:** `https://github.com/soarsmu/BugsInPy.git`
- **Local directory (gitignored):** `third_party/BugsInPy`
- **Pinned commit:** `11c5f1eea954`
- **Scope:** 26 reproducible pure-Python bugs across 6 projects (`PySnooper`, `tqdm`, `youtube-dl`, `thefuck`, `httpie`, `black`).

## 2. Project Breakdown

| Project | Bugs | Python Version | Test Framework | Notes |
|---|---:|---|---|---|
| `tqdm` | 6 | `3.8` (`uv`) | `pytest 5.4.3` | Pure Python; includes multi-file bug `tqdm#2` |
| `youtube-dl` | 6 | `3.11` (`uv`) | `unittest` (stdlib) | Zero runtime deps; monolithic files (`#4`, `#43` support Phase B) |
| `black` | 6 | `3.8` (`uv`) | `unittest` (stdlib) | Includes `black.py` and `blib2to3/pgen2/` |
| `thefuck` | 4 | `3.8` (`uv`) | `pytest 5.4.3` | Requires `setuptools<60` + `pytest-mock` |
| `httpie` | 3 | `3.8` (`uv`) | `pytest 3.2.1` | Includes multi-file bug `httpie#2` |
| `PySnooper` | 1 | `3.8` (`uv`) | `pytest 5.4.3` | Requires `python_toolbox` + `decorator` |
| **Total** | **26** | **3.8 / 3.11** | `pytest` / `unittest` | **26/26 verified: PASS on `fixed`, FAIL on `buggy`** |

## 3. Regression-Testing Protocol
1. Test suites are generated on the **`fixed`** commit covering `changed_files`.
2. Each generated suite is executed on both **`fixed`** and **`buggy`** commits.
3. A bug is counted as detected iff the suite **passes on `fixed`** and **fails on `buggy`**.

## 4. Usage
```bash
# Verify all 26 bugs in selected_bugs.csv
.venv/bin/python experiments/bugs/checkout_and_verify.py --all --json-out /tmp/bip_verify.json

# Checkout a single fixed/buggy pair
.venv/bin/python experiments/bugs/checkout_and_verify.py --bug youtube-dl:4 --checkout-only --workdir /tmp/bip_ytdl_4
```
