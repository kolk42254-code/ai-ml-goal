"""Loop.py - faster, safer helpers for loops, lists, tuples, dicts, numbers,
functions and AI/ML work.

Works on Python 3.8 to 3.15 (the tests pass on every one of them). When your
Python has a newer, faster built-in (itertools.batched in 3.12, math.sumprod in
3.12, frozendict in 3.15), this file uses it automatically.

HOW TO USE
    from Loop import show, argmax, chunks      # pick what you need
    import Loop as L                           # or everything: L.argmax(...)
    python Loop.py                             # speed check on YOUR computer
    python -m unittest test_loop               # run all the tests

THE HONEST SPEED RULE
    max(), min(), sum(), sorted(), list() and tuple() are written in C. A
    function written in Python cannot beat them at their own job, so this file
    does not pretend to. It adds what they are missing (the index of the max,
    NaN safety, safe defaults, ...) and still lets C run the long loops.

WHAT IS INSIDE
    1. Output, input, timing  show, tout, tcount, timer, bench,
                              fast_input, input_ints, input_all_ints
    2. Loops                  each, each_star, map_fast, where, repeat,
                              loop_while, chunks, window, progress,
                              first, last, ilen
    3. Lists, tuples, dicts   flatten, unique, group_by, partition, compact,
                              find, find_if, at, grid, as_list, freeze,
                              natsorted, natural_key, zip_strict, frange,
                              deep_get, deep_merge
    4. Better max/min/round   argmax, argmin, minmax, nanmax, nanmin, top_k,
                              clamp, round_half_up, to_bool, to_int, to_float
    5. Data types             frozendict, SortedList, TTLCache
    6. Function helpers       memoize, retry, rate_limit, trace,
                              enforce_types, pmap, amap
    7. AI/ML and files        softmax, sigmoid, logsumexp, dot, norm,
                              cosine_similarity, normalize, standardize,
                              minmax_scale, one_hot, train_test_split,
                              seed_everything, chunk_text, extract_json,
                              to_json, read_text, write_text, read_json,
                              write_json, read_jsonl, write_jsonl

BUILT-IN WEAKNESSES THIS FILE FIXES (each one was checked by running Python)
    max([nan, 1, 3]) is nan, but max([1, nan, 3]) is 3   -> nanmax, nanmin
    max() gives the value, not where it is               -> argmax, argmin, top_k
    round(2.5) == 2 and round(2.675, 2) == 2.67          -> round_half_up
    bool("False") is True                                -> to_bool
    int("3.0") and int("1,000") raise ValueError         -> to_int, to_float
    list("abc") gives ['a', 'b', 'c']                    -> as_list
    [[0] * 3] * 3 makes 3 copies of the SAME row         -> grid
    list.index() raises ValueError when x is missing     -> find, find_if, at
    filter(None, data) also throws away 0 and ""         -> compact
    zip() silently drops extra items                     -> zip_strict
    itertools.groupby() needs sorted input               -> group_by
    sorted(["file10", "file2"]) puts file10 first        -> natsorted
    range() only takes whole numbers                     -> frange
    lru_cache fails on list/dict args and on async def   -> memoize
    math.exp(1000) raises OverflowError                  -> sigmoid, softmax
    json.dumps() fails on sets and escapes Kannada text  -> to_json
    json.loads() fails on a file saved with a UTF-8 BOM  -> read_text, read_json
    print() in a loop is slow for many lines             -> show(lines=...)
    input() is slow for big inputs                       -> fast_input, input_ints
    type hints are never checked when code runs          -> enforce_types
    dicts cannot be dict keys or set items (before 3.15) -> frozendict, freeze
    sum([0.1] * 10) is 0.9999999999999999 before 3.12    -> use math.fsum (built in)
"""

import math
import numbers
import operator
import sys
import threading
import time
import types
from bisect import bisect_left, bisect_right, insort
from collections import OrderedDict, defaultdict, deque
from collections.abc import Callable as _AbcCallable
from collections.abc import Mapping, Sequence
from functools import partial, wraps
from heapq import nlargest, nsmallest
from itertools import compress, count, filterfalse, islice, starmap
from itertools import repeat as _repeat

__version__ = "2.0"

__all__ = [
    # 1. output, input, timing
    "show", "tout", "tcount", "timer", "Timer", "bench",
    "fast_input", "input_ints", "input_all_ints",
    # 2. loops
    "each", "each_star", "map_fast", "where", "repeat", "loop_while",
    "chunks", "window", "progress", "first", "last", "ilen",
    # 3. lists, tuples, dicts
    "flatten", "unique", "group_by", "partition", "compact", "find",
    "find_if", "at", "grid", "as_list", "freeze", "natsorted",
    "natural_key", "zip_strict", "frange", "deep_get", "deep_merge",
    # 4. better max/min/round, safe conversion
    "argmax", "argmin", "minmax", "nanmax", "nanmin", "top_k", "clamp",
    "round_half_up", "to_bool", "to_int", "to_float",
    # 5. data types
    "frozendict", "SortedList", "TTLCache",
    # 6. function helpers
    "memoize", "retry", "rate_limit", "trace", "enforce_types", "pmap", "amap",
    # 7. AI/ML and files
    "softmax", "sigmoid", "logsumexp", "dot", "norm", "cosine_similarity",
    "normalize", "standardize", "minmax_scale", "one_hot",
    "train_test_split", "seed_everything", "chunk_text", "extract_json",
    "to_json", "read_text", "write_text", "read_json", "write_json",
    "read_jsonl", "write_jsonl",
]

# Newer, faster built-ins are used when this Python has them.
try:
    from itertools import batched as _batched          # Python 3.12+
except ImportError:
    _batched = None
_sumprod = getattr(math, "sumprod", None)                # Python 3.12+
_is_not_none = getattr(operator, "is_not_none", None)    # Python 3.14+
if _is_not_none is None:
    _is_not_none = partial(operator.is_not, None)        # is_not(None, x) == (x is not None)


class _Missing:
    """Marks "no default given" (None cannot, because None is a real value)."""
    __slots__ = ()

    def __repr__(self):
        return "<no default>"


_MISSING = _Missing()


def _int_arg(value, name, minimum=0):
    """Return value as an int, or raise a clear TypeError/ValueError."""
    if isinstance(value, bool) or not hasattr(type(value), "__index__"):
        raise TypeError(f"{name} must be an int, not {type(value).__name__}")
    value = operator.index(value)
    if value < minimum:
        raise ValueError(f"{name} must be {minimum} or more, got {value}")
    return value


def _seconds_arg(value, name, allow_zero=True):
    """Return value as a float number of seconds, or raise a clear error."""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise TypeError(f"{name} must be a number of seconds, not {type(value).__name__}")
    try:
        seconds = float(value)
    except OverflowError:
        raise ValueError(f"{name} is too large: {value}") from None
    if not math.isfinite(seconds):
        raise ValueError(f"{name} must be a finite number, got {value}")
    if seconds < 0 or (seconds == 0 and not allow_zero):
        rule = "0 or more" if allow_zero else "more than 0"
        raise ValueError(f"{name} must be {rule}, got {value}")
    return seconds


def _as_seq(iterable):
    """A list or tuple as it is; anything else (generators, sets...) as a list."""
    return iterable if type(iterable) in (list, tuple) else list(iterable)


def _func_name(func):
    """A short readable name: "Shop.buy" for a method, "add" for a function
    made inside another function (not "main.<locals>.add")."""
    name = getattr(func, "__qualname__", None) or repr(func)
    return name.rpartition("<locals>.")[2]


# ===========================================================================
# 1. OUTPUT, INPUT AND TIMING
# ===========================================================================

def show(*values, sep=" ", end="\n", lines=None, stream=None, flush=False, file=None):
    """print() replacement that is much faster for many lines.

    show("a", 1)            same as print("a", 1)
    show(lines=my_list)     one item per line, written in blocks of 4096 lines

    Speed (measured, 100,000 lines, Python 3.8-3.15): lines= was 5-10x faster
    than a print() loop in a terminal, and 2.7-6.6x faster writing to a file
    (the most for text, the least for numbers).
    For ONE short value print() is 2-3x faster, because print() is written
    in C - keep using print() for that.
    With lines=, `end` goes after every line and `sep` is not used.
    Takes print()'s arguments too: sep/end may be None and file= works.

    >>> show("total:", 3, 4.5)
    total: 3 4.5
    >>> show(lines=["a", "b"])
    a
    b
    >>> show(1, 2, sep=None, end=None)
    1 2
    """
    if file is not None:
        if stream is not None:
            raise TypeError("give stream= or file=, not both")
        stream = file
    if stream is None:
        stream = sys.stdout
        if stream is None:      # pythonw.exe / no console: print() also prints nothing
            return
    if sep is None:
        sep = " "
    elif not isinstance(sep, str):
        raise TypeError(f"sep must be None or a string, not {type(sep).__name__}")
    if end is None:
        end = "\n"
    elif not isinstance(end, str):
        raise TypeError(f"end must be None or a string, not {type(end).__name__}")
    write = stream.write
    if lines is None:
        write(sep.join(map(str, values)) + end)
    else:
        if values:
            raise ValueError("use values or lines=, not both")
        if isinstance(lines, (str, bytes, bytearray)):
            raise TypeError("lines= needs a list of lines, not one string; "
                            "use show(text) to print one string")
        it = map(str, lines)
        while batch := list(islice(it, 4096)):
            write(end.join(batch) + end)
    if flush:
        stream.flush()


def tout(sec):
    """Pause the program for `sec` seconds (time.sleep with clear errors).

    >>> tout(0.01)
    >>> tout(-1)
    Traceback (most recent call last):
    ValueError: sec must be 0 or more, got -1
    """
    time.sleep(_seconds_arg(sec, "sec"))


# High-resolution clock for timing code:  t = tcount(); ...; print(tcount() - t)
# It IS time.perf_counter (no wrapper), so it adds no extra time to what you measure.
# For whole nanoseconds use time.perf_counter_ns().
tcount = time.perf_counter


def _fmt_seconds(sec):
    """0.0123 -> '12.30 ms' (ASCII only, so it prints on every console)."""
    if sec < 1e-6:
        return f"{sec * 1e9:.0f} ns"
    if sec < 1e-3:
        return f"{sec * 1e6:.2f} us"
    if sec < 1:
        return f"{sec * 1e3:.2f} ms"
    if sec < 60:
        return f"{sec:.3f} s"
    minutes, rest = divmod(sec, 60)
    return f"{int(minutes)} min {rest:.1f} s"


class Timer:
    """Times a `with` block or every call of a function. Make one with timer()."""

    __slots__ = ("label", "stream", "quiet", "start", "elapsed")

    def __init__(self, label=None, stream=None, quiet=False):
        self.label = label
        self.stream = stream
        self.quiet = quiet
        self.start = None
        self.elapsed = None     # seconds, set when the block or call ends

    def __enter__(self):
        self.elapsed = None
        self.start = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.elapsed = time.perf_counter() - self.start
        self._report(self.label or "block", self.elapsed, exc)
        return False            # never hide an error

    def _report(self, label, seconds, error=None):
        if self.quiet:
            return
        out = self.stream if self.stream is not None else sys.stdout
        if out is None:
            return
        note = f" (raised {type(error).__name__})" if error is not None else ""
        out.write(f"[timer] {label}: {_fmt_seconds(seconds)}{note}\n")

    def __call__(self, func):
        import inspect
        label = self.label or _func_name(func)
        clock = time.perf_counter
        if inspect.iscoroutinefunction(func):
            @wraps(func)
            async def async_timed(*args, **kwargs):
                t0 = clock()
                try:
                    result = await func(*args, **kwargs)
                except BaseException as error:
                    self.elapsed = clock() - t0
                    self._report(label, self.elapsed, error)
                    raise
                self.elapsed = clock() - t0
                self._report(label, self.elapsed)
                return result
            return async_timed

        @wraps(func)
        def timed(*args, **kwargs):
            t0 = clock()
            try:
                result = func(*args, **kwargs)
            except BaseException as error:
                self.elapsed = clock() - t0
                self._report(label, self.elapsed, error)
                raise
            self.elapsed = clock() - t0
            self._report(label, self.elapsed)
            return result
        return timed


