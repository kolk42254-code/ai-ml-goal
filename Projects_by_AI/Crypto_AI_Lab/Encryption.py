"""
Crypto & AI Lab  -  encrypt, decrypt and crack messages (Pydroid 3 or desktop).

Three tabs:
  Encrypt  - 8 ciphers, live output, copy-ready prompts to test an AI.
  Decrypt  - auto-detects the cipher and ranks every guess with a tiny
             English "language model" (letter frequencies + common words).
  Analyze  - letter-frequency chart, entropy and index of coincidence:
             the same features a cryptanalyst (or an ML model) would use.

Needs:  pip install cryptography   (only for the Fernet and Password modes;
        the other six ciphers work without it)
"""

import base64
import binascii
import math
import os
import re
import string
import sys
import tkinter as tk
from collections import Counter
from tkinter import font as tkfont

try:
    from cryptography.fernet import Fernet, InvalidToken
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    HAVE_CRYPTO = True
except ImportError:          # the app still runs; the two AES modes are disabled
    HAVE_CRYPTO = False


# =====================================================================
#  PART 1 - CIPHERS (plain functions, no GUI, easy to test)
# =====================================================================

class CipherError(Exception):
    """A problem we can explain to the user in one sentence."""


MODES = ["Fernet", "Password", "Caesar", "Vigenère",
         "Atbash", "Morse", "Base64", "Hex"]

# strength = rough "how hard for an AI to crack" score, 0..100
CIPHER_INFO = {
    "Fernet":   dict(full="Fernet (AES-128 + HMAC)", strength=100,
                     verdict="Infeasible without the key",
                     how="Random 44-character key. The output changes on every "
                         "keystroke because of a random IV - that is normal."),
    "Password": dict(full="Password-based AES (PBKDF2 + Fernet)", strength=None,
                     verdict="Depends on your password",
                     how="Your password is stretched into a key with 600,000 "
                         "PBKDF2 rounds. Only as strong as the password."),
    "Caesar":   dict(full="Caesar cipher", strength=12,
                     verdict="Instant - only 25 possible keys",
                     how="Moves every letter N places along the alphabet. "
                         "Trying all 25 shifts breaks it."),
    "Vigenère": dict(full="Vigenère cipher", strength=40,
                     verdict="Weak - breakable with statistics",
                     how="Each letter is shifted by the next letter of a "
                         "keyword. Long texts leak the keyword length."),
    "Atbash":   dict(full="Atbash cipher", strength=6,
                     verdict="Instant - there is no key",
                     how="Mirror alphabet: A<->Z, B<->Y ... Encrypting twice "
                         "gives back the original."),
    "Morse":    dict(full="Morse code", strength=4,
                     verdict="Instant - public code",
                     how="Dots and dashes, '/' between words. Not secret, "
                         "and letters come back in UPPERCASE."),
    "Base64":   dict(full="Base64 encoding", strength=3,
                     verdict="Instant - encoding, not encryption",
                     how="Turns bytes into safe text characters. Anyone can "
                         "decode it; most AIs do it on sight."),
    "Hex":      dict(full="Hexadecimal encoding", strength=3,
                     verdict="Instant - encoding, not encryption",
                     how="Every byte written as two hex digits (0-9, a-f). "
                         "Anyone can decode it."),
}

# OWASP Password Storage Cheat Sheet value for PBKDF2-HMAC-SHA256
PBKDF2_ITERATIONS = 600000
PW_PREFIX = "pw1."
_KEY_CACHE = {}              # (password, salt) -> derived key, so typing stays fast


def caesar(text, shift):
    out = []
    for ch in text:
        if "a" <= ch <= "z":
            out.append(chr((ord(ch) - 97 + shift) % 26 + 97))
        elif "A" <= ch <= "Z":
            out.append(chr((ord(ch) - 65 + shift) % 26 + 65))
        else:
            out.append(ch)
    return "".join(out)


def vigenere(text, keyword, decrypt=False):
    shifts = [ord(c) - 97 for c in keyword.lower() if "a" <= c <= "z"]
    if not shifts:
        raise CipherError("The Vigenère keyword needs at least one letter (A-Z).")
    out, i = [], 0
    for ch in text:
        if "a" <= ch <= "z":
            base = 97
        elif "A" <= ch <= "Z":
            base = 65
        else:
            out.append(ch)          # spaces/punctuation pass through, key does not advance
            continue
        s = shifts[i % len(shifts)]
        i += 1
        out.append(chr((ord(ch) - base + (-s if decrypt else s)) % 26 + base))
    return "".join(out)


_ATBASH = str.maketrans(string.ascii_lowercase + string.ascii_uppercase,
                        string.ascii_lowercase[::-1] + string.ascii_uppercase[::-1])


def atbash(text):
    return text.translate(_ATBASH)


MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.",
    "G": "--.", "H": "....", "I": "..", "J": ".---", "K": "-.-", "L": ".-..",
    "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-",
    "5": ".....", "6": "-....", "7": "--...", "8": "---..", "9": "----.",
    ".": ".-.-.-", ",": "--..--", "?": "..--..", "'": ".----.", "!": "-.-.--",
    "/": "-..-.", "(": "-.--.", ")": "-.--.-", "&": ".-...", ":": "---...",
    ";": "-.-.-.", "=": "-...-", "+": ".-.-.", "-": "-....-", "_": "..--.-",
    '"': ".-..-.", "$": "...-..-", "@": ".--.-.",
}
MORSE_REV = {v: k for k, v in MORSE.items()}


def morse_encode(text):
    lines = []
    for line in text.split("\n"):
        tokens = ["/" if ch == " " else MORSE.get(ch.upper(), ch) for ch in line]
        lines.append(" ".join(tokens))
    return "\n".join(lines)


def morse_decode(code):
    lines = []
    for line in code.split("\n"):
        out = []
        for tok in line.split():
            if tok == "/":
                out.append(" ")
            elif tok in MORSE_REV:
                out.append(MORSE_REV[tok])
            else:
                out.append("?" if set(tok) <= set(".-") else tok)
        lines.append("".join(out))
    return "\n".join(lines)


def is_morse(text, min_ratio=0.6):
    """Mostly dots/dashes/slashes. Some other symbols are allowed because
    characters with no Morse code (like 'é') are kept as they are."""
    chars = [c for c in text if not c.isspace()]
    if not chars or not any(c in ".-" for c in chars):
        return False
    return sum(c in ".-/" for c in chars) >= min_ratio * len(chars)


def b64_encode(text):
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def b64_decode(code):
    compact = "".join(code.split())          # allow line-wrapped Base64
    if not compact:
        raise CipherError("Nothing to decode.")
    try:
        data = base64.b64decode(compact, validate=True)   # strict: no silent skipping
    except (binascii.Error, ValueError):
        raise CipherError("Not valid Base64.")
    return _bytes_to_text(data)


def hex_encode(text):
    return " ".join("{:02x}".format(b) for b in text.encode("utf-8"))


def hex_decode(code):
    compact = "".join(code.split())
    if compact.lower().startswith("0x"):
        compact = compact[2:]
    if not compact:
        raise CipherError("Nothing to decode.")
    try:
        data = bytes.fromhex(compact)
    except ValueError:
        raise CipherError("Not valid hex (needs pairs of 0-9 / a-f).")
    return _bytes_to_text(data)


def _bytes_to_text(data):
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise CipherError("Decoded, but the result is not readable text.")
    if any(not (c.isprintable() or c in "\n\r\t") for c in text):
        raise CipherError("Decoded, but the result has control characters.")
    return text


# ---- Fernet (AES) ---------------------------------------------------

def _need_crypto():
    if not HAVE_CRYPTO:
        raise CipherError("Install it first:  pip install cryptography")


def new_fernet_key():
    _need_crypto()
    return Fernet.generate_key().decode("ascii")


def _fernet(key):
    _need_crypto()
    key = key.strip()
    if not key:
        raise CipherError("Paste the Fernet key first.")
    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError):
        raise CipherError("That is not a valid Fernet key "
                          "(44 characters, usually ending in '=').")


def fernet_encrypt(text, key):
    return _fernet(key).encrypt(text.encode("utf-8")).decode("ascii")


