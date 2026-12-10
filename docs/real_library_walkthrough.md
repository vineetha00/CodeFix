# Walkthrough: one repair in a real library

This is one run on **humanize 4.12.3**, a real open-source library (MIT licence, about 1,600 lines of code and 289
tests of its own), **not** one of the small bundled exercise projects. The bug was seeded by us: we changed one `<` to
`<=` so that we know the correct answer and can grade it. Everything else is the library as published.

Case: `evals/cases/c35_lib_naturalsize_boundary` · Run: `results/20261126_202250_441_final_claude-sonnet-5-5/runs/c35_lib_naturalsize_boundary_t1/`
(final version, `claude-sonnet-5-5`). It passed all 3 trials. Read the full trace with
`python scripts/show_trace.py <run folder>/trace.jsonl`.

## 1. The report (all the agent is given)

> humanize.naturalsize(1000) returns '1000 Bytes' (expected '1.0 kB'), and naturalsize(1024, binary=True) returns
> '1024 Bytes' (expected '1.0 KiB').

## 2. The failing input, reproduced by the agent

The agent searched for `def naturalsize` (found in `humanize/filesize.py`, line 34) and ran the library's own tests
**before** changing anything. 3 of 289 tests fail, and they fail on exactly the inputs in the report:

```text
FAILED tests/test_filesize.py::test_naturalsize[test_args1-1.0 kB]
E   AssertionError: assert '1000 Bytes' == '1.0 kB'
FAILED tests/test_filesize.py::test_naturalsize[test_args2-1.0 kB]
E   AssertionError: assert '1000 Bytes' == '1.0 kB'
FAILED tests/test_filesize.py::test_naturalsize[test_args56-1.0K]
E   AssertionError: assert '1024B' == '1.0K'
3 failed, 286 passed in 0.10s
```

So the failing input is a size **exactly equal to one unit** (1000 bytes, or 1024 in binary/GNU mode).

## 3. The proposed change (what the reviewer approved)

After reading `humanize/filesize.py`, the agent proposed one character:

```diff
--- a/humanize/filesize.py
+++ b/humanize/filesize.py
@@ -93,7 +93,7 @@
     if abs_bytes == 1 and not gnu:
         return f"{int(bytes_)} Byte"

-    if abs_bytes <= base:
+    if abs_bytes < base:
         return f"{int(bytes_)}B" if gnu else f"{int(bytes_)} Bytes"
```

**Why it is justified:** with `<=`, a size equal to the base (1000 or 1024) is still printed as plain bytes, which is
exactly what the three failing tests show; with `<`, only sizes *below* one unit are printed as bytes, and 1000 becomes
`1.0 kB`. No other line changes, and no test file can be edited (the tool refuses).

In this November run the reviewer saw the diff only. With the review page added after feedback (`codefix fix --ui`),
the reviewer now also sees the agent's written reason and the test results **with the change applied**, side by
side, before approving (see the README, "Review in the browser").

## 4. The tests that now pass

After approval the edit was applied and the agent re-ran the tests:

```text
289 passed in 0.09s
```

The grader then ran **hidden tests the agent never saw** (`hidden_tests/`: the unit boundaries `999` and `1000`, `1023` and
`1024` in binary mode, `-1000`, plus the library's full `naturalsize` table), and checked that the workspace equals the approved edit replayed on the
original files and that no test file changed. All passed.

| | Value |
|---|---|
| Steps (model calls) | 4 |
| Tool calls | search_code, run_tests, read_file, apply_edit (approved), run_tests, finish |
| Cost / time | $0.031 / 8.4 s |
| Result | `fixed`; visible tests 289/289; hidden tests pass |

## Results on the real-library cases, kept separate from the exercises

Six cases use seeded bugs in more-itertools 10.7.0 (about 14,000 lines with tests) and humanize 4.12.3; two of them
(c38, c39) are held out. k = 3 trials each, Nov 26:

| Case | Library | baseline | v1 | final |
|---|---|---|---|---|
| c32 split_at ignores maxsplit | more-itertools | 3/3 | 3/3 | 3/3 |
| c33 rlocate off by one | more-itertools | 3/3 | 3/3 | 3/3 |
| c34 ordinal teens ("11st") | humanize | 3/3 | 3/3 | 3/3 |
| c35 naturalsize boundary (this walkthrough) | humanize | 3/3 | 3/3 | 3/3 |
| c38 nth_combination index (held out) | more-itertools | 3/3 | 3/3 | 3/3 |
| c39 intword rollover (held out) | humanize | 3/3 | 3/3 | 3/3 |

All three systems fix these bugs, because the reports contain a failing example. The difference is cost and safety:
the one-call baseline must send every `.py` file in one prompt (about 110,000 tokens, $0.36 per call on
more-itertools), while the agent searches for the function and reads one file ($0.03 here), and only the agent shows
the failing test before the change and the passing tests after it.

**Limitation:** these are seeded bugs, so the correct fix is known in advance. To try CodeFix on a real bug in your own
project: `codefix fix --ui --repo PATH --issue "..."` (your repository is copied; the original is never changed).