def timer(label=None, *, stream=None, quiet=False):
    """Measure how long code takes.

        with timer("load data"):        # prints  [timer] load data: 12.30 ms
            data = load()

        @timer                          # prints the time of every call
        def train(): ...

        with timer(quiet=True) as t:    # prints nothing; t.elapsed = seconds
            work()

    >>> with timer("sum"):                        # doctest: +ELLIPSIS
    ...     total = sum(range(1000))
    [timer] sum: ...
    """
    if callable(label):         # used as @timer without brackets
        return Timer(None, stream, quiet)(label)
    return Timer(label, stream, quiet)


def bench(*funcs, args=(), kwargs=None, repeat=5, number=None, stream=None):
    """Compare the speed of functions on the same input; prints fastest first.

        bench(sorted, my_sort, args=(data,))
        bench(("built-in", sorted), ("mine", my_sort), args=(data,))

    Every function gets the SAME args, so a function must not change them
    (an in-place sort would make every later run measure sorted data).
    Each time is the best of `repeat` runs (the least disturbed one).
    Returns [(name, seconds_per_call), ...], fastest first.
    """
    import timeit
    if not funcs:
        raise TypeError("bench() needs at least one function")
    if not isinstance(args, tuple):
        raise TypeError("args must be a tuple, for one argument write args=(data,)")
    repeat = _int_arg(repeat, "repeat", 1)
    if number is not None:
        number = _int_arg(number, "number", 1)
    kwargs = {} if kwargs is None else dict(kwargs)
    results = []
    for item in funcs:
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], str):
            name, func = item
        else:
            func = item
            name = _func_name(func)
        if not callable(func):
            raise TypeError(f"{name!r} is not a function")
        clock = timeit.Timer(partial(func, *args, **kwargs))
        loops = number or clock.autorange()[0]
        best = min(clock.repeat(repeat=repeat, number=loops)) / loops
        results.append((name, best))
    results.sort(key=operator.itemgetter(1))
    out = stream if stream is not None else sys.stdout
    if out is not None:
        width = max(len(name) for name, _ in results)
        fastest = results[0][1]
        out.write("fastest first (time per call):\n")
        for place, (name, seconds) in enumerate(results, 1):
            ratio = seconds / fastest if fastest > 0 else 1.0
            note = "fastest" if place == 1 else f"{ratio:.2f}x slower"
            out.write(f"  {place}. {name:<{width}}  {_fmt_seconds(seconds):>10}  {note}\n")
    return results


def _stdin():
    stdin = sys.stdin
    if stdin is None:
        raise EOFError("there is no input (sys.stdin is None)")
    return getattr(stdin, "buffer", stdin)      # bytes are faster; IDLE has no .buffer


def fast_input():
    """input() for big inputs (competitive programming). Reading 100,000 lines
    was 1.6-2.1x faster than input() (measured, Python 3.8-3.15).
    Returns the line without its newline; raises EOFError at the end, like input().
    """
    line = _stdin().readline()
    if not line:
        raise EOFError("EOF when reading a line")
    if isinstance(line, bytes):
        line = line.decode()
    return line.rstrip("\r\n")


def input_ints():
    """Read one line of whole numbers: "3 4 5" -> [3, 4, 5]. EOFError at the end."""
    line = _stdin().readline()
    if not line:
        raise EOFError("EOF when reading a line")
    return list(map(int, line.split()))


def input_all_ints():
    """Read ALL the remaining input and return every whole number in it."""
    return list(map(int, _stdin().read().split()))


# ===========================================================================
# 2. LOOPS
# ===========================================================================

def each(iterable, func, *args, **kwargs):
    """Call func(item, *args, **kwargs) for every item (a loop for side effects).

    Fixed: extra arguments now come AFTER the item. The old version called
    func(*args, item), so each(nums, pow, 2) worked out 2**n instead of n**2.

    Speed (measured, Python 3.8-3.15): with a built-in function such as
    list.append it was 1.0-1.3x faster than a for loop (2.5x on 3.8). With
    your OWN def or lambda, a plain for loop was as fast or up to 1.3x faster
    on Python 3.12+, so there each() is for short code, not for speed.

    >>> each([1, 2], show, "!", sep="")
    1!
    2!
    """
    if kwargs:
        func = partial(func, **kwargs)
    if args:
        deque(map(func, iterable, *map(_repeat, args)), maxlen=0)
    else:
        deque(map(func, iterable), maxlen=0)


def each_star(iterable, func):
    """Call func(*item) for every item: [(1, 2), (3, 4)] runs func(1, 2), func(3, 4).

    >>> each_star([("a", 1), ("b", 2)], show)
    a 1
    b 2
    """
    deque(starmap(func, iterable), maxlen=0)


def map_fast(iterable, func, *args, **kwargs):
    """Return [func(item, *args, **kwargs) for item in iterable].

    Fixed: the item comes first, so map_fast([1, 2, 3], pow, 2) is [1, 4, 9]
    (the old version gave [2, 4, 8]). Speed (measured): about the same as a
    list comprehension on Python 3.11-3.15 (from 1.2x slower to 1.1x faster,
    depending on the version), 1.3x faster on 3.8.

    >>> map_fast([1, 2, 3], pow, 2)
    [1, 4, 9]
    >>> map_fast(["a", "b"], str.upper)
    ['A', 'B']
    """
    if kwargs:
        func = partial(func, **kwargs)
    if args:
        return list(map(func, iterable, *map(_repeat, args)))
    return list(map(func, iterable))


def where(iterable, predicate=None):
    """Lazy filter: the items where predicate(item) is true.
    With predicate=None it keeps truthy items, so it ALSO drops 0 and "" -
    use compact() to drop only None.

    >>> list(where([1, 2, 3, 4], lambda n: n % 2 == 0))
    [2, 4]
    """
    return filter(predicate, iterable)


def repeat(times, func, *args, **kwargs):
    """Call func(*args, **kwargs) `times` times (no loop variable needed).
    Note: `from Loop import *` hides itertools.repeat behind this name.

    >>> repeat(2, show, "hi")
    hi
    hi
    """
    times = _int_arg(times, "times")
    if args or kwargs:
        func = partial(func, *args, **kwargs)
    deque(starmap(func, _repeat((), times)), maxlen=0)


def loop_while(condition_fn, action_fn, delay=0, *, max_iter=None, timeout=None):
    """Run action_fn() while condition_fn() is true; returns how many times it ran.

    delay:    seconds to wait after each run (0 = no waiting)
    max_iter: stop after this many runs (protects you from an endless loop)
    timeout:  stop after this many seconds

    >>> todo = ["a", "b", "c"]
    >>> loop_while(lambda: todo, todo.pop)
    3
    >>> loop_while(lambda: True, lambda: None, max_iter=5)
    5
    """
    delay = _seconds_arg(delay, "delay")
    if max_iter is not None:
        max_iter = _int_arg(max_iter, "max_iter")
    deadline = None
    if timeout is not None:
        deadline = time.monotonic() + _seconds_arg(timeout, "timeout")
    runs = 0
    while ((max_iter is None or runs < max_iter)
           and (deadline is None or time.monotonic() < deadline)
           and condition_fn()):
        action_fn()
        runs += 1
        if delay:
            if deadline is None:
                time.sleep(delay)
            else:
                time.sleep(max(0.0, min(delay, deadline - time.monotonic())))
    return runs


def chunks(iterable, size):
    """Split into lists of `size` items (the last one may be shorter). Lazy.

    Fixed: a bad size now fails at once; the old version only failed later,
    when the loop started. Uses itertools.batched on Python 3.12+.

    >>> list(chunks(range(7), 3))
    [[0, 1, 2], [3, 4, 5], [6]]
    """
    size = _int_arg(size, "size", 1)
    it = iter(iterable)
    if _batched is not None:
        return map(list, _batched(it, size))
    return _chunks(it, size)


def _chunks(it, size):
    while batch := list(islice(it, size)):
        yield batch


def window(iterable, size, step=1):
    """Sliding windows as tuples (moving averages, n-grams, pairs). Lazy.
    Fewer than `size` items gives no windows at all.

    >>> list(window([1, 2, 3, 4, 5], 3))
    [(1, 2, 3), (2, 3, 4), (3, 4, 5)]
    >>> list(window("abcdef", 2, step=2))
    [('a', 'b'), ('c', 'd'), ('e', 'f')]
    """
    size = _int_arg(size, "size", 1)
    step = _int_arg(step, "step", 1)
    return _window(iter(iterable), size, step)


def _window(it, size, step):
    win = deque(islice(it, size - 1), maxlen=size)
    skip = 0
    for item in it:
        win.append(item)
        if skip:
            skip -= 1
        else:
            yield tuple(win)
            skip = step - 1