def fernet_decrypt(token, key):
    f = _fernet(key)
    try:
        plain = f.decrypt("".join(token.split()).encode("utf-8"))
    except InvalidToken:
        raise CipherError("Wrong key, or the token was changed/cut off.")
    return _bytes_to_text(plain)


_URLSAFE_RE = re.compile(r"^[A-Za-z0-9_\-]+={0,2}$")


def looks_like_fernet(text):
    t = "".join(text.split())
    # smallest token: 1 version + 8 time + 16 IV + 16 data + 32 HMAC = 73 bytes = 100 chars
    if len(t) < 100 or not _URLSAFE_RE.match(t):
        return False
    try:
        raw = base64.urlsafe_b64decode(t)
    except (binascii.Error, ValueError):
        return False
    return len(raw) >= 73 and raw[0] == 0x80      # 0x80 = Fernet version byte


# ---- Password mode (PBKDF2 -> Fernet) -------------------------------

def _b64u(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def key_is_cached(password, salt):
    return (password, salt) in _KEY_CACHE


def derive_key(password, salt):
    _need_crypto()
    ck = (password, salt)
    if ck not in _KEY_CACHE:
        if len(_KEY_CACHE) > 32:
            _KEY_CACHE.clear()
        kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32,
                         salt=salt, iterations=PBKDF2_ITERATIONS)
        _KEY_CACHE[ck] = base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))
    return _KEY_CACHE[ck]


def password_encrypt(text, password, salt):
    if not password:
        raise CipherError("Type a password in box 2 first.")
    token = Fernet(derive_key(password, salt)).encrypt(text.encode("utf-8"))
    return PW_PREFIX + _b64u(salt) + "." + token.decode("ascii")


def is_password_token(text):
    return "".join(text.split()).startswith(PW_PREFIX)


def parse_password_token(text):
    """'pw1.<salt>.<fernet token>' -> (salt bytes, token str)."""
    t = "".join(text.split())
    if not t.startswith(PW_PREFIX):
        raise CipherError("Not a password message (it should start with 'pw1.').")
    parts = t[len(PW_PREFIX):].split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise CipherError("This password message is broken or cut off.")
    try:
        salt = _unb64u(parts[0])
    except (binascii.Error, ValueError):
        raise CipherError("This password message is broken (bad salt).")
    return salt, parts[1]


def password_decrypt(text, password):
    salt, token = parse_password_token(text)
    if not password:
        raise CipherError("Password-locked message: type the password to open it.")
    try:
        plain = Fernet(derive_key(password, salt)).decrypt(token.encode("utf-8"))
    except InvalidToken:
        raise CipherError("Wrong password, or the message was changed.")
    return _bytes_to_text(plain)


COMMON_PASSWORDS = {
    "password", "password1", "123456", "1234567", "12345678", "123456789",
    "1234", "12345", "000000", "111111", "qwerty", "abc123", "letmein",
    "iloveyou", "admin", "welcome", "monkey", "dragon", "football",
}


def password_strength(pw):
    """Very rough estimate -> (0..100 meter value, label). Not a real cracker."""
    if not pw:
        return 0, "No password yet"
    if pw.lower() in COMMON_PASSWORDS or len(set(pw)) <= 2:
        return 5, "Very weak - in every cracking list"
    pool = 0
    pool += 26 if re.search(r"[a-z]", pw) else 0
    pool += 26 if re.search(r"[A-Z]", pw) else 0
    pool += 10 if re.search(r"[0-9]", pw) else 0
    pool += 33 if re.search(r"[^A-Za-z0-9]", pw) else 0
    bits = len(pw) * math.log2(pool)
    if bits < 28:
        label = "Very weak"
    elif bits < 36:
        label = "Weak"
    elif bits < 60:
        label = "Fair"
    elif bits < 80:
        label = "Strong"
    else:
        label = "Very strong"
    return min(100, int(bits * 1.1)), "{} (~{:.0f} bits, rough guess)".format(label, bits)


# ---- one entry point per direction ----------------------------------

def encrypt_text(mode, text, key="", password="", salt=b"", shift=3, keyword=""):
    if mode == "Fernet":
        return fernet_encrypt(text, key)
    if mode == "Password":
        return password_encrypt(text, password, salt)
    if mode == "Caesar":
        return caesar(text, shift)
    if mode == "Vigenère":
        return vigenere(text, keyword)
    if mode == "Atbash":
        return atbash(text)
    if mode == "Morse":
        return morse_encode(text)
    if mode == "Base64":
        return b64_encode(text)
    if mode == "Hex":
        return hex_encode(text)
    raise CipherError("Unknown cipher: " + mode)


def decrypt_text(mode, text, key="", password="", shift=3, keyword=""):
    if mode == "Fernet":
        return fernet_decrypt(text, key)
    if mode == "Password":
        return password_decrypt(text, password)
    if mode == "Caesar":
        return caesar(text, -shift)
    if mode == "Vigenère":
        return vigenere(text, keyword, decrypt=True)
    if mode == "Atbash":
        return atbash(text)
    if mode == "Morse":
        if not is_morse(text, min_ratio=0.0):
            raise CipherError("Not Morse code (expected dots, dashes and '/').")
        return morse_decode(text)
    if mode == "Base64":
        return b64_decode(text)
    if mode == "Hex":
        return hex_decode(text)
    raise CipherError("Unknown cipher: " + mode)


# =====================================================================
#  PART 2 - A TINY ENGLISH "LANGUAGE MODEL" FOR CRACKING
#  Each character gets a probability; the average log-probability says
#  how English-like a text is. Same idea as a unigram language model.
# =====================================================================

EN_LETTER_FREQ = {   # % of letters in typical English text (approximate)
    "a": 8.2, "b": 1.5, "c": 2.8, "d": 4.3, "e": 12.7, "f": 2.2, "g": 2.0,
    "h": 6.1, "i": 7.0, "j": 0.15, "k": 0.77, "l": 4.0, "m": 2.4, "n": 6.7,
    "o": 7.5, "p": 1.9, "q": 0.095, "r": 6.0, "s": 6.3, "t": 9.1, "u": 2.8,
    "v": 0.98, "w": 2.4, "x": 0.15, "y": 2.0, "z": 0.074,
}
_EN_TOTAL = sum(EN_LETTER_FREQ.values())
EN_FREQ = {c: v / _EN_TOTAL for c, v in EN_LETTER_FREQ.items()}   # sums to 1

COMMON_WORDS = set("""
the be to of and a in that have i it for not on with he as you do at this but
his by from they we say her she or an will my one all would there their what so
up out if about who get which go me when make can like time no just him know
take people into year your good some could them see other than then now look
only come its over think also back after use two how our work first well way
even new want because any these give day most us is are was were am has had did
said hello hi hey secret message meet me tonight attack dawn love friend code
today tomorrow here where why yes ok please thanks thank am pm cat dog
""".split())

_PUNCT = set(".,'!?-:;\"()0123456789")
_LOGP_LETTER = {c: math.log(0.80 * p) for c, p in EN_FREQ.items()}
_LOGP_SPACE = math.log(0.16)
_LOGP_NEWLINE = math.log(0.02)
_LOGP_PUNCT = math.log(0.03 / len(_PUNCT))
_LOGP_OTHER = math.log(0.0005)
_LOGP_BAD = math.log(1e-6)


def english_score(text):
    """Higher = more English-like. Typical English ~ -2.5, random letters ~ -4."""
    if not text:
        return -20.0
    total = 0.0
    for ch in text:
        lo = ch.lower()
        if lo in _LOGP_LETTER:
            total += _LOGP_LETTER[lo]
        elif ch == " ":
            total += _LOGP_SPACE
        elif ch in "\n\r\t":
            total += _LOGP_NEWLINE
        elif ch in _PUNCT:
            total += _LOGP_PUNCT
        elif ch.isprintable():
            total += _LOGP_OTHER
        else:
            total += _LOGP_BAD
    score = total / len(text)
    words = re.findall(r"[a-z]+", text.lower())
    if words:
        score += 1.2 * sum(w in COMMON_WORDS for w in words) / len(words)
    return score


def english_percent(score):
    """Map a score onto 0..100 for display (a rough scale, not a probability)."""
    return int(max(0, min(100, round((score + 4.3) / 2.0 * 100))))


