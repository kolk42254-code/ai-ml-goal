"""Tests for Loop.py. Nothing to install - run:

    python -m unittest test_loop -v

Every function gets a normal case and edge cases (empty input, 0, a negative,
a too-big value, the wrong type), like fix rules 2 and 14 in mistakes.md.
The examples inside Loop.py's docstrings are run too (doctest).
"""
import asyncio
import copy
import dataclasses
import datetime
import doctest
import enum
import io
import json
import math
import os
import pathlib
import pickle
import random
import sys
import tempfile
import threading
import time
import typing
import unittest
import uuid
from collections import OrderedDict, namedtuple
from collections.abc import Mapping
from decimal import Decimal
from fractions import Fraction

import Loop as L

NAN = float("nan")
INF = float("inf")


def load_tests(loader, tests, ignore):
    tests.addTests(doctest.DocTestSuite(L))
    return tests


class Recorder:
    """A fake stream that remembers what was written and whether flush() ran."""

    def __init__(self):
        self.parts = []
        self.flushed = False

    def write(self, text):
        self.parts.append(text)

    def flush(self):
        self.flushed = True

    @property
    def text(self):
        return "".join(self.parts)


# ---------------------------------------------------------------------------
# The 9 bugs found in the original Loop.py
# ---------------------------------------------------------------------------

class TestOriginalBugsFixed(unittest.TestCase):

    def test_map_fast_passes_item_first(self):
        self.assertEqual(L.map_fast([1, 2, 3], pow, 2), [1, 4, 9])

    def test_each_passes_item_first(self):
        seen = []
        L.each([1, 2], lambda x, tag: seen.append((x, tag)), "T")
        self.assertEqual(seen, [(1, "T"), (2, "T")])

    def test_chunks_checks_size_immediately(self):
        with self.assertRaises(ValueError):
            L.chunks([1, 2], 0)             # no loop needed to see the error
        with self.assertRaises(ValueError):
            L.chunks([1, 2], -1)
        with self.assertRaises(TypeError):
            L.chunks([1, 2], 2.0)

    def test_show_refuses_a_single_string_for_lines(self):
        with self.assertRaises(TypeError):
            L.show(lines="abc", stream=io.StringIO())

    def test_show_accepts_none_sep_and_end_like_print(self):
        buf = io.StringIO()
        L.show("a", "b", sep=None, end=None, stream=buf)
        self.assertEqual(buf.getvalue(), "a b\n")

    def test_tout_rejects_nan_inf_and_bad_types(self):
        for bad in (NAN, INF, -1, -0.5):
            with self.assertRaises(ValueError):
                L.tout(bad)
        for bad in ("1", None, True, [1]):
            with self.assertRaises(TypeError):
                L.tout(bad)
        L.tout(0)
        L.tout(Fraction(1, 1000))

    def test_repeat_checks_times(self):
        for bad in (2.0, "3", True, None):
            with self.assertRaises(TypeError):
                L.repeat(bad, print)
        with self.assertRaises(ValueError):
            L.repeat(-1, print)

    def test_loop_while_checks_delay(self):
        for bad in (-1, NAN, INF):
            with self.assertRaises(ValueError):
                L.loop_while(lambda: False, lambda: None, delay=bad)

    def test_star_import_only_gives_public_names(self):
        names = {}
        exec("from Loop import *", names)
        names.pop("__builtins__", None)
        self.assertEqual(set(names), set(L.__all__))
        for leaked in ("sys", "time", "deque", "partial", "islice", "starmap"):
            self.assertNotIn(leaked, names)

    def test_show_does_nothing_when_there_is_no_console(self):
        saved = sys.stdout
        sys.stdout = None
        try:
            L.show("x")             # print() is silent here; show() must not crash
        finally:
            sys.stdout = saved


# ---------------------------------------------------------------------------
# 1. Output, input, timing
# ---------------------------------------------------------------------------

class TestShow(unittest.TestCase):

    def test_values(self):
        buf = io.StringIO()
        L.show("total:", 3, 4.5, None, stream=buf)
        self.assertEqual(buf.getvalue(), "total: 3 4.5 None\n")

    def test_no_values_prints_empty_line(self):
        buf = io.StringIO()
        L.show(stream=buf)
        self.assertEqual(buf.getvalue(), "\n")

    def test_many_lines_in_blocks(self):
        rec = Recorder()
        L.show(lines=range(10_000), stream=rec)
        self.assertEqual(rec.text, "\n".join(map(str, range(10_000))) + "\n")
        self.assertEqual(len(rec.parts), 3)         # 4096 + 4096 + 1808

    def test_lines_from_generator_and_custom_end(self):
        buf = io.StringIO()
        L.show(lines=(x * 2 for x in range(3)), end=";", stream=buf)
        self.assertEqual(buf.getvalue(), "0;2;4;")

    def test_empty_lines_writes_nothing(self):
        buf = io.StringIO()
        L.show(lines=[], stream=buf)
        self.assertEqual(buf.getvalue(), "")

    def test_file_keyword_and_flush(self):
        rec = Recorder()
        L.show("hi", file=rec, flush=True)
        self.assertEqual(rec.text, "hi\n")
        self.assertTrue(rec.flushed)

    def test_errors(self):
        with self.assertRaises(TypeError):
            L.show("x", stream=io.StringIO(), file=io.StringIO())
        with self.assertRaises(ValueError):
            L.show("x", lines=[1], stream=io.StringIO())
        with self.assertRaises(TypeError):
            L.show("x", sep=5, stream=io.StringIO())
        with self.assertRaises(TypeError):
            L.show("x", end=0, stream=io.StringIO())


class TestTiming(unittest.TestCase):

    def test_tcount_is_perf_counter(self):
        self.assertIs(L.tcount, time.perf_counter)
        a = L.tcount()
        self.assertLessEqual(a, L.tcount())

    def test_timer_with_block(self):
        buf = io.StringIO()
        with L.timer("load", stream=buf) as t:
            time.sleep(0.01)
        self.assertGreaterEqual(t.elapsed, 0.009)
        self.assertTrue(buf.getvalue().startswith("[timer] load: "))

    def test_timer_quiet(self):
        buf = io.StringIO()
        with L.timer(quiet=True, stream=buf) as t:
            pass
        self.assertEqual(buf.getvalue(), "")
        self.assertGreaterEqual(t.elapsed, 0)

    def test_timer_reports_and_reraises_errors(self):
        buf = io.StringIO()
        with self.assertRaises(KeyError), L.timer("bad", stream=buf):
            raise KeyError("x")
        self.assertIn("(raised KeyError)", buf.getvalue())

    def test_timer_decorator_forms(self):
        buf = io.StringIO()

        @L.timer
        def plain(x):
            return x + 1

        @L.timer("named", stream=buf)
        def named(x):
            return x * 2

        saved = sys.stdout
        sys.stdout = io.StringIO()
        try:
            self.assertEqual(plain(1), 2)
            printed = sys.stdout.getvalue()
        finally:
            sys.stdout = saved
        self.assertIn("[timer] plain:", printed)     # not "...<locals>.plain"
        self.assertEqual(named(4), 8)
        self.assertIn("[timer] named:", buf.getvalue())
        self.assertEqual(plain.__name__, "plain")

    def test_timer_on_async_function(self):
        buf = io.StringIO()

        @L.timer("job", stream=buf)
        async def job():
            await asyncio.sleep(0.01)
            return 5

        self.assertEqual(asyncio.run(job()), 5)
        self.assertIn("[timer] job:", buf.getvalue())

    def test_bench(self):
        buf = io.StringIO()
        data = list(range(200))
        result = L.bench(("sorted", sorted), ("min", min), args=(data,),
                         number=20, repeat=2, stream=buf)
        self.assertEqual({name for name, _ in result}, {"sorted", "min"})
        self.assertLessEqual(result[0][1], result[1][1])
        self.assertIn("fastest", buf.getvalue())

    def test_bench_errors(self):
        with self.assertRaises(TypeError):
            L.bench()
        with self.assertRaises(TypeError):
            L.bench(sorted, args=[1, 2])        # the classic mistake: not a tuple
        with self.assertRaises(TypeError):
            L.bench(42, stream=io.StringIO())
        with self.assertRaises(ValueError):
            L.bench(sorted, args=([1],), repeat=0)


class TestFastInput(unittest.TestCase):

    def run_with_stdin(self, data, func, use_bytes=True):
        saved = sys.stdin
        if use_bytes:
            sys.stdin = io.TextIOWrapper(io.BytesIO(data.encode()))
        else:
            sys.stdin = io.StringIO(data)       # like IDLE: no .buffer
        try:
            return func()
        finally:
            sys.stdin = saved

    def test_fast_input(self):
        for use_bytes in (True, False):
            lines = self.run_with_stdin(
                "hello\r\nworld\n", lambda: [L.fast_input(), L.fast_input()], use_bytes)
            self.assertEqual(lines, ["hello", "world"])

    def test_input_ints_and_eof(self):
        def read():
            first_line = L.input_ints()
            empty_line = L.input_ints()
            with self.assertRaises(EOFError):
                L.input_ints()
            return first_line, empty_line
        for use_bytes in (True, False):
            self.assertEqual(self.run_with_stdin("3 -4 5\n\n", read, use_bytes), ([3, -4, 5], []))

    def test_fast_input_eof(self):
        with self.assertRaises(EOFError):
            self.run_with_stdin("", L.fast_input)

    def test_input_all_ints(self):
        for use_bytes in (True, False):
            self.assertEqual(self.run_with_stdin("2\n10 20\n30\n", L.input_all_ints, use_bytes),
                             [2, 10, 20, 30])