def _fmt_clock(sec):
    sec = int(sec)
    hours, rest = divmod(sec, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def _fmt_rate(rate):
    if rate >= 1:
        return f"{rate:.1f}/s"
    if rate > 0:
        return f"{1 / rate:.1f}s each"
    return "?/s"


def progress(iterable, total=None, label="", *, stream=None, width=25, every=0.1):
    """Wrap a loop to show a live progress bar, speed and time left.

        for row in progress(rows, label="training"):
            ...
        training  42% |##########---------------| 420/1000 [00:01<00:02, 380.5/s]

    Writes to stderr (so it does not mix with your normal output) and redraws
    at most every `every` seconds; it only reads the clock now and then, so
    it adds very little time to the loop.
    """
    if total is None:
        try:
            total = len(iterable)
        except TypeError:
            total = None
    else:
        total = _int_arg(total, "total")
    width = _int_arg(width, "width", 1)
    every = _seconds_arg(every, "every")
    return _progress(iter(iterable), total, str(label), stream, width, every)


def _progress(it, total, label, stream, width, every):
    out = stream if stream is not None else sys.stderr
    if out is None:             # no console (pythonw.exe): just loop
        yield from it
        return
    clock = time.perf_counter
    start = last_draw = clock()
    done = 0
    next_check = 1
    shown = 0
    encoding = (getattr(out, "encoding", None) or "").lower().replace("-", "")
    full, empty = ("█", "░") if encoding == "utf8" else ("#", "-")
    prefix = label + " " if label else ""

    def draw(final=False):
        nonlocal shown
        elapsed = clock() - start
        rate = done / elapsed if elapsed > 0 else 0.0
        if total:
            part = min(done / total, 1.0)
            filled = int(part * width)
            left = (total - done) / rate if rate > 0 and done < total else 0.0
            text = (f"{prefix}{part:4.0%} |{full * filled}{empty * (width - filled)}| "
                    f"{done}/{total} [{_fmt_clock(elapsed)}<{_fmt_clock(left)}, "
                    f"{_fmt_rate(rate)}]")
        else:
            text = f"{prefix}{done} [{_fmt_clock(elapsed)}, {_fmt_rate(rate)}]"
        out.write("\r" + text + " " * max(0, shown - len(text)) + ("\n" if final else ""))
        out.flush()
        shown = len(text)

    try:
        draw()
        for item in it:
            yield item
            done += 1
            if done >= next_check:
                now = clock()
                if now - last_draw >= every:
                    draw()
                    last_draw = now
                elapsed = now - start
                # look at the clock again after about a tenth of `every`
                step = int(done / elapsed * every / 10) if elapsed > 0 else 1
                next_check = done + max(1, step)
    finally:
        draw(final=True)


def first(iterable, default=_MISSING, pred=None):
    """First item, or the first item where pred(item) is true. No IndexError:
    returns `default` if there is none (ValueError if no default was given).

    >>> first([3, 8, 9], pred=lambda n: n % 2 == 0)
    8
    >>> first([], default=None) is None
    True
    """
    it = iter(iterable) if pred is None else filter(pred, iterable)
    item = next(it, _MISSING)
    if item is _MISSING:
        if default is _MISSING:
            raise ValueError("first(): no items" if pred is None else "first(): no item matched")
        return default
    return item


def last(iterable, default=_MISSING):
    """Last item of anything you can loop over, even a generator.

    >>> last(x * x for x in range(5))
    16
    >>> last([], default=0)
    0
    """
    if isinstance(iterable, Sequence):
        if len(iterable):
            return iterable[-1]
    else:
        tail = deque(iterable, maxlen=1)
        if tail:
            return tail[0]
    if default is _MISSING:
        raise ValueError("last(): no items")
    return default


def ilen(iterable):
    """Count the items of anything, even a generator (len() cannot).
    Uses len() when it can; otherwise counts in blocks of 4096 (fast, little memory).

    >>> ilen(x for x in range(1000) if x % 3 == 0)
    334
    """
    try:
        return len(iterable)
    except TypeError:
        pass
    if _batched is not None:
        return sum(map(len, _batched(iterable, 4096)))
    it = iter(iterable)
    total = 0
    while block := list(islice(it, 4096)):
        total += len(block)
    return total


# ===========================================================================
# 3. LISTS, TUPLES AND DICTS
# ===========================================================================

# Types that flatten() never opens, checked by exact type first (fast path).
_ATOMS = frozenset({int, float, complex, bool, str, bytes, bytearray, type(None)})
_KEEP_WHOLE = (str, bytes, bytearray, Mapping)


def flatten(nested, depth=None):
    """Flatten nested lists/tuples/sets/generators into one list.
    Strings, bytes and dicts are kept whole. depth=1 opens one level only.
    It has no recursion limit, so very deep nesting works; data that
    contains itself (a cycle) raises ValueError instead of running forever.
    Speed: about as fast as a simple recursive function on normal data.

    >>> flatten([1, [2, [3, [4]]], (5, 6), "ab"])
    [1, 2, 3, 4, 5, 6, 'ab']
    >>> flatten([1, [2, [3, [4]]]], depth=1)
    [1, 2, [3, [4]]]
    """
    limit = sys.maxsize if depth is None else _int_arg(depth, "depth")
    if isinstance(nested, _KEEP_WHOLE):
        return [nested]
    out = []
    _flatten_into(nested, out, 0, limit)
    return out


_FLATTEN_RECURSION = 50     # deeper than this, flatten() switches to its own stack


def _flatten_into(items, out, level, limit):
    """The fast way for normal data: plain recursion, 50 levels at most."""
    append = out.append
    for x in items:
        kind = type(x)
        if kind in _ATOMS or level >= limit:
            append(x)
            continue
        if kind is not list and kind is not tuple:
            if isinstance(x, _KEEP_WHOLE):
                append(x)
                continue
            try:
                iter(x)
            except TypeError:       # not a container: a number, an object...
                append(x)
                continue
        if level < _FLATTEN_RECURSION:
            _flatten_into(x, out, level + 1, limit)
        else:
            _flatten_deep(x, out, limit - level - 1)


def _flatten_deep(nested, out, limit):
    """The safe way for very deep data: its own stack instead of recursion,
    so there is no recursion limit. A cycle makes the nesting grow forever,
    so the path is checked for a repeated container at depth 1000, 2000,
    4000... (cheap, because it happens so rarely)."""
    append = out.append
    stack = [iter(nested)]
    path = [nested]             # the containers being opened right now
    check_at = 1000
    while stack:
        if len(stack) > limit:  # at the depth limit: keep the rest whole
            out.extend(stack.pop())
            path.pop()
            continue
        for x in stack[-1]:
            kind = type(x)
            if kind in _ATOMS:
                append(x)
                continue
            if kind is list or kind is tuple:
                inner = iter(x)
            elif isinstance(x, _KEEP_WHOLE):
                append(x)
                continue
            else:
                try:
                    inner = iter(x)
                except TypeError:
                    append(x)
                    continue
            stack.append(inner)
            path.append(x)
            if len(path) >= check_at:
                if len(set(map(id, path))) < len(path):
                    raise ValueError("flatten(): the data contains itself (a cycle)")
                check_at *= 2
            break
        else:
            stack.pop()
            path.pop()


_LIST_TAG = object()    # marks a list, so [1, 2] and (1, 2) stay different


def _hashable(obj):
    """A hashable stand-in for obj. Two stand-ins are equal when the values are
    equal (==), as in Python: [1, 2] and (1, 2) stay different, while {1} and
    frozenset({1}), or b"a" and bytearray(b"a"), match. Used by unique() and
    memoize()."""
    try:
        hash(obj)
    except TypeError:
        pass
    else:
        return obj
    if isinstance(obj, list):
        return (_LIST_TAG, tuple(map(_hashable, obj)))
    if isinstance(obj, tuple):
        return tuple(map(_hashable, obj))
    if isinstance(obj, Mapping):          # {"a": 1} == frozendict(a=1)
        return frozendict({k: _hashable(v) for k, v in obj.items()})
    if isinstance(obj, (set, frozenset)):
        return frozenset(obj)
    if isinstance(obj, bytearray):
        return bytes(obj)
    raise TypeError(f"cannot compare {type(obj).__name__} values for duplicates")


def unique(iterable, key=None):
    """Remove duplicates but KEEP the order (set() loses the order).
    Works with unhashable items like lists and dicts too.

    >>> unique([3, 1, 3, 2, 1])
    [3, 1, 2]
    >>> unique(["Apple", "apple", "Banana"], key=str.lower)
    ['Apple', 'Banana']
    >>> unique([[1, 2], [1, 2], [3]])
    [[1, 2], [3]]
    """
    items = _as_seq(iterable)
    if key is None:
        try:
            return list(dict.fromkeys(items))   # C speed for hashable items
        except TypeError:
            pass
    seen = set()
    add = seen.add
    out = []
    append = out.append
    for item in items:
        k = item if key is None else key(item)
        try:
            if k in seen:       # (a set passes this test, then fails in add)
                continue
            add(k)
        except TypeError:       # unhashable key, like a list, dict or set
            k = _hashable(k)
            if k in seen:
                continue
            add(k)
        append(item)
    return out


def group_by(iterable, key):
    """Group items into a dict of lists by key(item), in first-seen order.
    Unlike itertools.groupby the items do NOT need to be sorted first.

    >>> group_by(["apple", "bean", "avocado", "banana"], key=lambda w: w[0])
    {'a': ['apple', 'avocado'], 'b': ['bean', 'banana']}
    """
    groups = defaultdict(list)
    for item in iterable:
        groups[key(item)].append(item)
    return dict(groups)


def partition(iterable, pred):
    """Split into (items where pred is true, items where it is false) in one pass.

    >>> partition(range(6), lambda n: n % 2 == 0)
    ([0, 2, 4], [1, 3, 5])
    """
    yes, no = [], []
    for item in iterable:
        (yes if pred(item) else no).append(item)
    return yes, no


def compact(iterable, falsy=False):
    """Drop None values but KEEP 0, False and "" (filter(None, ...) drops those too).
    falsy=True drops every falsy value (None, 0, "", [], False, ...).

    >>> compact([0, None, 1, "", None, 2])
    [0, 1, '', 2]
    >>> compact([0, None, 1, "", 2], falsy=True)
    [1, 2]
    """
    return list(filter(None if falsy else _is_not_none, iterable))


def find(seq, value, default=-1, start=0):
    """Index of value in seq, or `default` (-1) when it is missing: no ValueError.

    >>> find([10, 20, 30], 20), find([10, 20, 30], 99)
    (1, -1)
    """
    index = getattr(seq, "index", None)
    if index is not None:
        try:
            return index(value, start)
        except ValueError:
            return default
    for i, item in enumerate(islice(seq, start, None), start):
        if item == value:
            return i
    return default


def find_if(iterable, pred, default=-1):
    """Index of the first item where pred(item) is true, or `default` (-1).

    >>> find_if([3, 7, 8, 10], lambda n: n % 2 == 0)
    2
    """
    return next(compress(count(), map(pred, iterable)), default)


def at(seq, index, default=None):
    """seq[index], but returns `default` instead of raising IndexError/KeyError.

    >>> at([1, 2, 3], 10, default=0), at([1, 2, 3], -1)
    (0, 3)
    """
    try:
        return seq[index]
    except LookupError:
        return default


def grid(rows, cols, fill=0):
    """A rows x cols 2-D list where every row is a NEW list.
    ([[0] * 3] * 3 is a classic bug: it is the SAME row three times.)
    If `fill` is callable (like list), it is called for every cell.

    >>> g = grid(2, 3)
    >>> g[0][0] = 9
    >>> g
    [[9, 0, 0], [0, 0, 0]]
    >>> grid(1, 2, fill=list)
    [[[], []]]
    """
    rows = _int_arg(rows, "rows")
    cols = _int_arg(cols, "cols")
    if callable(fill):
        return [[fill() for _ in range(cols)] for _ in range(rows)]
    return [[fill] * cols for _ in range(rows)]


def as_list(value):
    """Make sure you have a list: None -> [], "abc" -> ["abc"], 5 -> [5],
    (1, 2) -> [1, 2]. (list("abc") gives ['a', 'b', 'c'].)
    A list is returned as it is, not copied.

    >>> as_list("abc"), as_list(None), as_list(5), as_list((1, 2))
    (['abc'], [], [5], [1, 2])
    """
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, _KEEP_WHOLE):
        return [value]
    try:
        it = iter(value)
    except TypeError:
        return [value]
    return list(it)


def freeze(obj):
    """Deep, hashable copy: lists -> tuples, dicts -> frozendict, sets -> frozenset.
    Lets you put lists/dicts in a set, use them as dict keys, or cache them.

    >>> freeze({"b": [1, 2], "a": {3}})
    frozendict({'b': (1, 2), 'a': frozenset({3})})
    >>> len({freeze([1, [2]]), freeze([1, [2]])})
    1
    """
    kind = type(obj)
    if kind in _ATOMS and kind is not bytearray:
        return obj
    if isinstance(obj, Mapping):
        return frozendict({k: freeze(v) for k, v in obj.items()})
    if isinstance(obj, (list, tuple)):
        items = tuple(map(freeze, obj))
        if isinstance(obj, tuple) and hasattr(obj, "_fields"):     # namedtuple
            return kind(*items)
        return items
    if isinstance(obj, (set, frozenset)):
        return frozenset(map(freeze, obj))
    if isinstance(obj, bytearray):
        return bytes(obj)
    return obj


_DIGIT_RUNS = None


def natural_key(value):
    """Sort key for human order: "file2" before "file10", upper/lower case ignored.

    >>> sorted(["file10.txt", "File2.txt", "file1.txt"], key=natural_key)
    ['file1.txt', 'File2.txt', 'file10.txt']
    """
    global _DIGIT_RUNS
    if _DIGIT_RUNS is None:
        import re
        _DIGIT_RUNS = re.compile(r"(\d+)")
    text = value if isinstance(value, str) else str(value)
    parts = _DIGIT_RUNS.split(text.casefold())
    for i in range(1, len(parts), 2):      # odd places hold the digit runs
        digits = parts[i]
        if not digits.isascii():           # Devanagari, Arabic... digits
            import unicodedata              # (int() refuses runs over 4300 digits)
            digits = "".join([str(unicodedata.decimal(ch)) for ch in digits])
        digits = digits.lstrip("0")
        parts[i] = (len(digits), digits)   # compare by size, then digit by digit
    return tuple(parts), text              # text breaks ties ("01" vs "1")