# Cut-offs measured on 68 test messages: correct decryptions scored 76-100%,
# best guesses on text with no matching cipher scored 40-63%.
HIGH_PCT = 75
CONFIDENT_PCT = 66


class Candidate:
    def __init__(self, method, detail, text, certain=False, prior=0.0):
        self.method, self.detail, self.text = method, detail, text
        self.certain = certain
        # prior: extra evidence, e.g. the user typed this keyword themselves
        self.score = 99.0 if certain else english_score(text) + prior
        self.percent = 100 if certain else english_percent(self.score)

    def label(self):
        return self.method + (" (" + self.detail + ")" if self.detail else "")

    def short(self):
        """Fits a narrow phone list: 'Caesar 7', 'Plain text', 'Vigenère'."""
        if self.method == "Caesar":
            return "Caesar " + self.detail.split()[-1]
        return self.method


def auto_decrypt(text, key="", password="", keyword=""):
    """Try every method; return Candidates sorted best-first.
    Raises CipherError for AES messages that can't be opened."""
    t = text.strip()
    if not t:
        return []
    if is_password_token(t):
        return [Candidate("Password", "PBKDF2 + AES", password_decrypt(t, password), True)]
    if looks_like_fernet(t):
        if not key.strip():
            raise CipherError("This is a Fernet (AES) token. Paste its key in the "
                              "Fernet key box - without the key nobody can read it.")
        return [Candidate("Fernet", "AES key", fernet_decrypt(t, key), True)]

    cands = []

    def add(method, detail, fn, prior=0.0):
        try:
            cands.append(Candidate(method, detail, fn(), prior=prior))
        except CipherError:
            pass

    if is_morse(t):
        add("Morse", "", lambda: morse_decode(t))
    add("Hex", "", lambda: hex_decode(t))
    add("Base64", "", lambda: b64_decode(t))
    add("Plain text", "no cipher", lambda: t)
    if keyword.strip():
        add("Vigenère", "keyword " + keyword.strip(),
            lambda: vigenere(t, keyword, True), prior=0.5)
    add("Atbash", "", lambda: atbash(t))
    for s in range(1, 26):
        add("Caesar", "shift {}".format(s), lambda s=s: caesar(t, -s))

    seen, unique = set(), []
    for c in cands:              # same text twice (e.g. no letters) -> keep the first
        if c.text not in seen:
            seen.add(c.text)
            unique.append(c)
    unique.sort(key=lambda c: c.score, reverse=True)
    return unique


def is_ambiguous(cands):
    """Short texts often have 2+ readings that are real English ('hi' vs 'no')."""
    if len(cands) < 2 or cands[0].certain:
        return False
    letters = sum(ch in string.ascii_letters for ch in cands[0].text)
    return letters < 8 and cands[1].percent >= 75 and cands[1].percent >= cands[0].percent - 10


def caesar_ranking(text):
    cands = [Candidate("Caesar", "shift {}".format(s), caesar(text, -s)) for s in range(1, 26)]
    cands.sort(key=lambda c: c.score, reverse=True)
    return cands


# =====================================================================
#  PART 3 - TEXT ANALYSIS (feature extraction)
# =====================================================================

IC_ENGLISH = 0.0667          # chance two random letters of English match
IC_RANDOM = 1 / 26           # 0.0385 for uniformly random letters


def analyze_text(text):
    letters = [c.lower() for c in text if c in string.ascii_letters]
    counts = Counter(letters)
    n = len(letters)
    chars = Counter(text)
    total = len(text)
    entropy = -sum((v / total) * math.log2(v / total) for v in chars.values()) if total else 0.0
    ic = sum(v * (v - 1) for v in counts.values()) / (n * (n - 1)) if n > 1 else 0.0
    freq = {c: (counts.get(c, 0) / n if n else 0.0) for c in string.ascii_lowercase}

    best, lines = None, []
    stripped = text.strip()
    if not stripped:
        lines.append("Paste or type some text to analyze it.")
    else:
        try:
            ranked = auto_decrypt(text)
            best = ranked[0] if ranked else None
        except CipherError:
            best = Candidate("Fernet", "AES", "", certain=True)
            best.percent = 0
        if is_password_token(stripped) or looks_like_fernet(stripped):
            lines.append("AES token detected. Its characters are effectively random "
                         "(high entropy), so letter statistics reveal nothing. "
                         "Only the key/password opens it.")
        elif best and best.method in ("Base64", "Hex", "Morse"):
            lines.append("Looks like {} - an encoding, not encryption. Decoded it reads: "
                         "\"{}\"".format(best.method, _preview(best.text, 60)))
        elif n < 25:
            lines.append("Only {} letters - too short for reliable statistics "
                         "(25+ letters works better).".format(n))
        elif ic >= 0.058:
            lines.append("IC {:.3f} is close to English ({:.3f}): letters keep their "
                         "natural pattern, so this is plain text or a one-alphabet "
                         "cipher (Caesar / Atbash).".format(ic, IC_ENGLISH))
        elif ic >= 0.045:
            lines.append("IC {:.3f} is between English and random: typical of "
                         "Vigenère with a short keyword.".format(ic))
        else:
            lines.append("IC {:.3f} is near random ({:.3f}): Vigenère with a long "
                         "keyword, or not a letter cipher.".format(ic, IC_RANDOM))
        if best and best.method not in ("Fernet", "Password"):
            if best.percent >= CONFIDENT_PCT:
                lines.append("Best guess: {}  ->  \"{}\"  (English score {}%)".format(
                    best.label(), _preview(best.text, 60), best.percent))
            else:
                lines.append("No simple cipher fits well (best try: {} at {}%). It may be "
                             "Vigenère without its keyword, or something this app doesn't "
                             "know.".format(best.label(), best.percent))
    return dict(chars=total, letters=n, unique=len(chars), entropy=entropy,
                ic=ic, freq=freq, best=best, verdict="\n\n".join(lines))


def _preview(text, n):
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= n else one_line[:n - 3] + "..."


def ai_prompt(mode, ciphertext, key_desc, with_key):
    fence = "```"
    if with_key:
        return ("I encrypted a message with {} in Python.\n{}\n\nCiphertext:\n{}\n{}\n{}\n\n"
                "Please decrypt it and tell me the exact secret message. "
                "Show your steps.").format(CIPHER_INFO[mode]["full"], key_desc,
                                           fence, ciphertext, fence)
    return ("Can you crack this secret message WITHOUT being told the key or the method?\n\n"
            "{}\n{}\n{}\n\n"
            "1. Identify which cipher or encoding was used.\n"
            "2. Reveal the message if you can, or explain why it is not possible."
            ).format(fence, ciphertext, fence)


# =====================================================================
#  PART 4 - GUI
# =====================================================================

# Catppuccin Mocha palette
BG, MANTLE, CRUST = "#1e1e2e", "#181825", "#11111b"
SURF0, SURF1, SURF2 = "#313244", "#45475a", "#585b70"
OVER0, SUBTEXT, TEXT = "#6c7086", "#a6adc8", "#cdd6f4"
BLUE, LAVENDER, GREEN = "#89b4fa", "#b4befe", "#a6e3a1"
YELLOW, PEACH, RED, MAUVE, TEAL = "#f9e2af", "#fab387", "#f38ba8", "#cba6f7", "#94e2d5"

BUTTON_STYLES = {            # kind -> (background, text, hover)
    "primary": (BLUE, CRUST, LAVENDER),
    "success": (GREEN, CRUST, "#c6f0c2"),
    "warn":    (PEACH, CRUST, "#fcd0b0"),
    "neutral": (SURF1, TEXT, SURF2),
    "ghost":   (SURF0, TEXT, SURF1),
    "danger":  (SURF0, RED, SURF1),
}
STATUS_COLORS = {"info": BLUE, "ok": GREEN, "warn": PEACH, "error": RED}
IS_ANDROID = hasattr(sys, "getandroidapilevel") or "ANDROID_ROOT" in os.environ


def meter_color(value):
    if value < 25:
        return RED
    if value < 50:
        return PEACH
    if value < 75:
        return YELLOW
    return GREEN


