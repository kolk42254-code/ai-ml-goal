# Crypto & AI Lab

A tkinter app (works in **Pydroid 3** on Android and on desktop) to encrypt messages, decrypt them, and test which ciphers an AI can crack.

## Tabs

| Tab | What it does |
|---|---|
| **Encrypt** | 8 ciphers: Fernet (AES), Password (AES with PBKDF2), Caesar, Vigenère, Atbash, Morse, Base64, Hex. Live output, an "AI crack difficulty" meter, and buttons that copy an AI prompt with or without the key. |
| **Decrypt** | *Auto* mode tries every method and ranks the results with a small English language model. Your saved keys are tried automatically. Clear errors for a wrong key or password. |
| **Analyze** | Letter-frequency chart against English, entropy, and index of coincidence: the features a codebreaker (or an ML model) looks at. |

## Your Fernet key

- The key is saved in a file named `.crypto_ai_lab_key` in your home folder, so it stays the same next time you open the app. The app shows the file's full path under the key. On Android, a path that starts with `/data/` is private to Pydroid; a path in `/storage/` or `/sdcard/` can be read by other apps that have storage permission.
- **Anyone who has your key can read your Fernet messages.** Share it only with the person who must read them.
- **New key** needs a second tap. Your old key stays saved, so old messages still open.
- When a friend's key opens a message, that key is saved too (up to 8 keys).

## Pasting a key: what the app repairs for you

The key is 44 characters long and ends with `=`. Copying on a phone often breaks it. The app fixes these cases by itself:

- the `=` at the end is missing;
- spaces, line breaks or invisible characters got in;
- extra text around it, like `Fernet key: ...`, or a whole AI prompt;
- the key and the message were pasted into each other's boxes.

If a key can't be repaired, the app says exactly why, for example "Key too short: 30 of 44 characters". Use the **Copy key** and **» Paste** buttons: they copy the whole key.

## How the cracker works

Each character gets an English probability (e = 12.7%, z = 0.07%, space, punctuation). A candidate's score is its average log-probability plus a bonus for common words. That is a **unigram language model**. The highest score wins. Short texts (2–3 letters) are reported as *ambiguous*, because "hi" and "no" are both valid Caesar readings of the same ciphertext.

## Run it

```bash
pip install cryptography      # only needed for Fernet and Password modes
python Encryption.py
python test_encryption.py     # 24 tests, no window opens
```

In Pydroid 3: install `cryptography` from the Pip menu, open `Encryption.py`, press Run.

## Fixes after testing on a phone (version 2)

1. **"That is not a valid Fernet key (44 characters, usually ending in '=')"**: the key was copied wrong (the `=` was missing or part of the key was cut off). The app now repairs the key (see above) or says what is wrong while you type.
2. **Slow**:
   - Password mode runs 600,000 PBKDF2 rounds. That ran on the main thread and froze the window. It now runs in a background thread.
   - The cracker counts letters with `collections.Counter` (fast C code) instead of a slow Python loop, and judges long texts on their first 3,000 characters.
   - The Decrypt and Analyze tabs are built the first time you open them.
   - The `cryptography` library loads in the background after the window opens.
   - Finger-drag scrolling redraws at most once every 25 ms.
3. **Keyboard sometimes did not appear**: tapping a box that already had focus did not tell the phone to open the keyboard again. Now the app re-focuses the box on a tap, boxes on hidden tabs give up the focus, the key is shown as plain text (not an input box), and the box you tap is scrolled up so the keyboard does not cover it. This is the most likely cause, but it was tested only on a desktop, not on a phone.
4. **Also fixed**: a message that was cut off is reported as damaged; text no longer gets cut off at the right edge on narrow screens; the Caesar slider handle is visible and has − / + buttons.

Measured on a desktop computer (phones are slower; these numbers show the change, not phone speed):

| | Version 1 | Version 2 |
|---|---|---|
| Widgets built at start | 206 | 103 |
| Auto-decrypt, 2,300 characters | 11 ms | 4 ms |
| Auto-decrypt, 23,000 characters | 117–119 ms | 8–10 ms |
| Analyze, 23,000 characters | 110–120 ms | 9–10 ms |
| Longest window freeze while making a password key | 197–218 ms | 14 ms |

## Bugs fixed in version 1

1. Typed text was lost when switching tabs (the tabs were destroyed and rebuilt).
2. Multi-line Base64 could not be decoded (`isprintable()` is False for `\n`).
3. A wrong Fernet key showed 25 lines of Caesar garbage instead of an error.
4. Short Caesar text was misread as Base64 (`'ayll'` decoded to `'k)e'` instead of `'tree'`).
5. The "AI prompt" copied UI text ("Drag slider below!") into the key line.
6. Output went stale after a paste that did not come from the keyboard (only `<KeyRelease>` was watched).