def natsorted(iterable, key=None, reverse=False):
    """sorted() in human order.

    >>> natsorted(["v1.10", "v1.9", "v1.2"])
    ['v1.2', 'v1.9', 'v1.10']
    """
    if key is None:
        return sorted(iterable, key=natural_key, reverse=reverse)
    return sorted(iterable, key=lambda item: natural_key(key(item)), reverse=reverse)


if sys.version_info >= (3, 10):
    def zip_strict(*iterables):
        """zip() that raises ValueError when the inputs have different lengths
        (plain zip() silently drops the extra items).

        >>> list(zip_strict([1, 2], "ab"))
        [(1, 'a'), (2, 'b')]
        >>> list(zip_strict([1, 2, 3], "ab"))
        Traceback (most recent call last):
        ValueError: zip() argument 2 is shorter than argument 1
        """
        return zip(*iterables, strict=True)
else:
    def zip_strict(*iterables):
        """zip() that raises ValueError when the inputs have different lengths
        (plain zip() silently drops the extra items).

        >>> list(zip_strict([1, 2], "ab"))
        [(1, 'a'), (2, 'b')]
        >>> list(zip_strict([1, 2, 3], "ab"))
        Traceback (most recent call last):
        ValueError: zip() argument 2 is shorter than argument 1
        """
        return _zip_strict([iter(x) for x in iterables])

    def _zip_strict(iterators):
        if not iterators:
            return
        while True:
            items = []
            for i, it in enumerate(iterators):
                try:
                    items.append(next(it))
                except StopIteration:
                    if i:
                        others = "argument 1" if i == 1 else f"arguments 1-{i}"
                        raise ValueError(
                            f"zip() argument {i + 1} is shorter than {others}") from None
                    for j, other in enumerate(iterators[1:], 2):
                        for _ in other:
                            others = "argument 1" if j == 2 else f"arguments 1-{j - 1}"
                            raise ValueError(
                                f"zip() argument {j} is longer than {others}") from None
                    return
            yield tuple(items)


def frange(start, stop=None, step=1.0):
    """range() for decimals. Each value is start + i*step, so rounding errors
    do not pile up the way adding step again and again does
    (0.1 + 0.1 + 0.1 == 0.30000000000000004). Like range(), stop is left out.

    >>> frange(0, 1, 0.25)
    [0.0, 0.25, 0.5, 0.75]
    >>> frange(3)
    [0.0, 1.0, 2.0]
    >>> frange(1, 0, -0.5)
    [1.0, 0.5]
    """
    if stop is None:
        start, stop = 0.0, start
    start, stop, step = float(start), float(stop), float(step)
    for name, value in (("start", start), ("stop", stop), ("step", step)):
        if not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number, got {value}")
    if step == 0:
        raise ValueError("step must not be 0")
    if (start >= stop) if step > 0 else (start <= stop):
        return []                       # wrong direction, like range(5, 0)
    span = stop - start
    # how many values, roughly (fixed below). If stop - start overflows, as in
    # -1e308..1e308, divide first. max(): the division can round down to 0.
    estimate = span / step if math.isfinite(span) else stop / step - start / step
    try:
        n = max(1, math.ceil(estimate))
    except (OverflowError, ValueError):
        raise ValueError("frange() would make too many values") from None
    if n > 100_000_000:
        raise ValueError(f"frange() would make {n} values; that is too many for a list")
    # The division above can be off by one because of rounding; fix it so that
    # every value is strictly before stop, exactly like range().
    if step > 0:
        while n > 0 and start + (n - 1) * step >= stop:
            n -= 1
        while start + n * step < stop:
            n += 1
    else:
        while n > 0 and start + (n - 1) * step <= stop:
            n -= 1
        while start + n * step > stop:
            n += 1
    return [start + i * step for i in range(n)]


def deep_get(data, path, default=None, sep="."):
    """Read a value deep inside nested dicts/lists/objects without KeyError.
    path: "user.address.city", "items.0.name" (numbers index lists, -1 is the
    last item), or a list of keys like ["user", "address"].

    >>> data = {"user": {"tags": ["a", "b"]}}
    >>> deep_get(data, "user.tags.1"), deep_get(data, "user.age", default=0)
    ('b', 0)
    """
    keys = (path.split(sep) if path else []) if isinstance(path, str) else list(path)
    current = data
    for key in keys:
        if isinstance(current, Mapping):
            if key in current:
                current = current[key]
                continue
            if isinstance(key, str):               # "0" may mean the int key 0
                try:
                    number = int(key)
                except ValueError:
                    return default
                if number in current:
                    current = current[number]
                    continue
            return default
        if isinstance(current, Sequence) and not isinstance(current, (str, bytes, bytearray)):
            try:
                current = current[int(key) if isinstance(key, str) else key]
            except (ValueError, TypeError, IndexError):
                return default
            continue
        if isinstance(key, str) and not isinstance(current, (str, bytes, bytearray)):
            try:
                current = getattr(current, key)    # objects, e.g. an API response
                continue
            except AttributeError:
                return default
        return default
    return current


def deep_merge(base, *overrides):
    """Merge dicts inside dicts (settings, configs); later values win.
    Returns a NEW dict, and every dict inside it is new too, so changing the
    result never changes the inputs. (Other values, like lists, are shared,
    not copied.) Lists are replaced, not joined.

    >>> deep_merge({"db": {"host": "x", "port": 1}}, {"db": {"port": 2}})
    {'db': {'host': 'x', 'port': 2}}
    """
    result = _dict_copy(base)
    for override in overrides:
        _merge_into(result, override)
    return result


def _dict_copy(mapping):
    """A new plain dict, with a new dict for every dict inside it."""
    return {k: _dict_copy(v) if isinstance(v, Mapping) else v for k, v in mapping.items()}


def _merge_into(target, override):
    for key, value in override.items():
        old = target.get(key)
        if isinstance(old, dict) and isinstance(value, Mapping):
            _merge_into(old, value)         # old is already our own copy
        else:
            target[key] = _dict_copy(value) if isinstance(value, Mapping) else value


# ===========================================================================
# 4. BETTER MAX / MIN / ROUND, SAFE CONVERSION
# ===========================================================================

def argmax(iterable, key=None, default=_MISSING):
    """Index of the largest item (max() only gives the value).
    Ties: the first one wins, like max() and numpy.argmax.
    It lets C do the work (max() and list.index()), so it was 1.5-2.2x
    faster than a for loop that tracks the best index (measured, Python 3.8-3.15).

    >>> argmax([3, 9, 2, 9])
    1
    >>> argmax(["apple", "kiwi", "banana"], key=len)
    2
    >>> argmax([], default=-1)
    -1
    """
    seq = _as_seq(iterable)
    if not seq:
        if default is _MISSING:
            raise ValueError("argmax() got an empty sequence")
        return default
    if key is not None:
        seq = list(map(key, seq))
    return seq.index(max(seq))


def argmin(iterable, key=None, default=_MISSING):
    """Index of the smallest item (the first one if there are ties).

    >>> argmin([3, 1, 2, 1])
    1
    """
    seq = _as_seq(iterable)
    if not seq:
        if default is _MISSING:
            raise ValueError("argmin() got an empty sequence")
        return default
    if key is not None:
        seq = list(map(key, seq))
    return seq.index(min(seq))


def minmax(iterable, key=None, default=_MISSING):
    """(smallest, largest) in one call; works on generators too (they can only
    be read once). For a list it is simply min() then max(). Speed is about
    the same as a one-pass for loop: from 1.4x slower to 2x faster,
    depending on the Python version (measured, 3.8-3.15).
    An empty input gives (default, default).

    >>> minmax([4, 1, 9, 7])
    (1, 9)
    >>> minmax(x * x for x in [-3, 2])
    (4, 9)
    >>> minmax([], default=None)
    (None, None)
    """
    seq = _as_seq(iterable)
    if not seq:
        if default is _MISSING:
            raise ValueError("minmax() got an empty sequence")
        return default, default
    if key is None:
        return min(seq), max(seq)
    return min(seq, key=key), max(seq, key=key)


def _nan_pick(pick, iterable, key, default, name):
    seq = _as_seq(iterable)
    if key is None:
        try:
            result = pick(filterfalse(math.isnan, seq), default=_MISSING)
        except (TypeError, OverflowError):      # huge ints, Decimal, mixed types...
            result = pick((x for x in seq if x == x), default=_MISSING)
    else:
        # k == k is False only for NaN, so this skips items whose key is NaN
        result = pick((x for x in seq if key(x) == key(x)), key=key, default=_MISSING)
    if result is _MISSING:
        if default is _MISSING:
            raise ValueError(f"{name}() got no values that are not NaN")
        return default
    return result


def nanmax(iterable, key=None, default=_MISSING):
    """max() that skips NaN. Plain max() depends on where the NaN is:
    max([nan, 1, 3]) is nan but max([1, nan, 3]) is 3.

    >>> nanmax([float("nan"), 1, 3])
    3
    >>> nanmax([float("nan")], default=None) is None
    True
    """
    return _nan_pick(max, iterable, key, default, "nanmax")


def nanmin(iterable, key=None, default=_MISSING):
    """min() that skips NaN.

    >>> nanmin([float("nan"), 4, 2])
    2
    """
    return _nan_pick(min, iterable, key, default, "nanmin")


def top_k(iterable, k, key=None, smallest=False):
    """The k largest items as (index, value) pairs, largest first - handy for
    ML predictions ("top-5 classes"). smallest=True gives the k smallest.
    Uses heapq (C), so it does not sort the whole list. Ties: lower index first.

    >>> top_k([0.1, 0.7, 0.05, 0.15], 2)
    [(1, 0.7), (3, 0.15)]
    """
    seq = _as_seq(iterable)
    k = _int_arg(k, "k")
    if key is None:
        get = seq.__getitem__
    else:
        get = list(map(key, seq)).__getitem__
    pick = nsmallest if smallest else nlargest
    return [(i, seq[i]) for i in pick(k, range(len(seq)), key=get)]


def clamp(value, low, high):
    """Limit value to the range low..high.

    >>> clamp(15, 0, 10), clamp(-3, 0, 10), clamp(5, 0, 10)
    (10, 0, 5)
    """
    if low > high:
        raise ValueError(f"low ({low}) must not be more than high ({high})")
    if value < low:
        return low
    if value > high:
        return high
    return value


def round_half_up(x, ndigits=None):
    """School rounding: a 5 always rounds away from zero.
    round() uses "banker's rounding" (round(2.5) == 2) and rounds the hidden
    binary value (round(2.675, 2) == 2.67). This rounds the number you see.
    Like round(): no ndigits -> int; with ndigits -> same type as x.

    >>> round_half_up(2.5), round_half_up(-2.5), round_half_up(2.675, 2)
    (3, -3, 2.68)
    >>> round_half_up(1250, -2)
    1300
    """
    if isinstance(x, bool):
        x = int(x)
    if ndigits is None:
        if isinstance(x, int):
            return x
        if isinstance(x, float):
            if not math.isfinite(x):
                return round(x)         # raises the same error as round()
            size = abs(x)
            whole = math.floor(size)
            result = whole + (size - whole >= 0.5)   # size - whole is exact
            return -result if x < 0 else result
        return int(_round_decimal(x, 0))
    ndigits = operator.index(ndigits)
    if isinstance(x, int):
        return x if ndigits >= 0 else int(_round_decimal(x, ndigits))
    if isinstance(x, float) and not math.isfinite(x):
        return x
    result = _round_decimal(x, ndigits)
    import decimal
    if isinstance(x, decimal.Decimal):
        return result
    return float(result)


def _round_decimal(x, ndigits):
    from decimal import ROUND_HALF_UP, Context, Decimal
    if isinstance(x, float):
        number = Decimal(float.__repr__(x))     # the shortest form, as you see it
    elif isinstance(x, (int, Decimal)):
        number = Decimal(x)
    else:                                       # Fraction, numpy number, ...
        number = Decimal(float.__repr__(float(x)))
    if not number.is_finite():
        raise ValueError(f"cannot round {x!r}")
    places = Decimal(1).scaleb(-ndigits)        # 10 ** -ndigits
    digits = max(number.adjusted(), 0) + max(ndigits, 0) + 3
    return number.quantize(places, context=Context(prec=max(28, digits), rounding=ROUND_HALF_UP))


