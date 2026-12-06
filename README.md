# ai-ml-goal

My journey learning **Python, AI and Machine Learning**: practice programs, small projects, and a log of every mistake I make and how I fixed it.

## What's inside

| File / folder | What it is |
|---|---|
| [mistakes.md](mistakes.md) | My mistakes log: fix rules I read before every test, and every mistake with its fix |
| [p68_practice.py](p68_practice.py) | OOP practice: a `Bot` class (lap times, total, best lap) and a bank account class (deposit, withdraw, history) |
| [todo.py](todo.py) | OOP practice: a `TodoList` class (add, mark done, show) |
| [Loop.py](Loop.py) | My helper library: fixed loop helpers plus better max/min, list/dict tools, data types (`frozendict`, `SortedList`, `TTLCache`), decorators (`memoize`, `retry`) and AI/ML helpers. Works on Python 3.8 to 3.15 |
| [test_loop.py](test_loop.py) | The tests for Loop.py (normal and edge cases, plus every example in its docstrings) |
| [shop-bot](shop-bot) | **Sweet Crumbs**, an AI shop website: customers order with a cart or by chatting with a Gemini AI assistant, and the owner manages orders on a password-protected page |
| [Projects_by_AI](Projects_by_AI) | Projects made with AI tools (see below) |

### Projects_by_AI

| Folder | What it is |
|---|---|
| [Eye_animation](Projects_by_AI/Eye_animation) | Eye animations with a menu (`Eye_animation.py`): eye with heart, eye blinking, and eye-to-space ASCII art |
| [wizard-chess-3d](Projects_by_AI/wizard-chess-3d) | Wizard Chess 3D: a 3D chess game in the browser with a computer opponent (made in Google AI Studio) |
| [shop-bot-old](Projects_by_AI/shop-bot-old) | An older version of the shop bot, kept for reference |

## How to run

You need Python 3.

```bash
python todo.py
python p68_practice.py
```

Loop.py (no installs needed):

```bash
python Loop.py                    # speed check on your computer
python -m unittest test_loop -v   # run all the tests
```

Eye animations (they need numpy and Pillow):

```bash
pip install numpy pillow
python Projects_by_AI/Eye_animation/Eye_animation.py
```

Shop website: follow [shop-bot/README.md](shop-bot/README.md).

Wizard Chess 3D: follow [its README](Projects_by_AI/wizard-chess-3d/README.md) (it needs Node.js).
