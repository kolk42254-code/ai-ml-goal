# ai-ml-goal

My journey learning **Python, AI and Machine Learning**: practice programs, small projects, and a log of every mistake I make and how I fixed it.

## What's inside

| File / folder | What it is |
|---|---|
| [mistakes.md](mistakes.md) | My mistakes log: fix rules I read before every test, and every mistake with its fix |
| [p68_practice.py](p68_practice.py) | OOP practice: a `Bot` class (lap times, total, best lap) and a bank account class (deposit, withdraw, history) |
| [todo.py](todo.py) | OOP practice: a `TodoList` class (add, mark done, show) |
| [shop-bot](shop-bot) | **Sweet Crumbs**, an AI shop website: customers order with a cart or by chatting with a Gemini AI assistant, and the owner manages orders on a password-protected page |
| [Projects_by_AI](Projects_by_AI) | Projects made with AI tools (see below) |

### Projects_by_AI

| Folder | What it is |
|---|---|
| [Crypto_AI_Lab](Projects_by_AI/Crypto_AI_Lab) | Crypto & AI Lab (`Encryption.py`): a tkinter app that encrypts with 8 ciphers, auto-cracks them with a small English language model, and charts letter frequencies (runs in Pydroid) |
| [Eye_animation](Projects_by_AI/Eye_animation) | Eye animations with a menu (`Eye_animation.py`): eye with heart, eye blinking, and eye-to-space ASCII art |
| [wizard-chess-3d](Projects_by_AI/wizard-chess-3d) | Wizard Chess 3D: a 3D chess game in the browser with a computer opponent (made in Google AI Studio) |
| [shop-bot-old](Projects_by_AI/shop-bot-old) | An older version of the shop bot, kept for reference |

## How to run

You need Python 3.

```bash
python todo.py
python p68_practice.py
```

Eye animations (they need numpy and Pillow):

```bash
pip install numpy pillow
python Projects_by_AI/Eye_animation/Eye_animation.py
```

Crypto & AI Lab (needs `cryptography` for the AES modes):

```bash
pip install cryptography
python Projects_by_AI/Crypto_AI_Lab/Encryption.py
```

Shop website: follow [shop-bot/README.md](shop-bot/README.md).

Wizard Chess 3D: follow [its README](Projects_by_AI/wizard-chess-3d/README.md) (it needs Node.js).