# ---------------------------------------------------------------------------
# 2. Loops
# ---------------------------------------------------------------------------

class TestLoops(unittest.TestCase):

    def test_each(self):
        seen = []
        L.each([1, 2, 3], seen.append)
        L.each([], seen.append)
        L.each((x for x in "ab"), seen.append)
        self.assertEqual(seen, [1, 2, 3, "a", "b"])

    def test_each_kwargs(self):
        buf = io.StringIO()
        L.each(["a", "b"], print, "!", sep="-", file=buf)
        self.assertEqual(buf.getvalue(), "a-!\nb-!\n")

    def test_each_star(self):
        seen = []
        L.each_star([(1, 2), (3, 4)], lambda a, b: seen.append(a + b))
        self.assertEqual(seen, [3, 7])

    def test_map_fast(self):
        self.assertEqual(L.map_fast([], str), [])
        self.assertEqual(L.map_fast([3, 4], divmod, 2), [(1, 1), (2, 0)])
        self.assertEqual(L.map_fast(["5", "ff"], int, base=16), [5, 255])

    def test_where(self):
        self.assertEqual(list(L.where([0, 1, "", "a", None])), [1, "a"])
        self.assertEqual(list(L.where(range(5), lambda n: n > 2)), [3, 4])

    def test_repeat(self):
        seen = []
        L.repeat(3, seen.append, "x")
        L.repeat(0, seen.append, "never")
        self.assertEqual(seen, ["x", "x", "x"])

    def test_loop_while_counts_and_limits(self):
        todo = [1, 2, 3]
        self.assertEqual(L.loop_while(lambda: todo, todo.pop), 3)
        self.assertEqual(L.loop_while(lambda: False, lambda: None), 0)
        self.assertEqual(L.loop_while(lambda: True, lambda: None, max_iter=0), 0)
        self.assertEqual(L.loop_while(lambda: True, lambda: None, max_iter=7), 7)

    def test_loop_while_timeout_and_delay(self):
        start = time.monotonic()
        runs = L.loop_while(lambda: True, lambda: None, delay=0.01, timeout=0.1)
        took = time.monotonic() - start
        self.assertGreater(runs, 0)
        self.assertLess(took, 1.0)
        with self.assertRaises(ValueError):
            L.loop_while(lambda: True, lambda: None, max_iter=-1)

    def test_chunks(self):
        self.assertEqual(list(L.chunks([1, 2, 3, 4], 2)), [[1, 2], [3, 4]])
        self.assertEqual(list(L.chunks(range(5), 2)), [[0, 1], [2, 3], [4]])
        self.assertEqual(list(L.chunks([], 3)), [])
        self.assertEqual(list(L.chunks("abc", 10)), [["a", "b", "c"]])
        self.assertEqual(list(L.chunks((x for x in range(3)), 1)), [[0], [1], [2]])
        with self.assertRaises(TypeError):
            L.chunks(5, 2)                      # not iterable: fails right away
        with self.assertRaises(TypeError):
            L.chunks([1], True)

    def test_window(self):
        self.assertEqual(list(L.window(range(4), 2)), [(0, 1), (1, 2), (2, 3)])
        self.assertEqual(list(L.window(range(3), 1)), [(0,), (1,), (2,)])
        self.assertEqual(list(L.window(range(3), 4)), [])
        self.assertEqual(list(L.window([], 2)), [])
        self.assertEqual(list(L.window(range(10), 2, step=4)), [(0, 1), (4, 5), (8, 9)])
        self.assertEqual(list(L.window(range(7), 3, step=2)), [(0, 1, 2), (2, 3, 4), (4, 5, 6)])
        for bad in (0, -1):
            with self.assertRaises(ValueError):
                L.window([1], bad)
            with self.assertRaises(ValueError):
                L.window([1], 1, step=bad)

    def test_progress_known_total(self):
        rec = Recorder()
        rec.encoding = "cp1252"
        out = list(L.progress([1, 2, 3], label="work", stream=rec, every=0))
        self.assertEqual(out, [1, 2, 3])
        self.assertTrue(rec.text.endswith("\n"))
        last_line = rec.text.rstrip("\n").split("\r")[-1]
        self.assertIn("work 100%", last_line)
        self.assertIn("3/3", last_line)
        self.assertIn("#" * 25, last_line)      # ASCII bar on a non-UTF-8 console

    def test_progress_unknown_total_and_early_break(self):
        rec = Recorder()
        rec.encoding = "utf-8"
        gen = L.progress((x for x in range(100)), stream=rec, every=0)
        for x in gen:
            if x == 4:
                break
        gen.close()                             # what the for loop's cleanup does
        last_line = rec.text.rstrip("\n").split("\r")[-1]
        self.assertTrue(rec.text.endswith("\n"))
        self.assertTrue(last_line.startswith("4 ["))

    def test_progress_errors(self):
        with self.assertRaises(ValueError):
            L.progress([1], width=0)
        with self.assertRaises(ValueError):
            L.progress([1], total=-1)
        with self.assertRaises(ValueError):
            L.progress([1], every=-1)

    def test_first_and_last(self):
        self.assertEqual(L.first([4, 5]), 4)
        self.assertEqual(L.first(x for x in [1, 3, 4] if x > 1), 3)
        self.assertEqual(L.first([1, 3], pred=lambda n: n > 5, default="none"), "none")
        self.assertEqual(L.last("abc"), "c")
        self.assertEqual(L.last({"a": 1, "b": 2}), "b")
        self.assertEqual(L.last(iter([1, 2, 3])), 3)
        for func in (L.first, L.last):
            with self.assertRaises(ValueError):
                func([])
            self.assertIsNone(func([], default=None))

    def test_ilen(self):
        self.assertEqual(L.ilen([1, 2]), 2)
        self.assertEqual(L.ilen(x for x in range(10_001)), 10_001)
        self.assertEqual(L.ilen(iter([])), 0)
        self.assertEqual(L.ilen({"a": 1}), 1)


# ---------------------------------------------------------------------------
# 3. Lists, tuples, dicts
# ---------------------------------------------------------------------------

class TestFlatten(unittest.TestCase):

    def test_nesting_and_depth(self):
        data = [1, [2, [3, [4]]], (5,), [[[]]]]
        self.assertEqual(L.flatten(data), [1, 2, 3, 4, 5])
        self.assertEqual(L.flatten(data, depth=0), data)
        self.assertEqual(L.flatten(data, depth=2), [1, 2, 3, [4], 5, []])

    def test_things_kept_whole(self):
        data = ["ab", b"cd", bytearray(b"e"), {"k": [1]}, 7.5, None, True]
        self.assertEqual(L.flatten(data), data)
        self.assertEqual(L.flatten("abc"), ["abc"])
        self.assertEqual(L.flatten({"a": 1}), [{"a": 1}])

    def test_other_iterables(self):
        self.assertEqual(L.flatten([{1}, range(2), (x for x in [3, 4])]), [1, 0, 1, 3, 4])
        self.assertEqual(L.flatten([]), [])

    def test_very_deep_nesting_no_recursion_error(self):
        data = [0]
        for i in range(1, 10_000):
            data = [data, i]
        self.assertEqual(L.flatten(data), list(range(10_000)))

    def test_cycle(self):
        data = [1, 2]
        data.append(data)
        with self.assertRaises(ValueError):
            L.flatten(data)

    def test_cycle_that_starts_deep_down(self):
        top = [1]
        inner = top
        for _ in range(80):                 # deeper than the 50-level fast path
            inner = [inner]
        top.append(inner)                   # top -> 80 levels -> top again
        with self.assertRaises(ValueError):
            L.flatten(top)

    def test_depth_limit_deeper_than_the_fast_path(self):
        def reference(items, depth, level=0):
            out = []
            for x in items:
                if type(x) is list and level < depth:
                    out.extend(reference(x, depth, level + 1))
                else:
                    out.append(x)
            return out

        data = [0]
        for i in range(1, 300):
            data = [data, i]
        for depth in (0, 1, 49, 50, 51, 120, 298, 299, 300, None):
            want = reference(data, 10**9 if depth is None else depth)
            self.assertEqual(L.flatten(data, depth), want, depth)

    def test_same_list_twice_is_not_a_cycle(self):
        inner = [1, 2]
        self.assertEqual(L.flatten([inner, inner]), [1, 2, 1, 2])

    def test_bad_depth(self):
        with self.assertRaises(ValueError):
            L.flatten([1], depth=-1)
        with self.assertRaises(TypeError):
            L.flatten([1], depth=1.5)