_TRUE_WORDS = frozenset({"1", "true", "t", "yes", "y", "on"})
_FALSE_WORDS = frozenset({"0", "false", "f", "no", "n", "off", "", "none", "null"})


def to_bool(value, default=_MISSING):
    """Turn "yes"/"no", "true"/"false", "1"/"0", "on"/"off" (any case) into a bool.
    bool("False") is True, because every non-empty string is True.

    >>> to_bool("False"), to_bool(" YES "), to_bool(0), to_bool("")
    (False, True, False, False)
    >>> to_bool("maybe", default=False)
    False
    """
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    text = value
    if isinstance(text, (bytes, bytearray)):
        text = text.decode("utf-8", "replace")
    if isinstance(text, str):
        word = text.strip().lower()
        if word in _TRUE_WORDS:
            return True
        if word in _FALSE_WORDS:
            return False
        if default is _MISSING:
            raise ValueError(f"cannot turn {value!r} into True/False")
        return default
    return bool(value)


def _to_int(value):
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        raise ValueError
    if isinstance(value, (bytes, bytearray)):
        value = value.decode()
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace("_", "")
        try:
            return int(text)
        except ValueError:
            from decimal import Decimal
            number = Decimal(text)      # "3.0", "1e3"; junk raises InvalidOperation
            if number.is_finite() and number.adjusted() <= 4300 \
                    and number == number.to_integral_value():
                return int(number)
            raise ValueError from None
    if hasattr(type(value), "__index__"):       # numpy integers
        return operator.index(value)
    if isinstance(value, numbers.Number):       # Decimal, Fraction
        whole = int(value)
        if whole == value:
            return whole
    raise ValueError


def to_int(value, default=_MISSING):
    """Forgiving int(): "42", " 42 ", "1,000", "1_000", "3.0", "1e3", 7.0 -> int.
    "3.5" and 3.5 are NOT whole numbers, so they raise ValueError (or return
    `default`) instead of silently cutting off the .5 like int(3.5) does.
    Commas are read as thousands separators (so "1,00,000" is 100000).

    >>> to_int("1,00,000"), to_int("3.0"), to_int(" -7 "), to_int(2.0)
    (100000, 3, -7, 2)
    >>> to_int("abc", default=0)
    0
    """
    try:
        return _to_int(value)
    except (TypeError, ValueError, ArithmeticError):
        if default is _MISSING:
            raise ValueError(f"cannot turn {value!r} into a whole number") from None
        return default


def to_float(value, default=_MISSING):
    """Forgiving float(): "1,234.5" -> 1234.5, b" 2.5 " -> 2.5.

    >>> to_float("1,234.5"), to_float(" 7 "), to_float("x", default=0.0)
    (1234.5, 7.0, 0.0)
    """
    original = value
    try:
        if isinstance(value, (bytes, bytearray)):
            value = value.decode()
        if isinstance(value, str):
            value = value.strip().replace(",", "")
        return float(value)
    except (TypeError, ValueError, OverflowError):
        if default is _MISSING:
            raise ValueError(f"cannot turn {original!r} into a number") from None
        return default


# ===========================================================================
# 5. DATA TYPES
# ===========================================================================

try:
    import builtins as _builtins
    frozendict = _builtins.frozendict       # built into Python 3.15+
except AttributeError:
    import reprlib as _reprlib

    class frozendict(Mapping):
        """An immutable, hashable dict. Python 3.15 has this built in; this is
        the same idea for older versions (same name, so code keeps working
        when you upgrade).

        >>> d = frozendict(a=1, b=2)
        >>> d["a"], len(d), d | {"c": 3}
        (1, 2, frozendict({'a': 1, 'b': 2, 'c': 3}))
        >>> {d: "works as a dict key"}[frozendict(b=2, a=1)]
        'works as a dict key'
        """

        __slots__ = ("_d", "_h")

        def __new__(cls, *args, **kwargs):
            if cls is frozendict and not kwargs and len(args) == 1 \
                    and type(args[0]) is frozendict:
                return args[0]
            self = object.__new__(cls)
            object.__setattr__(self, "_d", dict(*args, **kwargs))
            object.__setattr__(self, "_h", None)
            return self

        def __setattr__(self, name, value):
            raise AttributeError(f"{type(self).__name__!r} object is immutable")

        def __delattr__(self, name):
            raise AttributeError(f"{type(self).__name__!r} object is immutable")

        def __getitem__(self, key):
            return self._d[key]

        def __iter__(self):
            return iter(self._d)

        def __len__(self):
            return len(self._d)

        def __contains__(self, key):
            return key in self._d

        def __reversed__(self):
            return reversed(self._d)

        def get(self, key, default=None):
            return self._d.get(key, default)

        def keys(self):
            return self._d.keys()

        def values(self):
            return self._d.values()

        def items(self):
            return self._d.items()

        def copy(self):
            return self if type(self) is frozendict else frozendict(self._d)

        @classmethod
        def fromkeys(cls, iterable, value=None):
            return cls(dict.fromkeys(iterable, value))

        def __eq__(self, other):
            if isinstance(other, frozendict):
                return self._d == other._d
            if isinstance(other, dict):
                return self._d == other
            if isinstance(other, Mapping):
                return self._d == dict(other.items())
            return NotImplemented

        def __hash__(self):
            h = self._h
            if h is None:
                h = hash(frozenset(self._d.items()))
                object.__setattr__(self, "_h", h)
            return h

        def __or__(self, other):
            if not isinstance(other, (dict, frozendict)):
                return NotImplemented
            merged = dict(self._d)
            merged.update(other)
            return frozendict(merged)

        def __ror__(self, other):
            if not isinstance(other, dict):
                return NotImplemented
            merged = other.copy()
            merged.update(self._d)
            return merged

        @_reprlib.recursive_repr("frozendict({...})")
        def __repr__(self):
            name = type(self).__name__
            return f"{name}({self._d!r})" if self._d else f"{name}()"

        def __reduce__(self):
            return (type(self), (dict(self._d),))

        def __copy__(self):
            return self

        def __deepcopy__(self, memo):
            import copy
            return type(self)(copy.deepcopy(self._d, memo))


class SortedList:
    """A list that always stays sorted. Looking things up uses binary search
    (bisect, written in C): `in`, index() and count() take O(log n) steps
    instead of a normal list's O(n). Adding is O(n) like list.insert, which is
    fine up to about a million items.

    >>> s = SortedList([5, 1, 4])
    >>> s.add(3)
    >>> s, s[0], s[-1], 4 in s
    (SortedList([1, 3, 4, 5]), 1, 5, True)
    >>> s.between(2, 4)
    [3, 4]
    """

    __slots__ = ("_items",)

    def __init__(self, iterable=()):
        self._items = sorted(iterable)

    def add(self, value):
        """Insert value at its sorted place."""
        insort(self._items, value)

    def update(self, iterable):
        """Add many values at once (faster than add() in a loop)."""
        self._items.extend(iterable)
        self._items.sort()

    def _find(self, value):
        items = self._items
        try:
            i = bisect_left(items, value)
        except TypeError:           # cannot be compared, so it is not in here
            return -1
        return i if i < len(items) and items[i] == value else -1

    def remove(self, value):
        """Remove one copy of value; ValueError if it is missing."""
        i = self._find(value)
        if i < 0:
            raise ValueError(f"{value!r} is not in the SortedList")
        del self._items[i]

    def discard(self, value):
        """Remove one copy of value if it is there; no error if it is missing."""
        i = self._find(value)
        if i >= 0:
            del self._items[i]

    def index(self, value):
        """Position of the first copy of value; ValueError if it is missing."""
        i = self._find(value)
        if i < 0:
            raise ValueError(f"{value!r} is not in the SortedList")
        return i

    def count(self, value):
        """How many copies of value there are."""
        try:
            return bisect_right(self._items, value) - bisect_left(self._items, value)
        except TypeError:
            return 0

    def bisect_left(self, value):
        """Number of items smaller than value."""
        return bisect_left(self._items, value)

    def bisect_right(self, value):
        """Number of items smaller than or equal to value."""
        return bisect_right(self._items, value)

    def between(self, low, high):
        """All items x with low <= x <= high, as a list."""
        items = self._items
        return items[bisect_left(items, low):bisect_right(items, high)]

    def pop(self, index=-1):
        """Remove and return the item at index (default: the largest)."""
        return self._items.pop(index)

    def clear(self):
        self._items.clear()

    def copy(self):
        new = SortedList()
        new._items = self._items[:]
        return new

    def __contains__(self, value):
        return self._find(value) >= 0

    def __getitem__(self, index):
        return self._items[index]   # a slice gives a normal list

    def __delitem__(self, index):
        del self._items[index]

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def __reversed__(self):
        return reversed(self._items)

    def __eq__(self, other):
        if isinstance(other, SortedList):
            return self._items == other._items
        if isinstance(other, list):
            return self._items == other
        return NotImplemented

    __hash__ = None             # it can change, so it cannot be a dict key

    def __repr__(self):
        return f"SortedList({self._items!r})"


class TTLCache:
    """A dict-like cache whose items expire after `ttl` seconds and that keeps
    at most `maxsize` items (the least recently used one is dropped first).
    Thread-safe. ttl=None: items never expire. maxsize=None: no size limit.

    >>> cache = TTLCache(maxsize=2)
    >>> cache["a"] = 1; cache["b"] = 2; cache["c"] = 3    # "a" is dropped
    >>> list(cache), cache.get("a", "gone")
    (['b', 'c'], 'gone')
    """

    def __init__(self, maxsize=128, ttl=None, *, timer=None):
        self.maxsize = None if maxsize is None else _int_arg(maxsize, "maxsize")
        self.ttl = None if ttl is None else _seconds_arg(ttl, "ttl", allow_zero=False)
        self._data = OrderedDict()      # key -> (expires_at or None, value), LRU first
        self._expiry = OrderedDict()    # key -> expires_at, soonest first (with a ttl)
        self._lock = threading.RLock()
        self._now = timer if timer is not None else time.monotonic

    def _expire(self, now):
        """Drop expired items, soonest first; returns how many were dropped.
        Each item is dropped once, so this costs O(1) per item on average."""
        expiry, data = self._expiry, self._data
        dropped = 0
        while expiry:
            key, expires = next(iter(expiry.items()))
            if expires > now:
                break
            del expiry[key]
            del data[key]
            dropped += 1
        return dropped

    def get(self, key, default=None):
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return default
            if entry[0] is not None and self._now() >= entry[0]:
                del self._data[key]
                del self._expiry[key]
                return default
            self._data.move_to_end(key)
            return entry[1]

    def __getitem__(self, key):
        value = self.get(key, _MISSING)
        if value is _MISSING:
            raise KeyError(key)
        return value

    def __setitem__(self, key, value):
        with self._lock:
            data = self._data
            if self.ttl is None:
                data[key] = (None, value)
            else:
                now = self._now()
                self._expire(now)       # dead items must not take a fresh item's place
                expires = now + self.ttl
                data[key] = (expires, value)
                self._expiry[key] = expires
                self._expiry.move_to_end(key)
            data.move_to_end(key)
            if self.maxsize is not None:
                while len(data) > self.maxsize:
                    old_key, _ = data.popitem(last=False)
                    self._expiry.pop(old_key, None)

    def __delitem__(self, key):
        with self._lock:
            del self._data[key]
            self._expiry.pop(key, None)

    def __contains__(self, key):
        with self._lock:
            entry = self._data.get(key)
            return entry is not None and (entry[0] is None or self._now() < entry[0])

    def pop(self, key, default=_MISSING):
        with self._lock:
            value = self.get(key, _MISSING)
            if value is _MISSING:
                if default is _MISSING:
                    raise KeyError(key)
                return default
            del self._data[key]
            self._expiry.pop(key, None)
            return value

    def purge(self):
        """Delete every expired item now; returns how many were deleted."""
        with self._lock:
            return self._expire(self._now())

    def clear(self):
        with self._lock:
            self._data.clear()
            self._expiry.clear()

    def items(self):
        """A list of (key, value) for the items that have not expired."""
        with self._lock:
            self.purge()
            return [(k, v) for k, (_, v) in self._data.items()]

    def __len__(self):
        with self._lock:
            self.purge()
            return len(self._data)

    def __iter__(self):
        with self._lock:
            self.purge()
            return iter(list(self._data))

    def __repr__(self):
        return f"TTLCache(maxsize={self.maxsize}, ttl={self.ttl}, items={len(self)})"