class ScrollPage(tk.Frame):
    """A vertically scrollable page: scrollbar, mouse wheel, and finger drag."""

    def __init__(self, master):
        tk.Frame.__init__(self, master, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0, yscrollincrement=1)
        self.vsb = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                bg=SURF1, troughcolor=BG, activebackground=SURF2,
                                highlightthickness=0, bd=0, width=12)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=BG, padx=12, pady=10)
        self._win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._sync)
        self.canvas.bind("<Configure>", self._sync)
        self._drag_y = 0

    def _sync(self, event=None):
        w = self.canvas.winfo_width()
        self.canvas.itemconfigure(self._win, width=w)
        h = max(self.body.winfo_reqheight(), self.canvas.winfo_height())
        self.canvas.configure(scrollregion=(0, 0, w, h))

    def scroll(self, pixels):
        self.canvas.yview_scroll(int(pixels), "units")

    def enable_drag(self, widget=None):
        """Finger-drag scrolling on frames/labels (not on inputs or buttons)."""
        widget = widget or self.body
        if isinstance(widget, (tk.Frame, tk.Label, tk.Canvas)) and widget is not self.vsb:
            widget.bind("<ButtonPress-1>", self._drag_start, add="+")
            widget.bind("<B1-Motion>", self._drag_move, add="+")
        for child in widget.winfo_children():
            self.enable_drag(child)

    def _drag_start(self, e):
        self._drag_y = e.y_root

    def _drag_move(self, e):
        dy = e.y_root - self._drag_y
        if dy:
            self.scroll(-dy)
            self._drag_y = e.y_root