class TestListHelpers(unittest.TestCase):

    def test_unique(self):
        self.assertEqual(L.unique([]), [])
        self.assertEqual(L.unique(x % 3 for x in range(10)), [0, 1, 2])
        self.assertEqual(L.unique([1, 1.0, True]), [1])           # all equal, first kept
        self.assertEqual(L.unique([[1], (1,), [1]]), [[1], (1,)])  # list != tuple
        self.assertEqual(L.unique([{"a": 1}, {"a": 1}, {"a": 2}]), [{"a": 1}, {"a": 2}])
        self.assertEqual(L.unique([[1], 2, [1], 2]), [[1], 2])
        self.assertEqual(L.unique([3, 4, 5, 6], key=lambda n: [n % 2]), [3, 4])
        # equal values of different kinds are duplicates, exactly as with ==
        self.assertEqual(L.unique([{1}, frozenset({1}), b"a", bytearray(b"a")]), [{1}, b"a"])
        self.assertEqual(L.unique([{"a": 1}, L.frozendict(a=1)]), [{"a": 1}])
        self.assertEqual(L.unique([[1], {1}, {1}]), [[1], {1}])     # this crashed before

    def test_group_by(self):
        groups = L.group_by(range(6), key=lambda n: n % 3)
        self.assertEqual(groups, {0: [0, 3], 1: [1, 4], 2: [2, 5]})
        self.assertIs(type(groups), dict)
        self.assertEqual(L.group_by([], key=len), {})

    def test_partition(self):
        self.assertEqual(L.partition([], bool), ([], []))
        self.assertEqual(L.partition([0, 1, "", "a"], bool), ([1, "a"], [0, ""]))

    def test_compact(self):
        self.assertEqual(L.compact([None, 0, False, "", [], None]), [0, False, "", []])
        self.assertEqual(L.compact([None, 0, False, "", [], 1], falsy=True), [1])
        self.assertEqual(L.compact([]), [])

    def test_find(self):
        self.assertEqual(L.find([5, 6, 5], 5, start=1), 2)
        self.assertEqual(L.find((1, 2), 3, default=None), None)
        self.assertEqual(L.find("hello", "l"), 2)
        self.assertEqual(L.find((x for x in "abc"), "c"), 2)    # no .index(): still works
        self.assertEqual(L.find(iter([]), 1), -1)

    def test_find_if(self):
        self.assertEqual(L.find_if([], bool), -1)
        self.assertEqual(L.find_if([1, 3], lambda n: n > 5, default=None), None)
        self.assertEqual(L.find_if((x for x in [0, 0, 7]), bool), 2)

    def test_at(self):
        self.assertEqual(L.at([1, 2], 1), 2)
        self.assertIsNone(L.at([], 0))
        self.assertEqual(L.at([1, 2], -5, default="no"), "no")
        self.assertEqual(L.at({"a": 1}, "a"), 1)
        self.assertEqual(L.at({"a": 1}, "b", default=0), 0)

    def test_grid(self):
        g = L.grid(3, 2, fill=".")
        g[1][1] = "#"
        self.assertEqual(g, [[".", "."], [".", "#"], [".", "."]])
        cells = L.grid(2, 2, fill=list)
        cells[0][0].append(1)
        self.assertEqual(cells, [[[1], []], [[], []]])
        self.assertEqual(L.grid(0, 5), [])
        self.assertEqual(L.grid(2, 0), [[], []])
        with self.assertRaises(ValueError):
            L.grid(-1, 2)
        with self.assertRaises(TypeError):
            L.grid(2.0, 2)

    def test_as_list(self):
        mine = [1]
        self.assertIs(L.as_list(mine), mine)
        self.assertEqual(L.as_list(b"ab"), [b"ab"])
        self.assertEqual(L.as_list({"a": 1}), [{"a": 1}])
        self.assertEqual(L.as_list(x for x in range(2)), [0, 1])
        self.assertEqual(sorted(L.as_list({3, 1})), [1, 3])
        self.assertEqual(L.as_list(0), [0])

    def test_freeze(self):
        Point = namedtuple("Point", "x y")
        frozen = L.freeze({"a": [1, {"b": {2}}], "p": Point([1], 2), "raw": bytearray(b"x")})
        hash(frozen)
        self.assertEqual(frozen["a"], (1, L.frozendict(b=frozenset({2}))))
        self.assertIsInstance(frozen["p"], Point)
        self.assertEqual(frozen["p"], Point((1,), 2))
        self.assertEqual(frozen["raw"], b"x")
        self.assertEqual(L.freeze(5), 5)
        with self.assertRaises(TypeError):
            frozen["a"] = 1

    def test_natural_sorting(self):
        names = ["img12.png", "img10.png", "IMG2.png", "img1.png"]
        self.assertEqual(L.natsorted(names), ["img1.png", "IMG2.png", "img10.png", "img12.png"])
        self.assertEqual(L.natsorted(names, reverse=True)[0], "img12.png")
        self.assertEqual(L.natsorted(["a01", "a1", "a001"]), ["a001", "a01", "a1"])  # stable ties
        self.assertEqual(L.natsorted([{"n": "v10"}, {"n": "v9"}], key=lambda d: d["n"]),
                         [{"n": "v9"}, {"n": "v10"}])
        self.assertEqual(L.natsorted([10, 9, 100]), [9, 10, 100])
        self.assertEqual(L.natsorted(["file10", "file२"]), ["file२", "file10"])  # Devanagari 2
        huge = "x" + "9" * 5000             # longer than int()'s 4300-digit limit
        self.assertEqual(L.natsorted([huge, "x1"]), ["x1", huge])
        huge_hindi = "x" + "\u0969" * 5000  # same, in Devanagari digits
        self.assertEqual(L.natsorted([huge_hindi, "x2"]), ["x2", huge_hindi])

    def test_zip_strict(self):
        self.assertEqual(list(L.zip_strict()), [])
        self.assertEqual(list(L.zip_strict([1], [2], [3])), [(1, 2, 3)])
        cases = [
            (([1], [1, 2]), "zip() argument 2 is longer than argument 1"),
            (([1, 2], [1], [1]), "zip() argument 2 is shorter than argument 1"),
            (([1, 2], [1, 2], [1]), "zip() argument 3 is shorter than arguments 1-2"),
            (([1], [1], [1, 2]), "zip() argument 3 is longer than arguments 1-2"),
        ]
        for args, message in cases:
            with self.assertRaises(ValueError) as caught:
                list(L.zip_strict(*args))
            self.assertEqual(str(caught.exception), message)

    def test_frange(self):
        self.assertEqual(len(L.frange(0, 1, 0.1)), 10)
        self.assertEqual(L.frange(0, 0.3, 0.1), [0.0, 0.1, 0.2])
        self.assertEqual(L.frange(2, 2), [])
        self.assertEqual(L.frange(0, 5, -1), [])
        self.assertEqual(L.frange(-1, 1, 0.5), [-1.0, -0.5, 0.0, 0.5])
        rnd = random.Random(7)
        for _ in range(2000):
            start = rnd.uniform(-10, 10)
            stop = rnd.uniform(-10, 10)
            step = rnd.choice([0.1, 0.25, 0.3, 0.7, 1.1]) * (1 if stop >= start else -1)
            values = L.frange(start, stop, step)
            if step > 0:
                self.assertTrue(all(v < stop for v in values))
                self.assertGreaterEqual(start + len(values) * step, stop)
            else:
                self.assertTrue(all(v > stop for v in values))
                self.assertLessEqual(start + len(values) * step, stop)
        for bad in ((0, 1, 0), (0, NAN), (INF,), (0, 1, NAN)):
            with self.assertRaises(ValueError):
                L.frange(*bad)
        with self.assertRaises(ValueError):
            L.frange(0, 1, 1e-12)               # far too many values for a list
        # stop - start overflows / the division underflows: still the right answer
        self.assertEqual(L.frange(1e308, -1e308, 1e300), [])
        self.assertEqual(L.frange(0, 1e-300, 1e300), [0.0])
        self.assertEqual(len(L.frange(-1.7e308, 1.7e308, 1e308)), 2)     # 2 * 1e308 is inf
        self.assertEqual(L.frange(-1.5e308, 1.5e308, 1e308), [-1.5e308, -0.5e308])
        with self.assertRaises(ValueError):
            L.frange(-1e308, 1e308, 1e300)

    def test_deep_get(self):
        data = {"a": {"b": [10, {"c": "deep"}]}, 3: "int key", "s": "text"}

        class Obj:
            inner = {"x": 1}

        self.assertEqual(L.deep_get(data, "a.b.1.c"), "deep")
        self.assertEqual(L.deep_get(data, "a.b.-1.c"), "deep")
        self.assertEqual(L.deep_get(data, ["a", "b", 0]), 10)
        self.assertEqual(L.deep_get(data, "3"), "int key")
        self.assertIs(L.deep_get(data, ""), data)
        self.assertEqual(L.deep_get({"o": Obj()}, "o.inner.x"), 1)
        self.assertIsNone(L.deep_get(data, "a.b.9"))
        self.assertIsNone(L.deep_get(data, "a.b.x"))
        self.assertIsNone(L.deep_get(data, "s.0"))          # do not index into text
        self.assertEqual(L.deep_get(data, "a/b/0", sep="/"), 10)
        self.assertEqual(L.deep_get(None, "a", default="d"), "d")

    def test_deep_merge(self):
        base = {"a": {"x": 1, "y": [1]}, "b": 1}
        over = {"a": {"y": [2], "z": 3}, "c": 4}
        merged = L.deep_merge(base, over, {"b": {"new": True}})
        self.assertEqual(merged, {"a": {"x": 1, "y": [2], "z": 3}, "b": {"new": True}, "c": 4})
        self.assertEqual(base, {"a": {"x": 1, "y": [1]}, "b": 1})      # unchanged
        self.assertEqual(L.deep_merge({}), {})

    def test_deep_merge_result_shares_no_dicts_with_inputs(self):
        defaults = {"db": {"host": "x", "opts": {"ssl": True}}}
        user = {"cache": {"size": 1}}
        cfg = L.deep_merge(defaults, user)
        cfg["db"]["host"] = "changed"
        cfg["db"]["opts"]["ssl"] = False
        cfg["cache"]["size"] = 99
        self.assertEqual(defaults, {"db": {"host": "x", "opts": {"ssl": True}}})
        self.assertEqual(user, {"cache": {"size": 1}})