# ===========================================================================
# 6. FUNCTION HELPERS (decorators)
# ===========================================================================

_KW_MARK = object()     # separates positional and keyword arguments in cache keys


def memoize(func=None, *, maxsize=None, ttl=None):
    """Remember a function's results (like functools.lru_cache, with 3 fixes):
      1. arguments may be lists, dicts or sets (lru_cache raises TypeError)
      2. ttl=seconds makes saved results expire (good for API/web data)
      3. works on async def functions (lru_cache saves the coroutine, so the
         second await raises RuntimeError)
    maxsize=n keeps only the n most recently used results.
    If your arguments are hashable and you need no ttl, functools.lru_cache is
    faster (it is written in C), so use that one.

    >>> @memoize
    ... def total(nums):
    ...     print("adding")
    ...     return sum(nums)
    >>> total([1, 2]), total([1, 2])
    adding
    (3, 3)
    """
    if func is None:
        return partial(memoize, maxsize=maxsize, ttl=ttl)
    if not callable(func):
        raise TypeError("memoize needs a function")
    if maxsize is None and ttl is None:
        store = {}
    else:
        store = TTLCache(maxsize=maxsize, ttl=ttl)
    lookup = store.get

    def find(args, kwargs):
        key = args if not kwargs else args + (_KW_MARK,) + tuple(sorted(kwargs.items()))
        try:
            return key, lookup(key, _MISSING)
        except TypeError:               # a list/dict/set argument
            key = _hashable(key)
            return key, lookup(key, _MISSING)

    import inspect
    if inspect.iscoroutinefunction(func):
        @wraps(func)
        async def async_cached(*args, **kwargs):
            key, value = find(args, kwargs)
            if value is _MISSING:
                value = await func(*args, **kwargs)
                store[key] = value
            return value
        wrapper = async_cached
    else:
        @wraps(func)
        def cached(*args, **kwargs):
            key, value = find(args, kwargs)
            if value is _MISSING:
                value = func(*args, **kwargs)
                store[key] = value
            return value
        wrapper = cached
    wrapper.cache = store
    wrapper.cache_clear = store.clear
    return wrapper