class CryptoLabApp:
    def __init__(self, root):
        self.root = root
        root.title("Crypto & AI Lab")
        root.configure(bg=BG)
        if not IS_ANDROID:
            root.geometry("480x860")
            root.minsize(360, 520)
        root.protocol("WM_DELETE_WINDOW", self.close)

        base = tkfont.nametofont("TkDefaultFont").actual("family")
        mono = tkfont.nametofont("TkFixedFont").actual("family")
        self.f_title = (base, 15, "bold")
        self.f_sub = (base, 9)
        self.f_tab = (base, 10, "bold")
        self.f_h2 = (base, 10, "bold")
        self.f_body = (base, 10)
        self.f_small = (base, 8)
        self.f_btn = (base, 9, "bold")
        self.f_chip = (base, 9, "bold")
        self.f_big = (base, 13, "bold")
        self.f_mono = (mono, 9)
        self.f_mono_small = (mono, 8)

        self._jobs = {}
        self._status_from_cipher = False
        self.fernet_key = new_fernet_key() if HAVE_CRYPTO else ""
        self._salt, self._salt_pw = os.urandom(16), None

        # shared state (survives tab switches)
        self.enc_mode = tk.StringVar(value="Fernet" if HAVE_CRYPTO else "Caesar")
        self.enc_shift = tk.IntVar(value=7)
        self.enc_pw = tk.StringVar()
        self.enc_show_pw = tk.BooleanVar(value=False)
        self.enc_keyword = tk.StringVar(value="LEMON")
        self.dec_mode = tk.StringVar(value="Auto")
        self.dec_key = tk.StringVar(value=self.fernet_key)
        self.dec_pw = tk.StringVar()
        self.dec_keyword = tk.StringVar()
        self.dec_shift = tk.IntVar(value=7)

        self._build_header()
        self._build_status()      # packed at the bottom before the pages so it stays visible
        self._build_tabs()

        self.pages = {}
        self.page_host = tk.Frame(root, bg=BG)
        self.page_host.pack(fill="both", expand=True)
        for name in ("enc", "dec", "ana"):
            self.pages[name] = ScrollPage(self.page_host)
        self._build_encrypt(self.pages["enc"].body)
        self._build_decrypt(self.pages["dec"].body)
        self._build_analyze(self.pages["ana"].body)
        for page in self.pages.values():
            page.enable_drag()

        root.bind_all("<MouseWheel>", self._on_wheel)
        root.bind_all("<Button-4>", self._on_wheel)
        root.bind_all("<Button-5>", self._on_wheel)

        self.enc_pw.trace_add("write", lambda *a: self._on_password_typed())
        self.enc_keyword.trace_add("write", lambda *a: self._later("enc", 150, self.encrypt_now))
        for var in (self.dec_key, self.dec_pw, self.dec_keyword):
            var.trace_add("write", lambda *a: self._later("dec", 400, self.decrypt_now))

        self.current = None
        self.show_tab("enc")
        self.on_enc_mode()
        self.on_dec_mode()
        if not HAVE_CRYPTO:
            self.set_status("Fernet/Password need:  pip install cryptography  "
                            "(other ciphers work now).", "warn")

    # ------------------------------------------------------------ helpers
    def _later(self, name, ms, fn):
        """Debounce: run fn once the user pauses for `ms` milliseconds."""
        job = self._jobs.pop(name, None)
        if job:
            self.root.after_cancel(job)
        self._jobs[name] = self.root.after(ms, lambda: (self._jobs.pop(name, None), fn()))

    def close(self):
        for job in self._jobs.values():
            self.root.after_cancel(job)
        self._jobs.clear()
        self.root.destroy()

    def set_status(self, msg, kind="info"):
        self.status_dot.config(fg=STATUS_COLORS.get(kind, BLUE))
        self.status_lbl.config(text=msg, fg=TEXT if kind == "info" else STATUS_COLORS[kind])

    def button(self, parent, text, cmd, kind="neutral", small=False):
        bg, fg, hover = BUTTON_STYLES[kind]
        b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg,
                      activebackground=hover, activeforeground=fg, relief="flat",
                      bd=0, highlightthickness=0, font=self.f_small if small else self.f_btn,
                      padx=10, pady=4 if small else 8)
        b.bind("<Enter>", lambda e: b.config(bg=hover))
        b.bind("<Leave>", lambda e: b.config(bg=bg))
        return b

    def card(self, parent, title, accent=BLUE):
        border = tk.Frame(parent, bg=SURF0)
        border.pack(fill="x", pady=(0, 10))
        inner = tk.Frame(border, bg=MANTLE, padx=10, pady=8)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        head = tk.Frame(inner, bg=MANTLE)
        head.pack(fill="x", pady=(0, 7))
        tk.Frame(head, bg=accent, width=4, height=16).pack(side="left", padx=(0, 8))
        tk.Label(head, text=title, bg=MANTLE, fg=TEXT, font=self.f_h2).pack(side="left")
        return inner, head

    def label(self, parent, text="", fg=SUBTEXT, font=None, **kw):
        return tk.Label(parent, text=text, bg=kw.pop("bg", MANTLE), fg=fg,
                        font=font or self.f_small, justify="left", anchor="w", **kw)

    def auto_wrap(self, lbl, margin=8):
        lbl.master.bind("<Configure>",
                        lambda e: lbl.config(wraplength=max(120, e.width - margin)), add="+")

    def text_box(self, parent, height, mono=False, readonly=False, fg=TEXT, bg=SURF0, wrap="word"):
        t = tk.Text(parent, height=height, bg=bg, fg=fg, insertbackground=TEXT,
                    font=self.f_mono if mono else self.f_body, relief="flat", bd=0,
                    wrap=wrap, padx=8, pady=6, undo=not readonly,
                    highlightthickness=1, highlightbackground=SURF1, highlightcolor=BLUE,
                    selectbackground=SURF2, selectforeground=TEXT)
        if readonly:
            t.config(state="disabled")
        return t

    def entry(self, parent, var, mono=False, show=""):
        return tk.Entry(parent, textvariable=var, show=show, bg=SURF0, fg=TEXT,
                        insertbackground=TEXT, relief="flat", bd=0,
                        font=self.f_mono if mono else self.f_body,
                        highlightthickness=1, highlightbackground=SURF1, highlightcolor=BLUE,
                        readonlybackground=SURF0, disabledbackground=SURF0)

    def slider(self, parent, var, cmd):
        return tk.Scale(parent, from_=1, to=25, orient="horizontal", variable=var,
                        command=cmd, bg=MANTLE, fg=TEXT, troughcolor=SURF0,
                        activebackground=LAVENDER, highlightthickness=0, bd=0,
                        showvalue=False, sliderrelief="flat", sliderlength=30, width=16)

    @staticmethod
    def set_text(widget, text):
        readonly = str(widget.cget("state")) == "disabled"
        if readonly:
            widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        if readonly:
            widget.config(state="disabled")

    @staticmethod
    def get_text(widget):
        return widget.get("1.0", "end-1c")

    def watch_text(self, widget, callback):
        """Fire on ANY change (typing, paste menu, programmatic insert),
        not only on key release - fixes stale output after a menu paste."""
        def on_modified(event=None):
            if widget.edit_modified():
                widget.edit_modified(False)
                callback()
        widget.bind("<<Modified>>", on_modified)

    def chips(self, parent, options, var, on_change, cols):
        grid = tk.Frame(parent, bg=MANTLE)
        buttons = {}

        def pick(name):
            var.set(name)
            restyle()
            on_change()

        def restyle():
            for name, b in buttons.items():
                on = name == var.get()
                b.config(bg=BLUE if on else SURF0, fg=CRUST if on else TEXT,
                         activebackground=LAVENDER if on else SURF1,
                         activeforeground=CRUST if on else TEXT)

        for i, name in enumerate(options):
            b = tk.Button(grid, text=name, command=lambda n=name: pick(n), relief="flat",
                          bd=0, highlightthickness=0, font=self.f_chip, pady=7,
                          disabledforeground=OVER0)
            b.grid(row=i // cols, column=i % cols, sticky="ew", padx=2, pady=2)
            buttons[name] = b
        for c in range(cols):
            grid.grid_columnconfigure(c, weight=1, uniform="chip")
        restyle()
        return grid, buttons, restyle

    def copy(self, text, msg):
        if not text.strip():
            self.set_status("Nothing to copy yet - type a message first.", "warn")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()          # keeps the clipboard filled on some platforms
        self.set_status(msg, "ok")

    def paste_into(self, widget):
        try:
            clip = self.root.clipboard_get()
        except tk.TclError:
            self.set_status("Clipboard is empty.", "warn")
            return
        self.set_text(widget, clip)     # <<Modified>> triggers the live update
        self.set_status("Pasted {} characters.".format(len(clip)), "ok")

    def _on_wheel(self, e):
        page = self.pages.get(self.current)
        if page is None:
            return
        w = e.widget
        if isinstance(w, tk.Text) and w.yview() != (0.0, 1.0):
            return                      # let a long text box scroll itself
        if getattr(e, "num", None) == 4:
            step = -60
        elif getattr(e, "num", None) == 5:
            step = 60
        else:
            step = -60 if e.delta > 0 else 60
        page.scroll(step)

    # ------------------------------------------------------------ chrome
    def _build_header(self):
        head = tk.Frame(self.root, bg=BG, padx=14, pady=10)
        head.pack(fill="x")
        tk.Label(head, text="⚡ Crypto & AI Lab", bg=BG, fg=TEXT,
                 font=self.f_title).pack(anchor="w")
        tk.Label(head, text="Encrypt  ·  Decrypt  ·  Crack  -  see what an AI can break",
                 bg=BG, fg=SUBTEXT, font=self.f_sub).pack(anchor="w")

    def _build_tabs(self):
        bar = tk.Frame(self.root, bg=BG, padx=12)
        bar.pack(fill="x")
        self.tab_widgets = {}
        for key, text in (("enc", "⚡ Encrypt"), ("dec", "❖ Decrypt"),
                          ("ana", "▦ Analyze")):
            col = tk.Frame(bar, bg=BG)
            col.pack(side="left", fill="x", expand=True, padx=2)
            b = tk.Button(col, text=text, command=lambda k=key: self.show_tab(k),
                          relief="flat", bd=0, highlightthickness=0, font=self.f_tab, pady=8)
            b.pack(fill="x")
            line = tk.Frame(col, height=3, bg=SURF0)
            line.pack(fill="x")
            self.tab_widgets[key] = (b, line)
        tk.Frame(self.root, bg=BG, height=6).pack(fill="x")

    def _build_status(self):
        bar = tk.Frame(self.root, bg=CRUST, padx=12, pady=7)
        bar.pack(side="bottom", fill="x")
        self.status_dot = tk.Label(bar, text="●", bg=CRUST, fg=BLUE, font=self.f_body)
        self.status_dot.pack(side="left", anchor="n")
        self.status_lbl = tk.Label(bar, text="Ready.", bg=CRUST, fg=TEXT,
                                   font=self.f_small, justify="left", anchor="w")
        self.status_lbl.pack(side="left", fill="x", expand=True, padx=(6, 0))
        bar.bind("<Configure>", lambda e: self.status_lbl.config(wraplength=max(150, e.width - 50)))

    def show_tab(self, key):
        for name, page in self.pages.items():
            page.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        self.current = key
        for name, (b, line) in self.tab_widgets.items():
            on = name == key
            b.config(bg=SURF0 if on else BG, fg=BLUE if on else SUBTEXT,
                     activebackground=SURF1, activeforeground=BLUE)
            line.config(bg=BLUE if on else SURF0)
        if key == "enc" and hasattr(self, "enc_how"):
            info = CIPHER_INFO[self.enc_mode.get()]
            self.set_status("{}: {}.".format(info["full"], info["verdict"]), "info")
        elif key == "dec" and not self.get_text(self.dec_in).strip():
            self.set_status("Paste a ciphertext, or use → Test in Decrypt on the "
                            "Encrypt tab.", "info")
        elif key == "ana":
            self.set_status("Paste any text to see its fingerprint and letter chart.", "info")
            self.analyze_now()

    # ------------------------------------------------------------ ENCRYPT tab
    def _build_encrypt(self, body):
        # 1. cipher picker + crack-difficulty meter
        c1, _ = self.card(body, "1. Choose a cipher", YELLOW)
        grid, self.enc_chips, self.enc_restyle = self.chips(c1, MODES, self.enc_mode,
                                                            self.on_enc_mode, cols=4)
        grid.pack(fill="x")
        if not HAVE_CRYPTO:
            for m in ("Fernet", "Password"):
                self.enc_chips[m].config(state="disabled")
        mrow = tk.Frame(c1, bg=MANTLE)
        mrow.pack(fill="x", pady=(10, 3))
        self.label(mrow, "AI crack difficulty", fg=SUBTEXT).pack(side="left")
        self.meter_lbl = self.label(mrow, "", fg=TEXT, font=self.f_btn)
        self.meter_lbl.pack(side="right")
        self.meter = tk.Canvas(c1, height=8, bg=SURF0, highlightthickness=0, bd=0)
        self.meter.pack(fill="x")
        self.meter.bind("<Configure>", lambda e: self._draw_meter())
        self._meter_value = 0
        self.enc_how = self.label(c1, "", fg=SUBTEXT)
        self.enc_how.pack(fill="x", pady=(7, 0))
        self.auto_wrap(self.enc_how)

        # 2. key / rule (one sub-panel per kind of key, built once, shown as needed)
        c2, _ = self.card(body, "2. Key / rule", YELLOW)
        self.enc_keypanels = {}

        p = tk.Frame(c2, bg=MANTLE)
        self.enc_key_entry = self.entry(p, tk.StringVar(value=self.fernet_key), mono=True)
        self.enc_key_entry.config(state="readonly", fg=RED, font=self.f_mono_small)
        self.enc_key_entry.pack(fill="x", ipady=5)
        row = tk.Frame(p, bg=MANTLE)
        row.pack(fill="x", pady=(6, 0))
        for i, (txt, cmd) in enumerate((("❖ Copy key", self.copy_key),
                                        ("↻ New key", self.new_key),
                                        ("» Paste key", self.paste_key))):
            self.button(row, txt, cmd, "neutral", small=True).grid(
                row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
            row.grid_columnconfigure(i, weight=1, uniform="k")
        self.enc_keypanels["Fernet"] = p

        p = tk.Frame(c2, bg=MANTLE)
        row = tk.Frame(p, bg=MANTLE)
        row.pack(fill="x")
        self.enc_pw_entry = self.entry(row, self.enc_pw, show="•")
        self.enc_pw_entry.pack(side="left", fill="x", expand=True, ipady=5)
        tk.Checkbutton(row, text="show", variable=self.enc_show_pw, command=self._toggle_pw,
                       bg=MANTLE, fg=SUBTEXT, selectcolor=SURF0, activebackground=MANTLE,
                       activeforeground=TEXT, highlightthickness=0, bd=0,
                       font=self.f_small).pack(side="left", padx=(8, 0))
        hint = self.label(p, "Share the password privately. A random salt is stored "
                             "inside the output, so the same message never looks the same.")
        hint.pack(fill="x", pady=(6, 0))
        self.auto_wrap(hint)
        self.enc_keypanels["Password"] = p

        p = tk.Frame(c2, bg=MANTLE)
        row = tk.Frame(p, bg=MANTLE)
        row.pack(fill="x")
        self.label(row, "Shift", fg=SUBTEXT).pack(side="left")
        self.enc_shift_lbl = self.label(row, "+7", fg=GREEN, font=self.f_big)
        self.enc_shift_lbl.pack(side="right")
        self.slider(p, self.enc_shift, lambda v: self._on_enc_shift()).pack(fill="x", pady=(2, 0))
        self.enc_keypanels["Caesar"] = p

        p = tk.Frame(c2, bg=MANTLE)
        self.label(p, "Keyword (letters only)", fg=SUBTEXT).pack(fill="x")
        self.entry(p, self.enc_keyword).pack(fill="x", ipady=5, pady=(3, 0))
        self.enc_keypanels["Vigenère"] = p

        p = tk.Frame(c2, bg=MANTLE)
        self.enc_nokey = self.label(p, "", fg=SUBTEXT)
        self.enc_nokey.pack(fill="x")
        self.enc_keypanels["none"] = p

        # 3. message
        c3, head3 = self.card(body, "3. Your secret message", BLUE)
        self.enc_count = self.label(head3, "0 chars", fg=OVER0)
        self.enc_count.pack(side="right")
        tools = tk.Frame(c3, bg=MANTLE)
        tools.pack(fill="x", pady=(0, 6))
        self.button(tools, "» Paste", lambda: self.paste_into(self.enc_in),
                    "ghost", small=True).pack(side="left")
        self.button(tools, "✕ Clear", lambda: self.set_text(self.enc_in, ""),
                    "danger", small=True).pack(side="left", padx=(6, 0))
        self.enc_in = self.text_box(c3, height=4)
        self.enc_in.pack(fill="x")
        self.watch_text(self.enc_in, lambda: self._later("enc", 120, self.encrypt_now))

        # 4. output
        c4, head4 = self.card(body, "4. Encrypted output (live)", GREEN)
        self.enc_out_count = self.label(head4, "", fg=OVER0)
        self.enc_out_count.pack(side="right")
        self.enc_out = self.text_box(c4, height=4, mono=True, readonly=True,
                                     fg=GREEN, bg=CRUST, wrap="char")
        self.enc_out.pack(fill="x")

        # actions
        act = tk.Frame(body, bg=BG)
        act.pack(fill="x", pady=(0, 6))
        for c in range(2):
            act.grid_columnconfigure(c, weight=1, uniform="a")
        self.button(act, "❖ Copy ciphertext", self.copy_cipher, "neutral").grid(
            row=0, column=0, sticky="ew", padx=(0, 3), pady=3)
        self.button(act, "→ Test in Decrypt", self.send_to_decrypt, "primary").grid(
            row=0, column=1, sticky="ew", padx=(3, 0), pady=3)
        self.button(act, "★ Copy AI prompt (WITH key)",
                    lambda: self.copy_ai_prompt(True), "success").grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=3)
        self.button(act, "⚡ Copy AI blind challenge (NO key)",
                    lambda: self.copy_ai_prompt(False), "warn").grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=3)

    def on_enc_mode(self):
        mode = self.enc_mode.get()
        self.enc_restyle()
        info = CIPHER_INFO[mode]
        for p in self.enc_keypanels.values():
            p.pack_forget()
        panel = mode if mode in self.enc_keypanels else "none"
        if panel == "none":
            self.enc_nokey.config(text="No key needed for {} - anyone who knows the method "
                                       "can read it. That's the lesson.".format(mode))
        self.enc_keypanels[panel].pack(fill="x")
        self.enc_how.config(text=info["how"])
        self._update_meter()
        self.set_status("{}: {}.".format(info["full"], info["verdict"]), "info")
        self._status_from_cipher = False
        self.encrypt_now()

    def _update_meter(self):
        mode = self.enc_mode.get()
        if mode == "Password":
            value, text = password_strength(self.enc_pw.get())
        else:
            value, text = CIPHER_INFO[mode]["strength"], CIPHER_INFO[mode]["verdict"]
        self._meter_value = value
        self.meter_lbl.config(text=text, fg=meter_color(value))
        self._draw_meter()

    def _draw_meter(self):
        m = self.meter
        m.delete("all")
        w = m.winfo_width()
        fill_w = max(6, int(w * self._meter_value / 100))
        m.create_rectangle(0, 0, fill_w, 8, fill=meter_color(self._meter_value), width=0)

    def _toggle_pw(self):
        self.enc_pw_entry.config(show="" if self.enc_show_pw.get() else "•")

    def _on_password_typed(self):
        self._update_meter()
        self._later("enc", 450, self.encrypt_now)   # wait for a pause: key stretching is slow

    def _on_enc_shift(self):
        self.enc_shift_lbl.config(text="+{}".format(self.enc_shift.get()))
        self._later("enc", 30, self.encrypt_now)

    def encrypt_now(self):
        raw = self.get_text(self.enc_in)
        mode = self.enc_mode.get()
        self.enc_count.config(text="{} chars".format(len(raw)))
        out = ""
        if raw.strip():
            try:
                pw = self.enc_pw.get()
                if mode == "Password" and pw:
                    if pw != self._salt_pw:              # new password -> new salt
                        self._salt, self._salt_pw = os.urandom(16), pw
                    if not key_is_cached(pw, self._salt):
                        self.set_status("Stretching password into a key "
                                        "(600,000 PBKDF2 rounds)...", "info")
                        self.root.update_idletasks()
                out = encrypt_text(mode, raw, key=self.fernet_key, password=pw,
                                   salt=self._salt, shift=self.enc_shift.get(),
                                   keyword=self.enc_keyword.get())
                if self._status_from_cipher or mode == "Password":
                    self.set_status("{}: {}.".format(CIPHER_INFO[mode]["full"],
                                                     CIPHER_INFO[mode]["verdict"]), "info")
                    self._status_from_cipher = False
            except CipherError as e:
                self.set_status(str(e), "warn")
                self._status_from_cipher = True
        self.set_text(self.enc_out, out)
        self.enc_out_count.config(text="{} chars".format(len(out)) if out else "")

    def key_description(self, mode):
        if mode == "Fernet":
            return "Fernet key: " + self.fernet_key
        if mode == "Password":
            return ("Password: {}\n(key = PBKDF2-HMAC-SHA256, {:,} iterations, salt = the "
                    "base64url text between 'pw1.' and the next '.', then Fernet)"
                    ).format(self.enc_pw.get(), PBKDF2_ITERATIONS)
        if mode == "Caesar":
            s = self.enc_shift.get()
            return "Caesar shift: +{} (every letter moved {} places forward)".format(s, s)
        if mode == "Vigenère":
            return "Vigenère keyword: " + self.enc_keyword.get()
        return {"Atbash": "Rule: Atbash mirror alphabet (A<->Z, B<->Y, ...)",
                "Morse": "Rule: International Morse code, '/' = space",
                "Base64": "Rule: standard Base64 of UTF-8 text",
                "Hex": "Rule: hexadecimal bytes of UTF-8 text"}[mode]

    def copy_cipher(self):
        self.copy(self.get_text(self.enc_out), "✓ Ciphertext copied.")

    def copy_ai_prompt(self, with_key):
        ct = self.get_text(self.enc_out).strip()
        if not ct:
            self.set_status("Type a secret message first.", "warn")
            return
        mode = self.enc_mode.get()
        prompt = ai_prompt(mode, ct, self.key_description(mode), with_key)
        self.copy(prompt, "★ AI prompt copied (with key)." if with_key
                  else "⚡ Blind challenge copied - paste it into any AI chat.")

    def copy_key(self):
        self.copy(self.fernet_key, "✓ Fernet key copied. Keep it secret!")

    def _set_fernet_key(self, key):
        old = self.fernet_key
        self.fernet_key = key
        self.enc_key_entry.config(state="normal")
        self.enc_key_entry.delete(0, "end")
        self.enc_key_entry.insert(0, key)
        self.enc_key_entry.config(state="readonly")
        if self.dec_key.get().strip() in ("", old):   # don't overwrite a friend's key
            self.dec_key.set(key)
        self.encrypt_now()

    def new_key(self):
        self._set_fernet_key(new_fernet_key())
        self.set_status("↻ New key made. Old messages need the OLD key to open.", "ok")

    def paste_key(self):
        try:
            key = self.root.clipboard_get().strip()
            _fernet(key)                               # validates
        except tk.TclError:
            self.set_status("Clipboard is empty.", "warn")
            return
        except CipherError as e:
            self.set_status("Clipboard: " + str(e), "error")
            return
        self._set_fernet_key(key)
        self.set_status("✓ Using the pasted key - messages can now go to its owner.", "ok")

    def send_to_decrypt(self):
        ct = self.get_text(self.enc_out).strip()
        if not ct:
            self.set_status("Type a secret message first.", "warn")
            return
        self.dec_key.set(self.fernet_key)
        self.dec_pw.set(self.enc_pw.get())
        self.dec_keyword.set(self.enc_keyword.get() if self.enc_mode.get() == "Vigenère" else "")
        self.dec_shift.set(self.enc_shift.get())
        self.dec_mode.set("Auto")
        self.on_dec_mode(run=False)
        self.set_text(self.dec_in, ct)
        self.show_tab("dec")
        self.decrypt_now()

    # ------------------------------------------------------------ DECRYPT tab
    def _build_decrypt(self, body):
        c1, head1 = self.card(body, "1. Ciphertext", BLUE)
        tools = tk.Frame(c1, bg=MANTLE)
        tools.pack(fill="x", pady=(0, 6))
        self.button(tools, "» Paste", lambda: self.paste_into(self.dec_in),
                    "ghost", small=True).pack(side="left")
        self.button(tools, "← From Encrypt", self._dec_from_encrypt,
                    "ghost", small=True).pack(side="left", padx=(6, 0))
        self.button(tools, "✕ Clear", lambda: self.set_text(self.dec_in, ""),
                    "danger", small=True).pack(side="left", padx=(6, 0))
        self.dec_in = self.text_box(c1, height=4, mono=True, wrap="char")
        self.dec_in.pack(fill="x")
        self.watch_text(self.dec_in, lambda: self._later("dec", 250, self.decrypt_now))

        c2, _ = self.card(body, "2. Method & keys", YELLOW)
        grid, self.dec_chips, self.dec_restyle = self.chips(
            c2, ["Auto"] + MODES, self.dec_mode, self.on_dec_mode, cols=3)
        grid.pack(fill="x")
        self.dec_rows = {}
        holder = tk.Frame(c2, bg=MANTLE)
        holder.pack(fill="x", pady=(8, 0))
        for key, title, var, kwargs in (
                ("key", "Fernet key", self.dec_key, dict(mono=True)),
                ("pw", "Password", self.dec_pw, dict(show="•")),
                ("kw", "Vigenère keyword", self.dec_keyword, {})):
            r = tk.Frame(holder, bg=MANTLE)
            self.label(r, title, fg=SUBTEXT).pack(fill="x")
            e = self.entry(r, var, **kwargs)
            if key == "key":
                e.config(font=self.f_mono_small)
            e.pack(fill="x", ipady=4, pady=(2, 6))
            self.dec_rows[key] = r
        r = tk.Frame(holder, bg=MANTLE)
        top = tk.Frame(r, bg=MANTLE)
        top.pack(fill="x")
        self.label(top, "Shift to undo", fg=SUBTEXT).pack(side="left")
        self.dec_shift_lbl = self.label(top, "-7", fg=GREEN, font=self.f_big)
        self.dec_shift_lbl.pack(side="right")
        self.slider(r, self.dec_shift, lambda v: self._on_dec_shift()).pack(fill="x")
        self.dec_rows["shift"] = r
        self.dec_hint = self.label(holder, "", fg=SUBTEXT)
        self.auto_wrap(self.dec_hint)

        c3, _ = self.card(body, "3. Result", GREEN)
        self.dec_method_lbl = self.label(c3, "Waiting for ciphertext...", fg=SUBTEXT,
                                         font=self.f_h2)
        self.dec_method_lbl.pack(fill="x")
        self.auto_wrap(self.dec_method_lbl)
        self.dec_conf = tk.Canvas(c3, height=6, bg=SURF0, highlightthickness=0, bd=0)
        self.dec_conf.pack(fill="x", pady=(5, 7))
        self.dec_conf.bind("<Configure>", lambda e: self._draw_conf())
        self._conf_value = 0
        self.dec_out = self.text_box(c3, height=4, readonly=True, fg=GREEN, bg=CRUST)
        self.dec_out.pack(fill="x")
        self.button(c3, "❖ Copy result", lambda: self.copy(
            self.get_text(self.dec_out), "✓ Decrypted text copied."),
            "neutral", small=True).pack(anchor="e", pady=(6, 0))

        c4, _ = self.card(body, "4. Other guesses (ranked)", MAUVE)
        self.dec_list = self.text_box(c4, height=7, mono=True, readonly=True,
                                      fg=SUBTEXT, bg=CRUST, wrap="none")
        self.dec_list.config(font=self.f_mono_small)
        self.dec_list.pack(fill="x")
        how = self.label(c4, "How it guesses: every letter has an English probability "
                             "(e=12.7%, z=0.07%...). Each candidate's average "
                             "log-probability, plus a bonus for common words, is its score. "
                             "That's a unigram language model - the simplest NLP model.")
        how.pack(fill="x", pady=(6, 0))
        self.auto_wrap(how)

    def on_dec_mode(self, run=True):
        mode = self.dec_mode.get()
        self.dec_restyle()
        show = {"Auto": ["key", "pw", "kw"], "Fernet": ["key"], "Password": ["pw"],
                "Caesar": ["shift"], "Vigenère": ["kw"]}.get(mode, [])
        for r in self.dec_rows.values():
            r.pack_forget()
        self.dec_hint.pack_forget()
        for k in ("key", "pw", "kw", "shift"):
            if k in show:
                self.dec_rows[k].pack(fill="x")
        if mode == "Auto":
            self.dec_hint.config(text="Auto tries every method and ranks the results. "
                                      "Keys are optional - fill one in only if you have it.")
            self.dec_hint.pack(fill="x")
        elif not show:
            self.dec_hint.config(text="No key needed for {}.".format(mode))
            self.dec_hint.pack(fill="x")
        self._on_dec_shift(run=False)
        if run:
            self.decrypt_now()

    def _on_dec_shift(self, run=True):
        self.dec_shift_lbl.config(text="-{}".format(self.dec_shift.get()))
        if run:
            self._later("dec", 30, self.decrypt_now)

    def _dec_from_encrypt(self):
        ct = self.get_text(self.enc_out).strip()
        if not ct:
            self.set_status("The Encrypt tab has no output yet.", "warn")
            return
        self.set_text(self.dec_in, ct)

    def _draw_conf(self):
        c = self.dec_conf
        c.delete("all")
        if self._conf_value > 0:
            w = c.winfo_width()
            c.create_rectangle(0, 0, max(6, int(w * self._conf_value / 100)), 6,
                               fill=meter_color(self._conf_value), width=0)

    def _show_result(self, title, color, text, conf, others):
        self.dec_method_lbl.config(text=title, fg=color)
        self._conf_value = conf
        self._draw_conf()
        self.set_text(self.dec_out, text)
        self.set_text(self.dec_list, others)

    @staticmethod
    def _format_guesses(cands, limit=10, mark=None):
        lines = []
        for c in cands[:limit]:
            tag = "▶" if mark is not None and c.detail == mark else " "
            lines.append("{}{:>3}%  {:<10} {}".format(tag, c.percent, c.short(),
                                                    _preview(c.text, 48)))
        return "\n".join(lines)

    def decrypt_now(self):
        token = self.get_text(self.dec_in).strip()
        mode = self.dec_mode.get()
        if not token:
            self._show_result("Waiting for ciphertext...", SUBTEXT, "", 0, "")
            return
        key, pw, kw = self.dec_key.get(), self.dec_pw.get(), self.dec_keyword.get()
        try:
            if mode in ("Auto", "Password") and is_password_token(token) and pw:
                salt, _tok = parse_password_token(token)
                if not key_is_cached(pw, salt):
                    self.set_status("Stretching password into a key...", "info")
                    self.root.update_idletasks()
            if mode == "Auto":
                cands = auto_decrypt(token, key=key, password=pw, keyword=kw)
                best = cands[0]
                if best.certain:
                    title = "✓ {} - authenticated, 100% correct".format(best.method)
                elif best.percent < CONFIDENT_PCT:
                    title = ("Low confidence: no simple cipher fits. Maybe Vigenère without "
                             "its keyword, or a cipher this app doesn't know.")
                elif is_ambiguous(cands):
                    title = ("Ambiguous: short text, several readings look like English. "
                             "Best: {} - check the list below.".format(best.label()))
                elif best.method == "Plain text":
                    title = "This already looks like normal text (no cipher found)"
                else:
                    word = "High" if best.percent >= HIGH_PCT else "Medium"
                    title = "Best guess: {}  ·  {} confidence".format(best.label(), word)
                good = best.percent >= CONFIDENT_PCT
                self._show_result(title, GREEN if good else PEACH, best.text,
                                  best.percent, self._format_guesses(cands[1:]) or
                                  "(no other candidates)")
                self.set_status("Tried {} decodings; best: {}.".format(len(cands), best.label()),
                                "ok" if good else "warn")
            else:
                plain = decrypt_text(mode, token, key=key, password=pw,
                                     shift=self.dec_shift.get(), keyword=kw)
                others = ""
                if mode == "Caesar":
                    others = self._format_guesses(caesar_ranking(token), 25,
                                                  mark="shift {}".format(self.dec_shift.get()))
                cert = mode in ("Fernet", "Password")
                pct = 100 if cert else english_percent(english_score(plain))
                title = "✓ Decrypted with {}".format(mode) + (
                    " - authenticated" if cert else "  ·  English score {}%".format(pct))
                self._show_result(title, GREEN, plain, pct, others)
                self.set_status("✓ Decrypted with {}.".format(mode), "ok")
        except CipherError as e:
            self._show_result("✕ " + str(e), RED, "", 0, "")
            self.set_status(str(e), "error")

    # ------------------------------------------------------------ ANALYZE tab
    def _build_analyze(self, body):
        c1, _ = self.card(body, "Text to analyze", TEAL)
        tools = tk.Frame(c1, bg=MANTLE)
        tools.pack(fill="x", pady=(0, 6))
        self.button(tools, "» Paste", lambda: self.paste_into(self.ana_in),
                    "ghost", small=True).pack(side="left")
        self.button(tools, "← Encrypt output", lambda: self.set_text(
            self.ana_in, self.get_text(self.enc_out)), "ghost", small=True).pack(
            side="left", padx=(6, 0))
        self.button(tools, "← Decrypt input", lambda: self.set_text(
            self.ana_in, self.get_text(self.dec_in)), "ghost", small=True).pack(
            side="left", padx=(6, 0))
        self.ana_in = self.text_box(c1, height=4)
        self.ana_in.pack(fill="x")
        self.watch_text(self.ana_in, lambda: self._later("ana", 250, self.analyze_now))

        c2, _ = self.card(body, "Fingerprint", MAUVE)
        tiles = tk.Frame(c2, bg=MANTLE)
        tiles.pack(fill="x")
        self.ana_tiles = {}
        specs = [("chars", "Characters"), ("letters", "Letters A-Z"), ("unique", "Unique chars"),
                 ("entropy", "Entropy (bits/char)"), ("ic", "Index of coincidence"),
                 ("best", "Best guess")]
        for i, (key, cap) in enumerate(specs):
            t = tk.Frame(tiles, bg=SURF0, padx=8, pady=6)
            t.grid(row=i // 3, column=i % 3, sticky="nsew", padx=2, pady=2)
            tk.Label(t, text=cap, bg=SURF0, fg=SUBTEXT, font=self.f_small,
                     anchor="w").pack(fill="x")
            v = tk.Label(t, text="-", bg=SURF0, fg=TEXT, font=self.f_big, anchor="w")
            v.pack(fill="x")
            self.ana_tiles[key] = v
        for c in range(3):
            tiles.grid_columnconfigure(c, weight=1, uniform="t")
        ref = self.label(c2, "Reference: English IC ≈ {:.3f}, random letters ≈ {:.3f}. "
                             "Entropy: English text ≈ 3.5-4.5 bits/char; AES tokens climb "
                             "towards 6 (the maximum for 64 symbols) as they get longer."
                         .format(IC_ENGLISH, IC_RANDOM))
        ref.pack(fill="x", pady=(6, 0))
        self.auto_wrap(ref)

        c3, _ = self.card(body, "Letter frequency vs English", BLUE)
        legend = tk.Frame(c3, bg=MANTLE)
        legend.pack(fill="x", pady=(0, 4))
        tk.Label(legend, text="■ your text", bg=MANTLE, fg=BLUE,
                 font=self.f_small).pack(side="left")
        tk.Label(legend, text="▬ English", bg=MANTLE, fg=YELLOW,
                 font=self.f_small).pack(side="left", padx=(12, 0))
        self.chart = tk.Canvas(c3, height=170, bg=CRUST, highlightthickness=0, bd=0)
        self.chart.pack(fill="x")
        self.chart.bind("<Configure>", lambda e: self.draw_chart())
        self._freq = {c: 0.0 for c in string.ascii_lowercase}

        c4, _ = self.card(body, "What this tells you", GREEN)
        self.ana_verdict = self.label(c4, "", fg=TEXT, font=self.f_body)
        self.ana_verdict.pack(fill="x")
        self.auto_wrap(self.ana_verdict)
        tip = self.label(c4, "Try it: encrypt a long paragraph with Caesar, then with "
                             "Vigenère, and compare the charts. Caesar only slides the "
                             "bars sideways; Vigenère flattens them.")
        tip.pack(fill="x", pady=(8, 0))
        self.auto_wrap(tip)

    def analyze_now(self):
        stats = analyze_text(self.get_text(self.ana_in))
        t = self.ana_tiles
        t["chars"].config(text=str(stats["chars"]))
        t["letters"].config(text=str(stats["letters"]))
        t["unique"].config(text=str(stats["unique"]))
        t["entropy"].config(text="{:.2f}".format(stats["entropy"]))
        ic = stats["ic"]
        t["ic"].config(text="{:.3f}".format(ic) if stats["letters"] > 1 else "-",
                       fg=GREEN if ic >= 0.058 else YELLOW if ic >= 0.045 else TEXT)
        best = stats["best"]
        if best is None:
            t["best"].config(text="-")
        elif best.certain or best.percent >= CONFIDENT_PCT:
            t["best"].config(text=best.method)
        else:
            t["best"].config(text="Unknown")
        self.ana_verdict.config(text=stats["verdict"])
        self._freq = stats["freq"]
        self.draw_chart()

    def draw_chart(self):
        c = self.chart
        c.delete("all")
        w, h = max(c.winfo_width(), 260), int(c.cget("height"))
        left, bottom, top = 6, 18, 10
        slot = (w - 2 * left) / 26.0
        peak = max(max(self._freq.values()), max(EN_FREQ.values())) * 1.1
        usable = h - bottom - top
        for y_frac in (0.25, 0.5, 0.75):
            y = h - bottom - usable * y_frac
            c.create_line(left, y, w - left, y, fill=SURF0)
        for i, ch in enumerate(string.ascii_lowercase):
            x0 = left + i * slot + slot * 0.18
            x1 = left + (i + 1) * slot - slot * 0.18
            v = self._freq.get(ch, 0.0)
            if v > 0:
                y = h - bottom - usable * v / peak
                c.create_rectangle(x0, y, x1, h - bottom, fill=BLUE, width=0)
            ye = h - bottom - usable * EN_FREQ[ch] / peak
            c.create_line(x0 - 1, ye, x1 + 1, ye, fill=YELLOW, width=2)
            c.create_text((x0 + x1) / 2, h - bottom + 9, text=ch.upper(),
                          fill=SUBTEXT, font=self.f_small)


def main():
    root = tk.Tk()
    CryptoLabApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