# ---------------------------------------------------------------------------
# 4. Better max / min / round, safe conversion
# ---------------------------------------------------------------------------

class TestMaxMin(unittest.TestCase):

    def test_argmax_argmin(self):
        self.assertEqual(L.argmax([7]), 0)
        self.assertEqual(L.argmax((1, 5, 5)), 1)
        self.assertEqual(L.argmin(x for x in [4, 2, 2]), 1)
        self.assertEqual(L.argmax(["b", "c", "a"]), 1)
        self.assertEqual(L.argmin([3, -1, 2], key=abs), 1)
        self.assertEqual(L.argmax([0, 1, True]), 1)          # True == 1 comes later
        for func in (L.argmax, L.argmin):
            with self.assertRaises(ValueError):
                func([])
            self.assertIsNone(func(iter([]), default=None))

    def test_argmax_matches_a_simple_loop(self):
        rnd = random.Random(1)
        for _ in range(300):
            data = [rnd.randint(-5, 5) for _ in range(rnd.randint(1, 30))]
            self.assertEqual(L.argmax(data), max(range(len(data)), key=lambda i: (data[i], -i)))
            self.assertEqual(L.argmin(data), min(range(len(data)), key=lambda i: (data[i], i)))

    def test_minmax(self):
        self.assertEqual(L.minmax([5]), (5, 5))
        self.assertEqual(L.minmax(["pear", "fig", "banana"], key=len), ("fig", "banana"))
        self.assertEqual(L.minmax(iter([]), default=0), (0, 0))
        with self.assertRaises(ValueError):
            L.minmax([])

    def test_nanmax_nanmin(self):
        for data in ([NAN, 1, 3], [1, NAN, 3], [1, 3, NAN]):
            self.assertEqual(L.nanmax(data), 3)
            self.assertEqual(L.nanmin(data), 1)
        self.assertEqual(L.nanmax([10**400, 1]), 10**400)        # too big for math.isnan
        self.assertEqual(L.nanmax([Decimal("NaN"), Decimal("2")]), Decimal("2"))
        rows = [{"v": NAN}, {"v": 2.0}, {"v": 1.0}]
        self.assertEqual(L.nanmax(rows, key=lambda r: r["v"]), {"v": 2.0})
        with self.assertRaises(ValueError):
            L.nanmax([NAN, NAN])
        self.assertEqual(L.nanmin([], default="empty"), "empty")

    def test_top_k(self):
        scores = [0.2, 0.9, 0.9, 0.1]
        self.assertEqual(L.top_k(scores, 2), [(1, 0.9), (2, 0.9)])
        self.assertEqual(L.top_k(scores, 1, smallest=True), [(3, 0.1)])
        self.assertEqual(L.top_k(scores, 0), [])
        self.assertEqual(len(L.top_k(scores, 99)), 4)
        self.assertEqual(L.top_k(["aa", "b", "ccc"], 1, key=len), [(2, "ccc")])
        with self.assertRaises(ValueError):
            L.top_k(scores, -1)

    def test_clamp(self):
        self.assertEqual(L.clamp(0.5, 0.0, 1.0), 0.5)
        self.assertEqual(L.clamp(5, 5, 5), 5)
        with self.assertRaises(ValueError):
            L.clamp(1, 10, 0)


class TestRounding(unittest.TestCase):

    def test_halves(self):
        cases = {0.5: 1, 1.5: 2, 2.5: 3, -0.5: -1, -1.5: -2, 0.49999999999999994: 0,
                 0.4: 0, -0.4: 0, 1e20: 10**20, 7: 7, True: 1}
        for x, expected in cases.items():
            self.assertEqual(L.round_half_up(x), expected, x)
            self.assertIs(type(L.round_half_up(x)), int)

    def test_digits(self):
        self.assertEqual(L.round_half_up(2.675, 2), 2.68)
        self.assertEqual(L.round_half_up(1.005, 2), 1.01)
        self.assertEqual(L.round_half_up(-1.005, 2), -1.01)
        self.assertEqual(L.round_half_up(0.125, 2), 0.13)
        self.assertEqual(L.round_half_up(15, -1), 20)
        self.assertEqual(L.round_half_up(-15, -1), -20)
        self.assertEqual(L.round_half_up(1234.5, -2), 1200.0)
        self.assertEqual(L.round_half_up(1e30, 2), 1e30)        # no precision error
        self.assertEqual(L.round_half_up(Decimal("2.345"), 2), Decimal("2.35"))
        self.assertEqual(L.round_half_up(Fraction(5, 2)), 3)

    def test_matches_decimal_reference(self):
        from decimal import ROUND_HALF_UP
        rnd = random.Random(3)
        for _ in range(2000):
            x = round(rnd.uniform(-1000, 1000), rnd.randint(0, 4))
            digits = rnd.randint(0, 3)
            expected = float(Decimal(repr(x)).quantize(Decimal(1).scaleb(-digits),
                                                       rounding=ROUND_HALF_UP))
            self.assertEqual(L.round_half_up(x, digits), expected, (x, digits))

    def test_special_values(self):
        self.assertTrue(math.isnan(L.round_half_up(NAN, 2)))
        self.assertEqual(L.round_half_up(INF, 1), INF)
        with self.assertRaises(ValueError):
            L.round_half_up(NAN)            # same as round(nan)
        with self.assertRaises(OverflowError):
            L.round_half_up(INF)            # same as round(inf)
        with self.assertRaises(TypeError):
            L.round_half_up(1.5, 1.0)


class TestConversion(unittest.TestCase):

    def test_to_bool(self):
        for word in ("1", "true", "TRUE", " yes ", "y", "on", "t", b"yes"):
            self.assertIs(L.to_bool(word), True, word)
        for word in ("0", "false", "No", "off", "", " ", "none", "null", "f", "n"):
            self.assertIs(L.to_bool(word), False, word)
        self.assertIs(L.to_bool(None), False)
        self.assertIs(L.to_bool(2), True)
        self.assertIs(L.to_bool(0.0), False)
        self.assertIs(L.to_bool([]), False)
        with self.assertRaises(ValueError):
            L.to_bool("maybe")
        self.assertEqual(L.to_bool("maybe", default="?"), "?")

    def test_to_int(self):
        good = {"42": 42, " 42 ": 42, "1,000": 1000, "1_000": 1000, "3.0": 3, "1e3": 1000,
                "-0.0": 0, "+5": 5, b"7": 7, 7.0: 7, True: 1, Decimal("4.0"): 4,
                Fraction(4, 2): 2, "٤٢": 42, 10**30: 10**30}
        for value, expected in good.items():
            self.assertEqual(L.to_int(value), expected, value)
        for bad in ("3.5", 3.5, "nan", "inf", NAN, INF, "", "abc", None, [1], "1e999999",
                    Decimal("2.5"), 1 + 2j):
            with self.assertRaises(ValueError):
                L.to_int(bad)
        self.assertEqual(L.to_int("x", default=0), 0)

    def test_to_float(self):
        self.assertEqual(L.to_float(b" 2.5 "), 2.5)
        self.assertEqual(L.to_float(3), 3.0)
        self.assertEqual(L.to_float("1_000.5"), 1000.5)
        for bad in ("", "abc", None, [1]):
            with self.assertRaises(ValueError):
                L.to_float(bad)
        self.assertIsNone(L.to_float(None, default=None))


# ---------------------------------------------------------------------------
# 5. Data types
# ---------------------------------------------------------------------------