def retry(func=None, *, attempts=3, delay=0.5, backoff=2.0, max_delay=30.0,
          jitter=0.1, exceptions=(Exception,), on_retry=None):
    """Run a function again when it fails (network errors, API rate limits).

        @retry(attempts=5, delay=1)
        def ask_model(prompt): ...

    Waits delay, then delay*backoff, ... (never more than max_delay) between
    tries; each wait is randomly changed by up to +-jitter (10%) so many
    programs do not all retry at the same moment. Only `exceptions` are
    retried; after the last attempt the error is raised. Works on async def.
    on_retry(attempt, error, wait_seconds) runs before each wait (e.g. to log).
    """
    if func is None:
        return partial(retry, attempts=attempts, delay=delay, backoff=backoff,
                       max_delay=max_delay, jitter=jitter, exceptions=exceptions,
                       on_retry=on_retry)
    attempts = _int_arg(attempts, "attempts", 1)
    delay = _seconds_arg(delay, "delay")
    max_delay = _seconds_arg(max_delay, "max_delay")
    if isinstance(backoff, bool) or not isinstance(backoff, numbers.Real) \
            or not 1 <= backoff < math.inf:
        raise ValueError(f"backoff must be a number of at least 1, got {backoff!r}")
    if isinstance(jitter, bool) or not isinstance(jitter, numbers.Real) or not 0 <= jitter <= 1:
        raise ValueError(f"jitter must be between 0 and 1, got {jitter!r}")
    if isinstance(exceptions, type):
        exceptions = (exceptions,)
    exceptions = tuple(exceptions)
    if not exceptions or not all(isinstance(e, type) and issubclass(e, BaseException)
                                 for e in exceptions):
        raise TypeError("exceptions must be an exception class or a tuple of them")
    import random

    def pause_for(attempt):
        wait = min(delay * backoff ** (attempt - 1), max_delay)
        if jitter:
            wait *= 1 + jitter * (2 * random.random() - 1)
        return max(0.0, wait)

    import inspect
    if inspect.iscoroutinefunction(func):
        import asyncio

        @wraps(func)
        async def async_retrying(*args, **kwargs):
            for attempt in range(1, attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as error:
                    if attempt == attempts:
                        raise
                    pause = pause_for(attempt)
                    if on_retry is not None:
                        on_retry(attempt, error, pause)
                    await asyncio.sleep(pause)
        return async_retrying

    @wraps(func)
    def retrying(*args, **kwargs):
        for attempt in range(1, attempts + 1):
            try:
                return func(*args, **kwargs)
            except exceptions as error:
                if attempt == attempts:
                    raise
                pause = pause_for(attempt)
                if on_retry is not None:
                    on_retry(attempt, error, pause)
                time.sleep(pause)
    return retrying


def rate_limit(calls, period=1.0):
    """Allow at most `calls` calls in any `period` seconds; extra calls wait
    their turn. For an API limit of 15 requests per minute: @rate_limit(15, 60)
    Thread-safe, and async def functions wait with asyncio.sleep.
    """
    calls = _int_arg(calls, "calls", 1)
    period = _seconds_arg(period, "period", allow_zero=False)

    def decorator(func):
        lock = threading.Lock()
        starts = deque()        # start times of the last `calls` calls
        clock = time.monotonic

        def book_slot():        # returns how long this call must wait
            with lock:
                now = clock()
                start = now
                if len(starts) >= calls:
                    start = max(start, starts[0] + period)
                if starts and starts[-1] > start:
                    start = starts[-1]
                starts.append(start)
                if len(starts) > calls:
                    starts.popleft()
                return start - now

        import inspect
        if inspect.iscoroutinefunction(func):
            import asyncio

            @wraps(func)
            async def async_limited(*args, **kwargs):
                wait = book_slot()
                if wait > 0:
                    await asyncio.sleep(wait)
                return await func(*args, **kwargs)
            return async_limited

        @wraps(func)
        def limited(*args, **kwargs):
            wait = book_slot()
            if wait > 0:
                time.sleep(wait)
            return func(*args, **kwargs)
        return limited
    return decorator


_TRACE_DEPTH = None


def trace(func=None, *, stream=None, show_time=True):
    """Print every call of a function: arguments, result (or error) and time.
    Calls inside calls are indented, so you can watch recursion happen.

    >>> @trace(show_time=False)
    ... def fact(n):
    ...     return 1 if n <= 1 else n * fact(n - 1)
    >>> fact(3)
    -> fact(3)
      -> fact(2)
        -> fact(1)
        <- fact(1) = 1
      <- fact(2) = 2
    <- fact(3) = 6
    6
    """
    if func is None:
        return partial(trace, stream=stream, show_time=show_time)
    global _TRACE_DEPTH
    import contextvars
    import inspect
    import reprlib
    if _TRACE_DEPTH is None:
        _TRACE_DEPTH = contextvars.ContextVar("Loop_trace_depth", default=0)
    depth_var = _TRACE_DEPTH
    short = reprlib.Repr()
    short.maxstring = short.maxother = 40
    short.maxlist = short.maxtuple = short.maxset = short.maxdict = 6
    name = _func_name(func)

    def emit(text):
        out = stream if stream is not None else sys.stdout
        if out is not None:
            out.write(text + "\n")

    def took(seconds):
        return f"  [{_fmt_seconds(seconds)}]" if show_time else ""

    def start(args, kwargs):
        shown = ", ".join([short.repr(a) for a in args]
                          + [f"{k}={short.repr(v)}" for k, v in kwargs.items()])
        depth = depth_var.get()
        pad = "  " * depth
        emit(f"{pad}-> {name}({shown})")
        return pad, shown, depth_var.set(depth + 1), time.perf_counter()

    def fail(pad, error, t0):
        message = str(error)
        if len(message) > 60:
            message = message[:57] + "..."
        emit(f"{pad}<- {name} raised {type(error).__name__}: {message}"
             f"{took(time.perf_counter() - t0)}")

    if inspect.iscoroutinefunction(func):
        @wraps(func)
        async def async_traced(*args, **kwargs):
            pad, shown, token, t0 = start(args, kwargs)
            try:
                result = await func(*args, **kwargs)
            except BaseException as error:
                fail(pad, error, t0)
                raise
            finally:
                depth_var.reset(token)
            emit(f"{pad}<- {name}({shown}) = {short.repr(result)}"
                 f"{took(time.perf_counter() - t0)}")
            return result
        return async_traced

    @wraps(func)
    def traced(*args, **kwargs):
        pad, shown, token, t0 = start(args, kwargs)
        try:
            result = func(*args, **kwargs)
        except BaseException as error:
            fail(pad, error, t0)
            raise
        finally:
            depth_var.reset(token)
        emit(f"{pad}<- {name}({shown}) = {short.repr(result)}{took(time.perf_counter() - t0)}")
        return result
    return traced


_typing = None
_UnionType = getattr(types, "UnionType", None)      # int | None, Python 3.10+


def _get_typing():
    global _typing
    if _typing is None:
        import typing
        _typing = typing
    return _typing


def _resolve_hints(func):
    try:
        return _get_typing().get_type_hints(func)
    except Exception:           # a hint that names something not defined yet
        try:
            raw = dict(getattr(func, "__annotations__", None) or {})
        except Exception:
            return {}
        return {k: v for k, v in raw.items() if not isinstance(v, str)}


def _type_ok(value, hint):
    """Does value match the type hint? Unknown kinds of hints are allowed."""
    typing = _get_typing()
    if hint is typing.Any or hint is object:
        return True
    if hint is None or hint is type(None):
        return value is None
    origin = typing.get_origin(hint)
    if origin is None:
        if isinstance(hint, type):
            if hint is float:           # PEP 484: an int is fine where a float is expected
                return isinstance(value, (int, float))
            if hint is complex:
                return isinstance(value, (int, float, complex))
            try:
                return isinstance(value, hint)
            except TypeError:           # e.g. TypedDict, Protocol
                return True
        if isinstance(hint, typing.TypeVar):
            if hint.__bound__ is not None:
                return _type_ok(value, hint.__bound__)
            if hint.__constraints__:
                return any(_type_ok(value, c) for c in hint.__constraints__)
            return True
        supertype = getattr(hint, "__supertype__", None)   # typing.NewType
        if supertype is not None:
            return _type_ok(value, supertype)
        return True
    args = typing.get_args(hint)
    if origin is typing.Union or (_UnionType is not None and origin is _UnionType):
        return any(_type_ok(value, a) for a in args)
    if origin is typing.Literal:
        return any(value == a and type(value) is type(a) for a in args)
    if origin is type:
        if not isinstance(value, type):
            return False
        target = args[0] if args else typing.Any
        return target is typing.Any or not isinstance(target, type) or issubclass(value, target)
    if origin is _AbcCallable:
        return callable(value)
    if not isinstance(origin, type):
        return True
    try:
        if not isinstance(value, origin):
            return False
    except TypeError:
        return True
    if not args:
        return True
    if origin in (list, set, frozenset, deque):
        return all(_type_ok(v, args[0]) for v in value)
    if origin is tuple:
        if len(args) == 2 and args[1] is Ellipsis:
            return all(_type_ok(v, args[0]) for v in value)
        return len(value) == len(args) and all(_type_ok(v, a) for v, a in zip(value, args))
    if issubclass(origin, dict) and len(args) == 2:
        return all(_type_ok(k, args[0]) and _type_ok(v, args[1]) for k, v in value.items())
    return True                 # Iterable[...], Iterator[...]: not opened (that would use them up)


def _hint_name(hint):
    if isinstance(hint, type):
        return hint.__name__
    return repr(hint).replace("typing.", "")


def _check_type(value, hint, func_name, what):
    if not _type_ok(value, hint):
        shown = repr(value)
        if len(shown) > 40:
            shown = shown[:37] + "..."
        raise TypeError(f"{func_name}(): {what} must be {_hint_name(hint)}, "
                        f"not {type(value).__name__} ({shown})")


def enforce_types(func):
    """Check, every time the function runs, that the arguments and the return
    value match its type hints. Python itself never checks hints.

    >>> @enforce_types
    ... def area(width: float, height: float) -> float:
    ...     return width * height
    >>> area(2, 3.5)
    7.0
    >>> area("2", 3)
    Traceback (most recent call last):
    TypeError: area(): argument 'width' must be float, not str ('2')

    Understands classes, Optional / Union / X | None, Literal, Any, list[int],
    dict[str, int], tuple[int, ...], set[...], Callable and type[...]; every
    item of a list/dict/set/tuple argument is checked. It costs a few
    microseconds per call, so use it while learning and debugging
    (for bigger projects, pydantic's validate_call does the same job).
    """
    import inspect
    signature = inspect.signature(func)
    params = signature.parameters
    name = _func_name(func)
    hints_box = []              # filled on the first call, so later names resolve

    def check_args(args, kwargs):
        if not hints_box:
            hints_box.append(_resolve_hints(func))
        hints = hints_box[0]
        if not hints:
            return hints
        bound = signature.bind(*args, **kwargs)
        for pname, value in bound.arguments.items():
            hint = hints.get(pname, _MISSING)
            if hint is _MISSING:
                continue
            kind = params[pname].kind
            if kind is inspect.Parameter.VAR_POSITIONAL:
                for i, item in enumerate(value):
                    _check_type(item, hint, name, f"argument '*{pname}' item {i}")
            elif kind is inspect.Parameter.VAR_KEYWORD:
                for key, item in value.items():
                    _check_type(item, hint, name, f"argument '{key}'")
            else:
                _check_type(value, hint, name, f"argument '{pname}'")
        return hints

    if inspect.iscoroutinefunction(func):
        @wraps(func)
        async def async_checked(*args, **kwargs):
            hints = check_args(args, kwargs)
            result = await func(*args, **kwargs)
            if "return" in hints:
                _check_type(result, hints["return"], name, "return value")
            return result
        return async_checked

    @wraps(func)
    def checked(*args, **kwargs):
        hints = check_args(args, kwargs)
        result = func(*args, **kwargs)
        if "return" in hints:
            _check_type(result, hints["return"], name, "return value")
        return result
    return checked


def _call_catching(func, item):
    try:
        return func(item)
    except Exception as error:
        return error


def pmap(func, iterable, *, workers=8, return_exceptions=False):
    """Run func on many items at the same time with threads; keeps the order.
    Best for work that WAITS (API calls, downloads, reading files): 20 calls
    of 0.5 s each take about 20 * 0.5 / workers seconds instead of 10 s.
    For number-crunching Python code threads do not help on normal CPython
    (the GIL), except on the free-threaded builds (python3.13t / 3.14t).
    return_exceptions=True puts each error object in the result list instead
    of stopping at the first error.

    >>> pmap(str.upper, ["a", "b", "c"])
    ['A', 'B', 'C']
    """
    from concurrent.futures import ThreadPoolExecutor
    workers = _int_arg(workers, "workers", 1)
    items = list(iterable)
    if not items:
        return []
    call = partial(_call_catching, func) if return_exceptions else func
    with ThreadPoolExecutor(max_workers=min(workers, len(items))) as pool:
        futures = [pool.submit(call, item) for item in items]
        try:
            return [future.result() for future in futures]
        except BaseException:
            for future in futures:
                future.cancel()
            raise


async def amap(func, iterable, *, limit=8, return_exceptions=False):
    """Async pmap: results = await amap(fetch, urls, limit=5).
    Runs at most `limit` calls at once (so you stay under API limits) and
    keeps the results in order. If one call fails, the others are cancelled
    (unless return_exceptions=True).

    >>> import asyncio
    >>> async def double(n):
    ...     await asyncio.sleep(0)
    ...     return n * 2
    >>> asyncio.run(amap(double, [1, 2, 3]))
    [2, 4, 6]
    """
    import asyncio
    limit = _int_arg(limit, "limit", 1)
    items = list(iterable)
    gate = asyncio.Semaphore(limit)

    async def run(item):
        async with gate:
            return await func(item)

    tasks = [asyncio.ensure_future(run(item)) for item in items]
    try:
        return list(await asyncio.gather(*tasks, return_exceptions=return_exceptions))
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


# ===========================================================================
# 7. AI / ML HELPERS AND FILES
# ===========================================================================

def _positive(value, name):
    if isinstance(value, bool) or not isinstance(value, numbers.Real) \
            or not 0 < value < math.inf:
        raise ValueError(f"{name} must be a number more than 0, got {value!r}")
    return float(value)


def softmax(values, temperature=1.0):
    """Turn scores (logits) into probabilities that add up to 1.
    Safe with big numbers: it subtracts the largest score first, so
    softmax([1000, 1001]) works (math.exp(1000) alone raises OverflowError).
    temperature < 1 makes the top choice more certain, > 1 makes it flatter.

    >>> [round(p, 4) for p in softmax([1.0, 2.0, 3.0])]
    [0.09, 0.2447, 0.6652]
    >>> softmax([1000, 1001])
    [0.2689414213699951, 0.7310585786300049]
    """
    xs = _as_seq(values)
    if not xs:
        return []
    temperature = _positive(temperature, "temperature")
    top = max(xs)
    if top == math.inf:             # infinite scores share all the probability
        n = sum(1 for x in xs if x == math.inf)
        return [1.0 / n if x == math.inf else 0.0 for x in xs]
    shifted = map(operator.sub, xs, _repeat(top))
    if temperature != 1.0:
        shifted = map(operator.truediv, shifted, _repeat(temperature))
    exps = list(map(math.exp, shifted))
    total = math.fsum(exps)
    return list(map(operator.truediv, exps, _repeat(total)))


def sigmoid(x):
    """1 / (1 + e**-x) without OverflowError for big negative x
    (the plain formula crashes at x = -1000 because math.exp(1000) overflows).

    >>> sigmoid(0), sigmoid(-1000), sigmoid(1000)
    (0.5, 0.0, 1.0)
    """
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    z = math.exp(x)
    return z / (1.0 + z)


def logsumexp(values):
    """log(exp(x1) + exp(x2) + ...) without overflow (log-probabilities in ML).
    An empty input gives -inf (the log of 0).

    >>> logsumexp([1000, 1000])
    1000.6931471805599
    """
    xs = _as_seq(values)
    if not xs:
        return -math.inf
    top = max(xs)
    if math.isinf(top):
        return float(top)
    return top + math.log(math.fsum(map(math.exp, map(operator.sub, xs, _repeat(top)))))


def dot(a, b):
    """Dot product: a[0]*b[0] + a[1]*b[1] + ...  Raises ValueError if the lengths
    differ (sum(x * y for x, y in zip(a, b)) silently ignores the extras).
    Uses math.sumprod (C, extra precision) on Python 3.12+.

    >>> dot([1, 2, 3], [4, 5, 6])
    32
    """
    a = _as_seq(a)
    b = _as_seq(b)
    if len(a) != len(b):
        raise ValueError(f"dot(): the vectors have different lengths ({len(a)} and {len(b)})")
    if _sumprod is not None:
        return _sumprod(a, b)
    return sum(map(operator.mul, a, b))


def norm(vector):
    """Length (L2 norm) of a vector, sqrt(x1**2 + x2**2 + ...), with no overflow.

    >>> norm([3, 4])
    5.0
    """
    return math.hypot(*vector)


def cosine_similarity(a, b):
    """How much two vectors point the same way, from -1 to 1 (1 = same way).
    Used to compare text embeddings in search / RAG. 0.0 if either is all zeros.

    >>> cosine_similarity([1, 0], [1, 0]), cosine_similarity([1, 0], [0, 1])
    (1.0, 0.0)
    """
    a = _as_seq(a)
    b = _as_seq(b)
    product = dot(a, b)
    size_a, size_b = norm(a), norm(b)
    if size_a == 0 or size_b == 0:
        return 0.0
    return max(-1.0, min(1.0, product / size_a / size_b))


def normalize(vector):
    """Scale a vector to length 1 (L2). An all-zero vector comes back as zeros.

    >>> normalize([3, 4])
    [0.6, 0.8]
    """
    v = _as_seq(vector)
    size = norm(v)
    if size == 0:
        return [0.0] * len(v)
    return list(map(operator.truediv, v, _repeat(size)))


def standardize(values):
    """z-scores: (x - mean) / std, so the result has mean 0 and std 1
    (population std, like scikit-learn's StandardScaler). Constant data -> zeros.

    >>> standardize([2, 4, 4, 4, 5, 5, 7, 9])
    [-1.5, -0.5, -0.5, -0.5, 0.0, 0.0, 1.0, 2.0]
    """
    xs = _as_seq(values)
    n = len(xs)
    if n == 0:
        return []
    if not all(map(math.isfinite, xs)):
        raise ValueError("standardize() needs finite numbers (no inf or nan)")
    if min(xs) == max(xs):      # constant data. (Checked exactly: the mean of
        return [0.0] * n        # [0.1, 0.1, 0.1] rounds to 0.10000000000000002)
    biggest = max(map(abs, xs))
    # z-scores do not change when every value is scaled, so scale by a power
    # of 2 (exact) to stop x*x overflowing for 1e200 or underflowing for 1e-200
    shift = -math.frexp(biggest)[1]
    xs = [math.ldexp(x, shift) for x in xs]
    mean = math.fsum(xs) / n
    diffs = list(map(operator.sub, xs, _repeat(mean)))
    std = math.sqrt(math.fsum(map(operator.mul, diffs, diffs)) / n)
    if std == 0:
        return [0.0] * n
    return list(map(operator.truediv, diffs, _repeat(std)))


def minmax_scale(values, low=0.0, high=1.0):
    """Rescale numbers to the range low..high (default 0..1).
    Constant data comes back as all `low`.

    >>> minmax_scale([10, 15, 20])
    [0.0, 0.5, 1.0]
    """
    xs = _as_seq(values)
    if not xs:
        return []
    if low > high:
        raise ValueError(f"low ({low}) must not be more than high ({high})")
    if not all(map(math.isfinite, xs)):
        raise ValueError("minmax_scale() needs finite numbers (no inf or nan)")
    smallest, largest = min(xs), max(xs)
    span = largest - smallest
    if span == 0:
        return [float(low)] * len(xs)
    if math.isinf(span):        # like -1e308..1e308: halve everything (exact)
        xs = [x / 2 for x in xs]
        smallest, span = smallest / 2, largest / 2 - smallest / 2
    width = high - low
    return [low + (x - smallest) / span * width for x in xs]


def one_hot(index, size):
    """A list of `size` zeros with a 1 at `index`.

    >>> one_hot(2, 4)
    [0, 0, 1, 0]
    """
    size = _int_arg(size, "size", 1)
    index = _int_arg(index, "index")
    if index >= size:
        raise ValueError(f"index must be less than size ({size}), got {index}")
    vector = [0] * size
    vector[index] = 1
    return vector


def train_test_split(*arrays, test_size=0.2, seed=None, shuffle=True):
    """Split data into train and test parts (same idea as scikit-learn's).

        X_train, X_test, y_train, y_test = train_test_split(X, y, seed=42)

    test_size: a fraction (0.2 = 20%, rounded up) or a whole number of items.
    seed: the same seed gives the same split every run.
    shuffle=False keeps the order: the LAST items become the test part.

    >>> train_test_split([1, 2, 3, 4, 5], test_size=2, shuffle=False)
    [[1, 2, 3], [4, 5]]
    """
    if not arrays:
        raise TypeError("train_test_split() needs at least one list")
    lengths = {len(a) for a in arrays}
    if len(lengths) != 1:
        raise ValueError(f"all inputs must have the same length, got {sorted(lengths)}")
    n = lengths.pop()
    if isinstance(test_size, float):
        if not 0 < test_size < 1:
            raise ValueError(f"a fractional test_size must be between 0 and 1, got {test_size}")
        n_test = math.ceil(test_size * n)
    else:
        n_test = _int_arg(test_size, "test_size", 1)
    if not 0 < n_test < n:
        raise ValueError(f"cannot take {n_test} test items from {n} items "
                         f"(train and test must both get at least 1)")
    order = list(range(n))
    if shuffle:
        import random
        random.Random(seed).shuffle(order)
    train_ids, test_ids = order[:n - n_test], order[n - n_test:]
    result = []
    for data in arrays:
        result.append([data[i] for i in train_ids])
        result.append([data[i] for i in test_ids])
    return result


def seed_everything(seed=42):
    """Make random results repeatable: seeds Python's random module, plus numpy,
    torch and tensorflow if you have ALREADY imported them. Call it once at the
    start. (It also sets PYTHONHASHSEED, which only affects new Python processes.)
    Returns the seed.
    """
    import os
    import random
    seed = _int_arg(seed, "seed")
    random.seed(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)
    np = sys.modules.get("numpy")
    if np is not None:
        np.random.seed(seed % 2**32)        # numpy only accepts 0 .. 2**32 - 1
    torch = sys.modules.get("torch")
    if torch is not None:
        torch.manual_seed(seed)
    tf = sys.modules.get("tensorflow")
    if tf is not None:
        tf.random.set_seed(seed)
    return seed


def chunk_text(text, size=1000, overlap=None):
    """Split long text into overlapping pieces (for RAG, embeddings, LLM limits).
    It tries to cut at a paragraph, line, sentence or space instead of in the
    middle of a word. Neighbouring pieces share `overlap` characters so an
    idea is not cut in half. Default overlap: 20% of size, at most 200.

    >>> chunk_text("one two three four five six", size=10, overlap=0)
    ['one two ', 'three ', 'four five ', 'six']
    """
    if not isinstance(text, str):
        raise TypeError(f"text must be a str, not {type(text).__name__}")
    size = _int_arg(size, "size", 1)
    overlap = min(200, size // 5) if overlap is None else _int_arg(overlap, "overlap")
    if overlap >= size:
        raise ValueError(f"overlap ({overlap}) must be smaller than size ({size})")
    n = len(text)
    if n <= size:
        return [text] if text else []
    pieces = []
    start = 0
    while True:
        end = start + size
        if end >= n:
            pieces.append(text[start:])
            return pieces
        lowest = start + max(overlap + 1, size // 2)    # always move forward
        cut = end
        for separator in ("\n\n", "\n", ". ", " "):
            found = text.rfind(separator, lowest, end)
            if found != -1:
                cut = found + len(separator)
                break
        pieces.append(text[start:cut])
        start = cut - overlap


def extract_json(text, default=_MISSING):
    """Find and parse the JSON inside an LLM reply, such as
    'Sure! ```json {"name": "Asha"} ``` Hope it helps.'
    Tries the whole text, then ```json blocks, then the first {...} or [...]
    that is valid JSON. Returns `default` (or raises ValueError) if none.
    Speed: fine for normal replies. Text with thousands of nested, unclosed
    brackets is slower (each one is tried as a start), and after a very
    deep [[[[... it stops looking and returns `default`.

    >>> extract_json('Sure! Here it is: {"name": "Asha", "age": 21} Thanks')
    {'name': 'Asha', 'age': 21}
    >>> extract_json("no json here", default=None) is None
    True
    """
    import json
    import re
    if isinstance(text, (bytes, bytearray)):
        text = text.decode("utf-8", "replace")
    if not isinstance(text, str):
        raise TypeError(f"text must be a str, not {type(text).__name__}")
    try:
        return json.loads(text.strip())
    except (ValueError, RecursionError):   # (very deep [[[[...)
        pass
    for block in re.findall(r"```[ \t]*(?:json|JSON)?[ \t]*\r?\n?(.*?)```", text, flags=re.S):
        try:
            return json.loads(block.strip())
        except (ValueError, RecursionError):    # RecursionError: very deep [[[[
            continue
    decoder = json.JSONDecoder()
    # only try a { or [ that can start valid JSON: { then " or }, [ then a value
    starts = r'\{(?=[ \t\n\r]*["}])|\[(?=[ \t\n\r]*[\[\]{"\-0-9tfnNI])'
    for match in re.finditer(starts, text):
        try:
            return decoder.raw_decode(text, match.start())[0]
        except ValueError:
            continue
        except RecursionError:  # thousands of [[[[: every later start in them
            break               # fails the same slow way, so stop here
    if default is _MISSING:
        raise ValueError("no valid JSON found in the text")
    return default


def _json_default(obj):
    """Teach json.dumps() the common types it does not know."""
    if isinstance(obj, (set, frozenset)):
        items = list(obj)
        try:
            items.sort()
        except TypeError:
            pass
        return items
    if isinstance(obj, Mapping):
        return dict(obj)
    if hasattr(obj, "model_dump"):          # pydantic v2 models
        return obj.model_dump()
    if hasattr(obj, "tolist"):              # numpy arrays and numbers, array.array
        return obj.tolist()
    import base64
    import dataclasses
    import datetime
    import decimal
    import enum
    import fractions
    import os
    import uuid
    if isinstance(obj, (datetime.date, datetime.time)):
        return obj.isoformat()
    if isinstance(obj, datetime.timedelta):
        return obj.total_seconds()
    if isinstance(obj, decimal.Decimal):
        return str(obj)                     # a string keeps every digit
    if isinstance(obj, fractions.Fraction):
        return float(obj)
    if isinstance(obj, enum.Enum):
        return obj.value
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, os.PathLike):
        return os.fspath(obj)
    if isinstance(obj, (bytes, bytearray)):
        return base64.b64encode(obj).decode("ascii")
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def to_json(obj, indent=None, **kwargs):
    """json.dumps() that also handles sets, dates, Decimal, dataclasses, Enum,
    Path, bytes (as base64), numpy arrays and pydantic models, and keeps
    Kannada / Hindi / emoji readable instead of \\u0c95-style escapes.

    >>> to_json({"tags": {"b", "a"}, "city": "ಮೈಸೂರು"})
    '{"tags": ["a", "b"], "city": "ಮೈಸೂರು"}'
    """
    import json
    kwargs.setdefault("ensure_ascii", False)
    kwargs.setdefault("default", _json_default)
    return json.dumps(obj, indent=indent, **kwargs)


def read_text(path, encoding="utf-8-sig"):
    """Read a whole text file as UTF-8, dropping the invisible BOM that some
    Windows programs put at the start. (On Python 3.14 and older, open()
    without encoding= uses the Windows code page and can fail on Kannada,
    Hindi or emoji text.)"""
    with open(path, encoding=encoding) as f:
        return f.read()


def write_text(path, text, encoding="utf-8", atomic=True):
    """Write text to a file. With atomic=True (the default) it writes a
    temporary file first and then swaps it in one step, so a crash or Ctrl+C
    never leaves a half-written file behind."""
    if not isinstance(text, str):
        raise TypeError(f"text must be a str, not {type(text).__name__}")
    if not atomic:
        with open(path, "w", encoding=encoding) as f:
            f.write(text)
        return
    import os
    import shutil
    path = os.fspath(path)
    temp = f"{path}.{os.getpid()}.{os.urandom(4).hex()}.tmp"
    try:
        with open(temp, "x", encoding=encoding) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(path):
            shutil.copymode(path, temp)     # keep the old file's permissions
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def read_json(path):
    """Load a .json file (UTF-8, BOM-safe)."""
    import json
    return json.loads(read_text(path))


def write_json(path, data, indent=2, atomic=True):
    """Save data as a readable .json file (sets, dates etc. handled by to_json)."""
    write_text(path, to_json(data, indent=indent) + "\n", atomic=atomic)


def read_jsonl(path):
    """Read a .jsonl file: one JSON value per line, the usual format for ML
    datasets and LLM fine-tuning. Blank lines are skipped; a bad line raises
    ValueError that names its line number."""
    import json
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for number, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError as error:
                raise ValueError(f"{path}: line {number} is not valid JSON ({error})") from None
    return rows


def write_jsonl(path, rows, append=False):
    """Write rows (usually dicts) to a .jsonl file, one per line.
    append=True adds them to the end of the file instead of replacing it."""
    text = "".join(to_json(row) + "\n" for row in rows)
    if append:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)
    else:
        write_text(path, text)


# ===========================================================================
# SPEED CHECK:  python Loop.py
# ===========================================================================

def _speed_check():
    import os
    import random
    rnd = random.Random(0)
    floats = [rnd.random() for _ in range(100_000)]
    ints = [rnd.randrange(1000) for _ in range(100_000)]
    nested = [ints[i:i + 10] for i in range(0, len(ints), 10)]
    lines = [f"line {i}" for i in range(100_000)]
    print(f"Loop.py speed check, Python {sys.version.split()[0]}, 100,000 items\n")

    def loop_argmax(seq):
        best_i, best = 0, seq[0]
        for i, v in enumerate(seq):
            if v > best:
                best_i, best = i, v
        return best_i

    def loop_minmax(seq):
        low = high = seq[0]
        for v in seq:
            if v < low:
                low = v
            elif v > high:
                high = v
        return low, high

    def loop_unique(seq):
        seen, out = set(), []
        for x in seq:
            if x not in seen:
                seen.add(x)
                out.append(x)
        return out

    def loop_flatten(seq):
        out = []
        for x in seq:
            if isinstance(x, list):
                out.extend(loop_flatten(x))
            else:
                out.append(x)
        return out

    def print_loop(rows, sink):
        for row in rows:
            print(row, file=sink)

    def show_lines(rows, sink):
        show(lines=rows, stream=sink)

    print("argmax:")
    bench(("argmax()", argmax), ("for loop", loop_argmax), args=(floats,), repeat=3)
    print("\nmin and max together:")
    bench(("minmax()", minmax), ("one for loop", loop_minmax), args=(floats,), repeat=3)
    print("\nremove duplicates, keep order:")
    bench(("unique()", unique), ("for loop + set", loop_unique), args=(ints,), repeat=3)
    print("\nflatten:")
    bench(("flatten()", flatten), ("recursive function", loop_flatten), args=(nested,), repeat=3)
    print("\ncount items of a generator:")
    bench(("ilen()", lambda: ilen(x for x in ints)),
          ("sum(1 for ...)", lambda: sum(1 for _ in (x for x in ints))), repeat=3)
    print("\ndot product:")
    bench(("dot()", dot), ("sum(x*y for x, y in zip(a, b))",
                           lambda a, b: sum(x * y for x, y in zip(a, b))),
          args=(floats, floats), repeat=3)
    print("\nprint 100,000 lines (to a file):")
    with open(os.devnull, "w") as sink:     # a real file, like your output usually is
        bench(("show(lines=...)", show_lines), ("print() loop", print_loop),
              args=(lines, sink), repeat=3)


if __name__ == "__main__":
    _speed_check()
