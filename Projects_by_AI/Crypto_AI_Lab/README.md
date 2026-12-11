# Crypto & AI Lab

A tkinter app (works in **Pydroid 3** on Android and on desktop) to encrypt messages, decrypt them, and test which ciphers an AI can crack.

## Tabs

| Tab | What it does |
|---|---|
| **Encrypt** | 8 ciphers: Fernet (AES), Password (AES with PBKDF2), Caesar, Vigenère, Atbash, Morse, Base64, Hex. Live output, an "AI crack difficulty" meter, and buttons that copy an AI prompt with or without the key. |
| **Decrypt** | *Auto* mode tries every method and ranks the results with a small English language model. Clear errors for a wrong key or password. |
| **Analyze** | Letter-frequency chart against English, entropy, and index of coincidence: the features a codebreaker (or an ML model) looks at. |

## How the cracker works

Each character gets an English probability (e = 12.7%, z = 0.07%, space, punctuation). A candidate's score is its average log-probability plus a bonus for common words. That is a **unigram language model**. The highest score wins. Short texts (2–3 letters) are reported as *ambiguous*, because "hi" and "no" are both valid Caesar readings of the same ciphertext.

## Run it

```bash
pip install cryptography      # only needed for Fernet and Password modes
python Encryption.py
python test_encryption.py     # 14 tests, no window opens
```

In Pydroid 3: install `cryptography` from the Pip menu, open `Encryption.py`, press Run.

## Bugs fixed from the first version

1. Typed text was lost when switching tabs (the tabs were destroyed and rebuilt).
2. Multi-line Base64 could not be decoded (`isprintable()` is False for `\n`).
3. A wrong Fernet key showed 25 lines of Caesar garbage instead of an error.
4. Short Caesar text was misread as Base64 (`'ayll'` decoded to `'k)e'` instead of `'tree'`).
5. The "AI prompt" copied UI text ("Drag slider below!") into the key line.
6. Output went stale after a paste that did not come from the keyboard (only `<KeyRelease>` was watched).