class TestFrozendict(unittest.TestCase):
    """The same checks run against the built-in frozendict on Python 3.15+ and
    against this file's version on 3.8-3.14, so both behave the same."""

    def test_basics(self):
        fd = L.frozendict({"a": 1}, b=2)
        self.assertEqual(fd["a"], 1)
        self.assertEqual(len(fd), 2)
        self.assertEqual(list(fd), ["a", "b"])
        self.assertEqual(list(reversed(fd)), ["b", "a"])
        self.assertIn("a", fd)
        self.assertEqual(fd.get("z", 0), 0)
        self.assertEqual(list(fd.items()), [("a", 1), ("b", 2)])
        self.assertEqual(list(fd.keys()), ["a", "b"])
        self.assertEqual(list(fd.values()), [1, 2])
        self.assertIsInstance(fd, Mapping)
        self.assertNotIsInstance(fd, dict)
        self.assertEqual(repr(fd), "frozendict({'a': 1, 'b': 2})")
        self.assertEqual(repr(L.frozendict()), "frozendict()")
        with self.assertRaises(KeyError):
            fd["missing"]

    def test_equality_and_hash(self):
        a = L.frozendict(a=1, b=2)
        b = L.frozendict(b=2, a=1)
        self.assertEqual(a, b)
        self.assertEqual(hash(a), hash(b))
        self.assertEqual(a, {"a": 1, "b": 2})
        self.assertEqual(a, OrderedDict(b=2, a=1))
        self.assertNotEqual(a, L.frozendict(a=1))
        self.assertEqual(len({a, b}), 1)
        with self.assertRaises(TypeError):
            hash(L.frozendict(a=[1]))           # a list inside cannot be hashed

    def test_cannot_change(self):
        fd = L.frozendict(a=1)
        with self.assertRaises(TypeError):
            fd["a"] = 2
        with self.assertRaises(TypeError):
            del fd["a"]
        with self.assertRaises(AttributeError):
            fd.x = 1
        self.assertFalse(hasattr(fd, "update"))
        self.assertFalse(hasattr(fd, "pop"))

    def test_merge_operator(self):
        fd = L.frozendict(a=1)
        merged = fd | {"b": 2}
        self.assertIs(type(merged), L.frozendict)
        self.assertEqual(merged, {"a": 1, "b": 2})
        self.assertEqual(fd, {"a": 1})
        other = {"b": 2} | fd if sys.version_info >= (3, 9) else fd.__ror__({"b": 2})
        self.assertIs(type(other), dict)
        self.assertEqual(other, {"b": 2, "a": 1})
        with self.assertRaises(TypeError):
            fd | [("c", 3)]
        fd |= {"c": 3}                          # makes a new frozendict
        self.assertEqual(fd, {"a": 1, "c": 3})

    def test_copy_pickle_fromkeys(self):
        fd = L.frozendict(a=1, b=[2])
        self.assertIs(copy.copy(fd), fd)
        self.assertIs(fd.copy(), fd)
        self.assertIs(L.frozendict(fd), fd)
        deep = copy.deepcopy(fd)
        self.assertEqual(deep, fd)
        self.assertIsNot(deep["b"], fd["b"])
        self.assertEqual(pickle.loads(pickle.dumps(fd)), fd)
        self.assertEqual(L.frozendict.fromkeys("ab", 0), {"a": 0, "b": 0})
        self.assertEqual(json.loads(L.to_json(fd)), {"a": 1, "b": [2]})


class TestSortedList(unittest.TestCase):

    def test_basics(self):
        s = L.SortedList([3, 1, 2, 3])
        self.assertEqual(s, [1, 2, 3, 3])
        self.assertEqual(s, L.SortedList([3, 3, 2, 1]))
        self.assertEqual(len(s), 4)
        self.assertEqual(list(reversed(s)), [3, 3, 2, 1])
        self.assertEqual(s[1:3], [2, 3])
        self.assertEqual(s.count(3), 2)
        self.assertEqual(s.index(3), 2)
        self.assertEqual((s.bisect_left(3), s.bisect_right(3)), (2, 4))
        self.assertEqual(s.between(2, 10), [2, 3, 3])
        self.assertEqual(s.between(5, 9), [])
        self.assertEqual(repr(s), "SortedList([1, 2, 3, 3])")
        with self.assertRaises(TypeError):
            hash(s)

    def test_changes(self):
        s = L.SortedList()
        s.add(5)
        s.update([9, 1])
        s.add(4)
        self.assertEqual(s, [1, 4, 5, 9])
        s.remove(4)
        s.discard(100)
        s.discard("text")                   # cannot be compared: just not there
        self.assertNotIn("text", s)
        self.assertEqual(s.pop(), 9)
        self.assertEqual(s.pop(0), 1)
        del s[0]
        self.assertEqual(s, [])
        with self.assertRaises(ValueError):
            s.remove(1)
        with self.assertRaises(ValueError):
            s.index(1)
        with self.assertRaises(IndexError):
            s.pop()
        twin = L.SortedList([1])
        copied = twin.copy()
        copied.add(0)
        self.assertEqual(twin, [1])
        twin.clear()
        self.assertEqual(len(twin), 0)
        self.assertFalse(hasattr(s, "append"))      # would break the order

    def test_against_a_plain_sorted_list(self):
        rnd = random.Random(5)
        s, model = L.SortedList(), []
        for _ in range(3000):
            value = rnd.randint(0, 50)
            action = rnd.random()
            if action < 0.5:
                s.add(value)
                model.append(value)
                model.sort()
            elif action < 0.8:
                s.discard(value)
                if value in model:
                    model.remove(value)
            else:
                self.assertEqual(value in s, value in model)
                self.assertEqual(s.count(value), model.count(value))
            self.assertEqual(list(s), model)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class TestTTLCache(unittest.TestCase):

    def test_size_limit_drops_least_recently_used(self):
        c = L.TTLCache(maxsize=2)
        c["a"] = 1
        c["b"] = 2
        self.assertEqual(c["a"], 1)         # "a" is now the most recently used
        c["c"] = 3                          # so "b" is dropped
        self.assertEqual(list(c), ["a", "c"])
        self.assertNotIn("b", c)

    def test_expiry(self):
        clock = FakeClock()
        c = L.TTLCache(maxsize=None, ttl=10, timer=clock)
        c["k"] = "v"
        clock.now = 9.9
        self.assertEqual(c.get("k"), "v")
        self.assertIn("k", c)
        clock.now = 10.0
        self.assertNotIn("k", c)
        self.assertIsNone(c.get("k"))
        with self.assertRaises(KeyError):
            c["k"]
        c["a"] = 1
        c["b"] = 2
        clock.now = 25
        c["c"] = 3
        self.assertEqual(len(c), 1)
        self.assertEqual(c.items(), [("c", 3)])

    def test_expired_items_do_not_push_out_fresh_ones(self):
        clock = FakeClock()
        c = L.TTLCache(maxsize=2, ttl=10, timer=clock)
        c["a"] = 1
        clock.now = 5
        c["b"] = 2
        clock.now = 6
        c.get("a")                          # "a" is now the most recently used
        clock.now = 10.5                    # "a" has expired, "b" lives until 15
        c["c"] = 3
        self.assertEqual(c.get("b"), 2)     # before the fix "b" was pushed out
        self.assertEqual(len(c), 2)

    def test_pop_delete_clear_purge(self):
        clock = FakeClock()
        c = L.TTLCache(ttl=1, timer=clock)
        c["x"] = 1
        self.assertEqual(c.pop("x"), 1)
        self.assertEqual(c.pop("x", "gone"), "gone")
        with self.assertRaises(KeyError):
            c.pop("x")
        c["y"] = 2
        del c["y"]
        with self.assertRaises(KeyError):
            del c["y"]
        c["z"] = 3
        clock.now = 5
        self.assertEqual(c.purge(), 1)
        c["w"] = 4
        c.clear()
        self.assertEqual(len(c), 0)
        self.assertIn("TTLCache(maxsize=128", repr(c))

    def test_zero_size_and_bad_arguments(self):
        c = L.TTLCache(maxsize=0)
        c["a"] = 1
        self.assertEqual(len(c), 0)
        with self.assertRaises(ValueError):
            L.TTLCache(maxsize=-1)
        with self.assertRaises(ValueError):
            L.TTLCache(ttl=0)
        with self.assertRaises(TypeError):
            L.TTLCache(ttl="5")

    def test_threads(self):
        c = L.TTLCache(maxsize=100)

        def worker(n):
            for i in range(2000):
                c[(n, i % 150)] = i
                c.get((n, i % 70))

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(c), 100)


# ---------------------------------------------------------------------------
# 6. Function helpers
# ---------------------------------------------------------------------------

class TestMemoize(unittest.TestCase):

    def test_caches_list_and_dict_arguments(self):
        calls = []

        @L.memoize
        def f(items, options=None):
            calls.append(1)
            return len(items)

        self.assertEqual(f([1, 2]), 2)
        self.assertEqual(f([1, 2]), 2)
        self.assertEqual(f([1, 2], options={"a": [1]}), 2)
        self.assertEqual(f([1, 2], options={"a": [1]}), 2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(f((1, 2)), 2)              # a tuple is not the same as a list
        self.assertEqual(len(calls), 3)

    def test_equal_values_share_a_cache_entry(self):
        calls = []

        @L.memoize
        def size(x):
            calls.append(x)
            return len(x)

        size({1, 2})
        size(frozenset({1, 2}))             # equal to {1, 2}, like lru_cache(typed=False)
        size([1, 2])
        size((1, 2))                        # a list never equals a tuple: new call
        self.assertEqual(len(calls), 3)

    def test_keyword_order_does_not_matter(self):
        calls = []

        @L.memoize()
        def f(a=0, b=0):
            calls.append(1)
            return a + b

        self.assertEqual(f(a=1, b=2), 3)
        self.assertEqual(f(b=2, a=1), 3)
        self.assertEqual(len(calls), 1)
        f.cache_clear()
        f(a=1, b=2)
        self.assertEqual(len(calls), 2)

    def test_errors_are_not_cached(self):
        calls = []

        @L.memoize
        def f(x):
            calls.append(x)
            if len(calls) == 1:
                raise RuntimeError("first time fails")
            return x

        with self.assertRaises(RuntimeError):
            f(1)
        self.assertEqual(f(1), 1)
        self.assertEqual(f(1), 1)
        self.assertEqual(len(calls), 2)

    def test_ttl_and_maxsize(self):
        calls = []

        @L.memoize(ttl=0.05, maxsize=2)
        def f(x):
            calls.append(x)
            return x

        f(1)
        f(1)
        self.assertEqual(calls, [1])
        time.sleep(0.07)
        f(1)
        self.assertEqual(calls, [1, 1])
        f(2)
        f(3)                                # pushes out 1 (maxsize=2)
        f(1)
        self.assertEqual(calls, [1, 1, 2, 3, 1])
        with self.assertRaises(ValueError):
            L.memoize(ttl=0)(len)

    def test_async_functions(self):
        calls = []

        @L.memoize
        async def fetch(x):
            calls.append(x)
            await asyncio.sleep(0)
            return x * 10

        async def main():
            return [await fetch(1), await fetch(1), await fetch(2)]

        self.assertEqual(asyncio.run(main()), [10, 10, 20])
        self.assertEqual(calls, [1, 2])

    def test_recursion(self):
        @L.memoize
        def fib(n):
            return n if n < 2 else fib(n - 1) + fib(n - 2)

        self.assertEqual(fib(80), 23416728348467685)


class TestRetry(unittest.TestCase):

    def test_succeeds_after_failures(self):
        calls = []
        waits = []

        @L.retry(attempts=4, delay=0.01, backoff=2, jitter=0,
                 on_retry=lambda attempt, error, wait: waits.append((attempt, wait)))
        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise ConnectionError("try again")
            return "ok"

        self.assertEqual(flaky(), "ok")
        self.assertEqual(len(calls), 3)
        self.assertEqual(waits, [(1, 0.01), (2, 0.02)])

    def test_gives_up_and_raises(self):
        calls = []

        @L.retry(attempts=3, delay=0)
        def broken():
            calls.append(1)
            raise TimeoutError("down")

        with self.assertRaises(TimeoutError):
            broken()
        self.assertEqual(len(calls), 3)

    def test_only_listed_errors_are_retried(self):
        calls = []

        @L.retry(attempts=5, delay=0, exceptions=ConnectionError)
        def bad_input():
            calls.append(1)
            raise ValueError("my bug")

        with self.assertRaises(ValueError):
            bad_input()
        self.assertEqual(len(calls), 1)

    def test_max_delay_and_jitter_limits(self):
        waits = []

        @L.retry(attempts=6, delay=0.001, backoff=10, max_delay=0.002, jitter=0.5,
                 on_retry=lambda a, e, w: waits.append(w))
        def always_fails():
            raise OSError

        with self.assertRaises(OSError):
            always_fails()
        self.assertEqual(len(waits), 5)
        self.assertTrue(all(0 <= w <= 0.003 for w in waits), waits)

    def test_async(self):
        calls = []

        @L.retry(delay=0)
        async def flaky():
            calls.append(1)
            if len(calls) < 2:
                raise ConnectionError
            return "done"

        self.assertEqual(asyncio.run(flaky()), "done")

    def test_bad_settings(self):
        for kwargs in ({"attempts": 0}, {"delay": -1}, {"backoff": 0.5}, {"jitter": 2},
                       {"max_delay": NAN}):
            with self.assertRaises(ValueError, msg=kwargs):
                L.retry(**kwargs)(len)
        for kwargs in ({"exceptions": ()}, {"exceptions": (ValueError, "x")}, {"attempts": 2.0}):
            with self.assertRaises(TypeError, msg=kwargs):
                L.retry(**kwargs)(len)


class TestRateLimit(unittest.TestCase):

    def test_waits_when_over_the_limit(self):
        @L.rate_limit(5, 0.2)
        def ping():
            return time.monotonic()

        start = time.monotonic()
        stamps = [ping() for _ in range(11)]
        self.assertLess(stamps[4] - start, 0.1)         # first 5 go at once
        self.assertGreaterEqual(stamps[5] - start, 0.19)
        self.assertGreaterEqual(stamps[10] - start, 0.39)
        for i in range(5, 11):                          # never more than 5 per 0.2 s
            self.assertGreaterEqual(stamps[i] - stamps[i - 5], 0.19)

    def test_threads(self):
        stamps = []
        lock = threading.Lock()

        @L.rate_limit(3, 0.2)
        def work():
            with lock:
                stamps.append(time.monotonic())

        threads = [threading.Thread(target=work) for _ in range(9)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        stamps.sort()
        for i in range(3, 9):
            self.assertGreaterEqual(stamps[i] - stamps[i - 3], 0.19)

    def test_async(self):
        @L.rate_limit(2, 0.1)
        async def ping():
            return time.monotonic()

        async def main():
            return await asyncio.gather(*(ping() for _ in range(5)))

        start = time.monotonic()
        stamps = sorted(asyncio.run(main()))
        self.assertGreaterEqual(stamps[-1] - start, 0.19)

    def test_bad_settings(self):
        with self.assertRaises(TypeError):
            L.rate_limit(len)                   # forgot the brackets: @rate_limit(10, 60)
        with self.assertRaises(ValueError):
            L.rate_limit(0)
        with self.assertRaises(ValueError):
            L.rate_limit(1, 0)


class TestTrace(unittest.TestCase):

    def test_output(self):
        buf = io.StringIO()

        @L.trace(stream=buf, show_time=False)
        def add(a, b=0):
            return a + b

        self.assertEqual(add(1, b="x" if False else 2), 3)
        self.assertEqual(buf.getvalue(), "-> add(1, b=2)\n<- add(1, b=2) = 3\n")

    def test_method_names_keep_the_class(self):
        buf = io.StringIO()

        class Shop:
            @L.trace(stream=buf, show_time=False)
            def buy(self, item):
                return item

        Shop().buy("tea")
        self.assertIn("<- Shop.buy(", buf.getvalue())

    def test_errors_and_time(self):
        buf = io.StringIO()

        @L.trace(stream=buf)
        def boom():
            raise ValueError("bad value")

        with self.assertRaises(ValueError):
            boom()
        text = buf.getvalue()
        self.assertIn("<- boom raised ValueError: bad value  [", text)

    def test_long_values_are_shortened(self):
        buf = io.StringIO()
        L.trace(stream=buf, show_time=False)(len)(list(range(1000)))
        self.assertLess(len(buf.getvalue()), 200)

    def test_async(self):
        buf = io.StringIO()

        @L.trace(stream=buf, show_time=False)
        async def double(n):
            return n * 2

        self.assertEqual(asyncio.run(double(4)), 8)
        self.assertEqual(buf.getvalue(), "-> double(4)\n<- double(4) = 8\n")


class Shape:
    pass


class TestEnforceTypes(unittest.TestCase):

    def test_simple_hints(self):
        @L.enforce_types
        def greet(name: str, times: int = 1) -> str:
            return name * times

        self.assertEqual(greet("hi", 2), "hihi")
        self.assertEqual(greet("hi", True), "hi")       # bool is an int, as in typing rules
        with self.assertRaises(TypeError):
            greet(5)
        with self.assertRaises(TypeError):
            greet("hi", "2")
        with self.assertRaises(TypeError):
            greet()                                     # missing argument

    def test_return_value_is_checked(self):
        @L.enforce_types
        def broken() -> int:
            return "not an int"

        with self.assertRaises(TypeError) as caught:
            broken()
        self.assertIn("return value must be int", str(caught.exception))

    def test_typing_forms(self):
        @L.enforce_types
        def f(a: typing.Optional[int], b: typing.Union[int, str], c: typing.List[int],
              d: typing.Dict[str, float], e: typing.Tuple[int, ...], f: typing.Tuple[int, str],
              g: typing.Any, h: typing.Literal["r", "w"], i: typing.Callable,
              j: typing.Type[Shape], k: typing.Set[int], m: "Shape") -> None:
            return None

        good = dict(a=None, b="x", c=[1, 2], d={"x": 1}, e=(1, 2, 3), f=(1, "a"), g=object(),
                    h="r", i=len, j=Shape, k={1}, m=Shape())
        f(**good)
        bad = dict(a="1", b=1.5, c=[1, "2"], d={"x": "1"}, e=(1, "2"), f=(1, 2), h="x",
                   i=5, j=int, k={"1"}, m=5)
        for name, value in bad.items():
            with self.assertRaises(TypeError, msg=name):
                f(**dict(good, **{name: value}))

    def test_new_style_hints(self):
        if sys.version_info < (3, 10):
            self.skipTest("int | None needs Python 3.10+")
        namespace = {"L": L}
        exec("@L.enforce_types\ndef f(x: int | None, y: list[str]) -> dict[str, int]:\n"
             "    return {s: x or 0 for s in y}\n", namespace)
        f = namespace["f"]
        self.assertEqual(f(None, ["a"]), {"a": 0})
        with self.assertRaises(TypeError):
            f("1", ["a"])
        with self.assertRaises(TypeError):
            f(1, [1])

    def test_star_args_and_kwargs(self):
        @L.enforce_types
        def f(*nums: int, **names: str):
            return sum(nums)

        self.assertEqual(f(1, 2, a="x"), 3)
        with self.assertRaises(TypeError):
            f(1, "2")
        with self.assertRaises(TypeError):
            f(a=1)

    def test_newtype_typevar_and_no_hints(self):
        UserId = typing.NewType("UserId", int)
        Number = typing.TypeVar("Number", int, float)

        @L.enforce_types
        def f(u: UserId, n: Number):
            return u

        self.assertEqual(f(UserId(3), 2.5), 3)
        with self.assertRaises(TypeError):
            f("3", 1)
        with self.assertRaises(TypeError):
            f(3, "x")
        self.assertEqual(L.enforce_types(lambda x: x)(5), 5)

    def test_async(self):
        @L.enforce_types
        async def f(x: int) -> int:
            return x

        self.assertEqual(asyncio.run(f(1)), 1)
        with self.assertRaises(TypeError):
            asyncio.run(f("1"))


class TestParallel(unittest.TestCase):

    def test_pmap_keeps_order_and_runs_at_once(self):
        def slow_square(n):
            time.sleep(0.2)
            return n * n

        start = time.monotonic()
        self.assertEqual(L.pmap(slow_square, range(8), workers=8), [n * n for n in range(8)])
        self.assertLess(time.monotonic() - start, 1.0)      # one by one would take 1.6 s

    def test_pmap_errors(self):
        def check(n):
            if n == 2:
                raise ValueError(n)
            return n

        with self.assertRaises(ValueError):
            L.pmap(check, range(4))
        result = L.pmap(check, range(4), return_exceptions=True)
        self.assertEqual(result[:2], [0, 1])
        self.assertIsInstance(result[2], ValueError)
        self.assertEqual(L.pmap(check, []), [])
        with self.assertRaises(ValueError):
            L.pmap(check, [1], workers=0)

    def test_amap_limit_order_and_errors(self):
        running = [0]
        most = [0]

        async def job(n):
            running[0] += 1
            most[0] = max(most[0], running[0])
            await asyncio.sleep(0.01)
            running[0] -= 1
            if n == 3:
                raise KeyError(n)
            return n

        self.assertEqual(asyncio.run(L.amap(job, [0, 1, 2], limit=2)), [0, 1, 2])
        self.assertEqual(most[0], 2)
        with self.assertRaises(KeyError):
            asyncio.run(L.amap(job, range(6)))
        result = asyncio.run(L.amap(job, range(5), return_exceptions=True))
        self.assertIsInstance(result[3], KeyError)
        self.assertEqual(result[4], 4)
        self.assertEqual(asyncio.run(L.amap(job, [])), [])


# ---------------------------------------------------------------------------
# 7. AI / ML helpers and files
# ---------------------------------------------------------------------------

class TestMath(unittest.TestCase):

    def test_softmax(self):
        probs = L.softmax([1, 2, 3])
        self.assertAlmostEqual(sum(probs), 1.0, places=12)
        expected = [math.exp(x) / sum(math.exp(y) for y in [1, 2, 3]) for x in [1, 2, 3]]
        for p, e in zip(probs, expected):
            self.assertAlmostEqual(p, e, places=12)
        self.assertEqual(L.softmax([5]), [1.0])
        self.assertEqual(L.softmax([]), [])
        self.assertEqual(L.softmax([1, INF, INF]), [0.0, 0.5, 0.5])
        sharp = L.softmax([1, 2], temperature=0.1)
        flat = L.softmax([1, 2], temperature=10)
        self.assertGreater(sharp[1], 0.99)
        self.assertLess(flat[1], 0.55)
        for bad in (0, -1, INF, NAN, "1"):
            with self.assertRaises(ValueError):
                L.softmax([1], temperature=bad)

    def test_sigmoid(self):
        for x in (-50, -3.5, 0, 0.1, 7, 709, 800):
            self.assertAlmostEqual(L.sigmoid(-x), 1 - L.sigmoid(x), places=12)
        self.assertEqual(L.sigmoid(-INF), 0.0)
        self.assertEqual(L.sigmoid(INF), 1.0)

    def test_logsumexp(self):
        values = [0.5, -1.0, 2.0]
        self.assertAlmostEqual(L.logsumexp(values), math.log(sum(map(math.exp, values))))
        self.assertEqual(L.logsumexp([]), -INF)
        self.assertEqual(L.logsumexp([1, INF]), INF)
        self.assertEqual(L.logsumexp([-INF, -INF]), -INF)

    def test_dot_and_norm(self):
        self.assertEqual(L.dot([], []), 0)
        self.assertEqual(L.dot((x for x in [1, 2]), iter([3, 4])), 11)
        self.assertAlmostEqual(L.dot([0.1] * 10, [1.0] * 10), 1.0, places=15)
        with self.assertRaises(ValueError):
            L.dot([1, 2], [1])
        self.assertEqual(L.norm([]), 0.0)
        self.assertEqual(L.norm([1e200, 1e200]), math.sqrt(2) * 1e200)  # no overflow

    def test_cosine_and_normalize(self):
        self.assertAlmostEqual(L.cosine_similarity([1, 2, 3], [2, 4, 6]), 1.0)
        self.assertAlmostEqual(L.cosine_similarity([1, 2], [-1, -2]), -1.0)
        self.assertEqual(L.cosine_similarity([0, 0], [1, 2]), 0.0)
        with self.assertRaises(ValueError):
            L.cosine_similarity([1], [1, 2])
        unit = L.normalize([1, 2, 2])
        self.assertAlmostEqual(L.norm(unit), 1.0)
        self.assertEqual(L.normalize([0, 0]), [0.0, 0.0])
        self.assertEqual(L.normalize([]), [])

    def test_scaling(self):
        z = L.standardize([1, 2, 3, 4])
        self.assertAlmostEqual(sum(z), 0.0)
        self.assertAlmostEqual(math.sqrt(sum(v * v for v in z) / len(z)), 1.0)
        self.assertEqual(L.standardize([5, 5]), [0.0, 0.0])
        self.assertEqual(L.standardize([0.1, 0.1, 0.1]), [0.0, 0.0, 0.0])  # gave -1s before
        self.assertEqual(L.standardize([]), [])
        self.assertEqual(L.minmax_scale([3, 3]), [0.0, 0.0])
        self.assertEqual(L.minmax_scale([0, 5, 10], -1, 1), [-1.0, 0.0, 1.0])
        self.assertEqual(L.minmax_scale([]), [])
        with self.assertRaises(ValueError):
            L.minmax_scale([1, 2], 1, 0)

    def test_scaling_extremes(self):
        self.assertEqual(L.standardize([-1e308, 1e308]), [-1.0, 1.0])     # x*x overflows
        tiny = L.standardize([1e-200, 2e-200, 3e-200])                      # x*x underflows
        self.assertAlmostEqual(tiny[0], -1.224744871391589)
        self.assertEqual(L.minmax_scale([-1e308, 0.0, 1e308]), [0.0, 0.5, 1.0])
        for bad in ([1.0, INF], [NAN, 1.0], [1.0, NAN]):
            with self.assertRaises(ValueError):
                L.standardize(bad)
            with self.assertRaises(ValueError):
                L.minmax_scale(bad)

    def test_one_hot(self):
        self.assertEqual(L.one_hot(0, 1), [1])
        for args in ((3, 3), (-1, 3), (0, 0)):
            with self.assertRaises(ValueError):
                L.one_hot(*args)
        with self.assertRaises(TypeError):
            L.one_hot(1.0, 3)


class TestDataPrep(unittest.TestCase):

    def test_train_test_split(self):
        X = list(range(10))
        y = [f"label{i}" for i in X]
        X_train, X_test, y_train, y_test = L.train_test_split(X, y, test_size=0.25, seed=1)
        self.assertEqual((len(X_train), len(X_test)), (7, 3))      # 2.5 rounds up to 3
        self.assertEqual(sorted(X_train + X_test), X)
        self.assertEqual(y_test, [f"label{i}" for i in X_test])    # pairs stay together
        again = L.train_test_split(X, y, test_size=0.25, seed=1)
        self.assertEqual(again, [X_train, X_test, y_train, y_test])
        self.assertEqual(L.train_test_split(X, test_size=4, shuffle=False),
                         [[0, 1, 2, 3, 4, 5], [6, 7, 8, 9]])
        bad_cases = [dict(test_size=0.0), dict(test_size=1.0), dict(test_size=10),
                     dict(test_size=0), dict(test_size=1.5)]
        for kwargs in bad_cases:
            with self.assertRaises(ValueError, msg=kwargs):
                L.train_test_split(X, **kwargs)
        with self.assertRaises(ValueError):
            L.train_test_split([1, 2, 3], [1, 2])
        with self.assertRaises(TypeError):
            L.train_test_split()

    def test_seed_everything(self):
        L.seed_everything(123)
        first = [random.random() for _ in range(3)]
        L.seed_everything(123)
        self.assertEqual([random.random() for _ in range(3)], first)
        self.assertEqual(os.environ["PYTHONHASHSEED"], "123")
        with self.assertRaises(ValueError):
            L.seed_everything(-1)

    @unittest.skipUnless("numpy" in sys.modules or __import__("importlib.util").util
                         .find_spec("numpy"), "numpy is not installed")
    def test_seed_everything_numpy(self):
        import numpy as np
        L.seed_everything(2**40 + 5)            # bigger than numpy's limit: must not fail
        a = np.random.rand(3)
        L.seed_everything(2**40 + 5)
        self.assertTrue((np.random.rand(3) == a).all())

    def test_chunk_text(self):
        text = ("Python is fun. " * 40 + "\n\n" + "word " * 120).strip()
        for size, overlap in ((50, 0), (100, 20), (37, 36), (10, 3)):
            pieces = L.chunk_text(text, size, overlap)
            self.assertTrue(all(0 < len(p) <= size for p in pieces))
            if overlap == 0:
                self.assertEqual("".join(pieces), text)
            for before, after in zip(pieces, pieces[1:]):
                if overlap:
                    self.assertTrue(after.startswith(before[-overlap:]))
            self.assertTrue(text.endswith(pieces[-1]))
        self.assertEqual(L.chunk_text("", 10), [])
        self.assertEqual(L.chunk_text("short", 10), ["short"])
        # default overlap is 20% of size (max 200), so a small size just works
        words = "word " * 100
        pieces = L.chunk_text(words, 100)
        for before, after in zip(pieces, pieces[1:]):
            self.assertTrue(after.startswith(before[-20:]))
        self.assertEqual(len(L.chunk_text("x" * 5000, 2000)), 3)   # overlap 200
        self.assertEqual(L.chunk_text("abcdef", 4), ["abcd", "ef"])  # overlap 0
        self.assertEqual(L.chunk_text("x" * 25, 10, 0), ["x" * 10, "x" * 10, "x" * 5])
        with self.assertRaises(ValueError):
            L.chunk_text("abc", 5, 5)
        with self.assertRaises(TypeError):
            L.chunk_text(b"abc", 5, 1)

    def test_extract_json(self):
        self.assertEqual(L.extract_json('{"a": 1}'), {"a": 1})
        self.assertEqual(L.extract_json(' [1, 2] '), [1, 2])
        reply = 'Here you go:\n```json\n{"items": ["tea", "cake"]}\n```\nAnything else?'
        self.assertEqual(L.extract_json(reply), {"items": ["tea", "cake"]})
        self.assertEqual(L.extract_json("bad {oops} then {\"ok\": true}"), {"ok": True})
        self.assertEqual(L.extract_json(b'{"b": 2}'), {"b": 2})
        with self.assertRaises(ValueError):
            L.extract_json("nothing")
        self.assertEqual(L.extract_json("{broken", default={}), {})
        deep = "[" * 100_000                    # json raises RecursionError here
        self.assertIsNone(L.extract_json(deep, default=None))
        with self.assertRaises(ValueError):
            L.extract_json(deep)


class Colour(enum.Enum):
    RED = "red"


@dataclasses.dataclass
class Order:
    item: str
    qty: int


class TestJsonAndFiles(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def test_to_json_types(self):
        data = {
            "set": {3, 1}, "tuple": (1, 2), "date": datetime.date(2026, 12, 6),
            "time": datetime.datetime(2026, 12, 6, 9, 30), "price": Decimal("49.90"),
            "order": Order("cake", 2), "colour": Colour.RED, "path": pathlib.PurePosixPath("a/b"),
            "raw": b"hi", "id": uuid.UUID(int=1), "frac": Fraction(1, 4),
            "gap": datetime.timedelta(minutes=1), "frozen": L.frozendict(k=1),
            "text": "ಕನ್ನಡ 🍰",
        }
        back = json.loads(L.to_json(data))
        self.assertEqual(back["set"], [1, 3])
        self.assertEqual(back["tuple"], [1, 2])
        self.assertEqual(back["date"], "2026-12-06")
        self.assertEqual(back["time"], "2026-12-06T09:30:00")
        self.assertEqual(back["price"], "49.90")
        self.assertEqual(back["order"], {"item": "cake", "qty": 2})
        self.assertEqual(back["colour"], "red")
        self.assertEqual(back["path"], "a/b")
        self.assertEqual(back["raw"], "aGk=")
        self.assertEqual(back["id"], "00000000-0000-0000-0000-000000000001")
        self.assertEqual(back["frac"], 0.25)
        self.assertEqual(back["gap"], 60.0)
        self.assertEqual(back["frozen"], {"k": 1})
        self.assertIn("ಕನ್ನಡ 🍰", L.to_json(data))
        self.assertIn("\n  ", L.to_json({"a": 1}, indent=2))
        with self.assertRaises(TypeError):
            L.to_json(object())

    def test_text_round_trip_and_bom(self):
        path = self.dir / "note.txt"
        L.write_text(path, "ನಮಸ್ಕಾರ 👋\nline 2")
        self.assertEqual(L.read_text(path), "ನಮಸ್ಕಾರ 👋\nline 2")
        path.write_bytes(b"\xef\xbb\xbf{\"a\": 1}")       # a UTF-8 BOM, like old Notepad
        self.assertEqual(L.read_json(path), {"a": 1})
        L.write_text(path, "plain", atomic=False)
        self.assertEqual(L.read_text(path), "plain")
        with self.assertRaises(TypeError):
            L.write_text(path, b"bytes")

    def test_atomic_write_leaves_no_temp_files(self):
        path = self.dir / "data.json"
        L.write_json(path, {"n": 1})
        L.write_json(path, {"n": 2})
        self.assertEqual(L.read_json(path), {"n": 2})
        self.assertEqual(os.listdir(self.dir), ["data.json"])

    @unittest.skipIf(os.name == "nt", "file permission bits are a Unix feature")
    def test_atomic_write_keeps_permissions(self):
        path = self.dir / "secret.txt"
        path.write_text("x")
        os.chmod(path, 0o600)
        L.write_text(path, "y")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_failed_write_keeps_old_file(self):
        path = self.dir / "keep.txt"
        L.write_text(path, "old")

        class Exploding(str):
            pass

        original_fsync = os.fsync

        def fail(fd):
            raise OSError("disk problem")

        os.fsync = fail
        try:
            with self.assertRaises(OSError):
                L.write_text(path, "new")
        finally:
            os.fsync = original_fsync
        self.assertEqual(L.read_text(path), "old")
        self.assertEqual(os.listdir(self.dir), ["keep.txt"])

    def test_jsonl(self):
        path = self.dir / "rows.jsonl"
        L.write_jsonl(path, [{"q": "2+2?", "a": "4"}, {"q": "line\nbreak", "a": "ಹೌದು"}])
        L.write_jsonl(path, [{"q": "added"}], append=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n\n")                     # blank lines are skipped
        rows = L.read_jsonl(path)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1]["q"], "line\nbreak")
        self.assertEqual(rows[2], {"q": "added"})
        with open(path, "a", encoding="utf-8") as f:
            f.write("{not json}\n")
        with self.assertRaises(ValueError) as caught:
            L.read_jsonl(path)
        self.assertIn("line 6", str(caught.exception))
        L.write_jsonl(path, [])
        self.assertEqual(L.read_jsonl(path), [])


class TestPublicNames(unittest.TestCase):

    def test_every_public_name_exists_and_has_help_text(self):
        for name in L.__all__:
            obj = getattr(L, name)
            self.assertTrue(getattr(obj, "__doc__", None), f"{name} has no docstring")
        self.assertEqual(len(L.__all__), len(set(L.__all__)))


if __name__ == "__main__":
    unittest.main()
