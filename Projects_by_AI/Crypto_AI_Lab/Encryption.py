"""
Crypto & AI Lab  -  encrypt, decrypt and crack messages (Pydroid 3 or desktop).

Tabs:
  Encrypt  - 8 ciphers, live output, copy-ready prompts to test an AI.
  Decrypt  - auto-detects the cipher and ranks every guess with a tiny
             English "language model" (letter frequencies + common words).
  Analyze  - letter-frequency chart, entropy and index of coincidence:
             the same features a cryptanalyst (or an ML model) would use.

Needs:  pip install cryptography   (only for the Fernet and Password modes;
        the other six ciphers work without it)

Your Fernet keys are saved in a small file named .crypto_ai_lab_key in your
home folder, so they stay the same between launches. The app shows the full
path under the key. Anyone who can read that file can read your Fernet messages.
"""

import base64
import binascii
import hashlib
import importlib.util
import math
import os
import queue
import re
import string
import sys
import threading
import time
import tkinter as tk
from collections import Counter
from tkinter import font as tkfont

# cryptography is loaded the first time it is needed (or in the background
# after start-up), so the window opens faster. Without it the app still runs;
# only the two AES modes are disabled.
HAVE_CRYPTO = importlib.util.find_spec("cryptography") is not None
_FERNET = None
_CRYPTO_ERROR = None


# =====================================================================
#  PART 1 - CIPHERS (plain functions, no GUI, easy to test)
# =====================================================================

class CipherError(Exception):
    """A problem we can explain to the user in one sentence."""


class NeedInput(CipherError):
    """Not really an error: the user still has to type or paste something."""


class WrongKey(CipherError):
    """A valid key, just not the one this message was locked with."""


MODES = ["Fernet", "Password", "Caesar", "Vigenère",
         "Atbash", "Morse", "Base64", "Hex"]

# strength = rough "how hard for an AI to crack" score, 0..100
CIPHER_INFO = {
    "Fernet":   dict(full="Fernet (AES-128 + HMAC)", strength=100,
                     verdict="Infeasible without the key",
                     how="Uses your saved 44-character key. The output changes on "
                         "every keystroke because of a random IV - that is normal."),
    "Password": dict(full="Password-based AES (PBKDF2 + Fernet)", strength=None,
                     verdict="Depends on your password",
                     how="Your password is stretched into a key with 600,000 PBKDF2 "
                         "rounds, in the background. Only as strong as the password."),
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

PBKDF2_ITERATIONS = 600000   # OWASP Password Storage Cheat Sheet value for PBKDF2-HMAC-SHA256
PW_PREFIX = "pw1."
_KEY_CACHE = {}              # (password, salt) -> key: each password is stretched only once

_LOWER, _UPPER = string.ascii_lowercase, string.ascii_uppercase
_CAESAR = [str.maketrans(_LOWER + _UPPER,
                         _LOWER[s:] + _LOWER[:s] + _UPPER[s:] + _UPPER[:s])
           for s in range(26)]


def caesar(text, shift):
    """Move every A-Z letter `shift` places (str.translate runs in C: fast)."""
    return text.translate(_CAESAR[shift % 26])


def vigenere(text, keyword, decrypt=False):
    shifts = [ord(c) - 97 for c in keyword.lower() if "a" <= c <= "z"]
    if not shifts:
        raise NeedInput("The Vigenère keyword needs at least one letter (A-Z).")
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


_ATBASH = str.maketrans(_LOWER + _UPPER, _LOWER[::-1] + _UPPER[::-1])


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
        raise NeedInput("Nothing to decode.")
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
        raise NeedInput("Nothing to decode.")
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


# ---- Fernet keys: find and repair them in whatever was pasted -------

KEY_CHARS = set(string.ascii_letters + string.digits + "-_")
_KEY_CHARS_LOOSE = KEY_CHARS | set("+/")     # standard-Base64 letters get converted
_ZERO_WIDTH = dict.fromkeys((0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x00AD), None)  # invisible
_KEY_RE = re.compile(r"(?<![A-Za-z0-9_+/-])[A-Za-z0-9_+/-]{43}(?:=|(?![A-Za-z0-9_+/=-]))")


def _looks_random(key):
    """Real keys mix upper and lower case with digits or - _ (a 43-letter run of
    plain words does not)."""
    return (any(c.islower() for c in key) and any(c.isupper() for c in key)
            and any(c.isdigit() or c in "-_+/" for c in key))


def new_fernet_key():
    """Same format as Fernet.generate_key(): 32 random bytes, URL-safe Base64."""
    return base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")


def _repair_key(candidate):
    """'+' '/' -> '-' '_' and put back the '=' that phone copying often drops."""
    body = candidate.replace("+", "-").replace("/", "_").rstrip("=")
    if len(body) != 43:
        return None
    key = body + "="
    try:
        return key if len(base64.urlsafe_b64decode(key)) == 32 else None
    except (binascii.Error, ValueError):
        return None


def normalize_fernet_key(raw):
    """Return the Fernet key inside `raw`: a bare key, 'Fernet key: ...', or a
    whole AI prompt. Repairs a missing '=', spaces, line breaks and invisible
    characters. Raises NeedInput/CipherError saying exactly what is wrong."""
    text = raw.translate(_ZERO_WIDTH)
    compact = "".join(text.split())
    body = compact.rstrip("=")
    if body and set(body) <= _KEY_CHARS_LOOSE:
        found = [compact] if len(body) == 43 else []     # just a key (maybe line-wrapped)
    else:                                                 # a key inside other text
        found = ([k for k in _KEY_RE.findall(text) if _looks_random(k)] or
                 [k for k in _KEY_RE.findall(compact) if _looks_random(k)])
    keys = []
    for cand in found:
        key = _repair_key(cand)
        if key and key not in keys:
            keys.append(key)
    if len(keys) == 1:
        return keys[0]
    if len(keys) > 1:
        raise CipherError("That text has {} different keys in it - paste just "
                          "one.".format(len(keys)))
    raise _key_problem(compact, len(text.split()))


def _key_problem(compact, words=1):
    """Explain why `compact` (the paste without spaces) is not a usable key."""
    if not compact:
        return NeedInput("Paste the Fernet key (44 characters, ends with '=').")
    if compact.startswith(PW_PREFIX):
        return CipherError("That's a password-locked message, not a key. Choose "
                           "Password and type the password instead.")
    if compact.startswith("gAAAAA") and len(compact) > 60:
        return CipherError("That's an encrypted message, not a key. The key is the "
                           "44-character code that ends with '='.")
    body = compact.rstrip("=")
    bad = sorted(set(body) - _KEY_CHARS_LOOSE)
    if bad and (len(compact) > 50 or words > 2):
        return CipherError("No complete 44-character key found in that text. Copy "
                           "just the key (the Copy key button is safest).")
    if bad:
        return CipherError("A Fernet key can't contain {}. Copy the key again (the "
                           "Copy key button is safest).".format(
                               " ".join(repr(c) for c in bad[:6])))
    if len(body) < 43:
        return NeedInput("Key too short: {} of 44 characters - part is missing. "
                         "Finger-selecting often misses the ends; copy it "
                         "again.".format(len(compact)))
    return CipherError("Key too long: {} characters, but a Fernet key has 44. "
                       "Paste only the key.".format(len(compact)))


# ---- Fernet / password messages: find them, repair lost padding ------

_TOKEN_RE = re.compile(r"gAAAAA[A-Za-z0-9_+/-]*=*")
_PW_RE = re.compile(r"pw1\.([A-Za-z0-9_-]+)\.(gAAAAA[A-Za-z0-9_+/-]*=*)")


def _repad(token):
    token = token.rstrip("=")
    return token + "=" * (-len(token) % 4)


def _token_ok(token):
    """Fernet layout: 0x80, 8-byte time, 16-byte IV, 16*n bytes data, 32-byte HMAC."""
    try:
        raw = base64.urlsafe_b64decode(token)
    except (binascii.Error, ValueError):
        return False
    return raw[:1] == b"\x80" and len(raw) >= 73 and (len(raw) - 57) % 16 == 0


def _both_forms(text):
    t = text.translate(_ZERO_WIDTH)
    return t, "".join(t.split())       # the 2nd form re-joins line-wrapped tokens


def find_fernet_token(text):
    """The Fernet token inside `text` (with lost '=' padding put back), or None.
    Raises CipherError when a token is there but damaged."""
    t, compact = _both_forms(text)
    seen = _TOKEN_RE.findall(t) + _TOKEN_RE.findall(compact)
    for tok in seen:
        tok = _repad(tok)
        if _token_ok(tok):
            return tok
    longest = max(seen, key=len) if seen else ""
    if len(longest) >= 24:
        raise CipherError("This looks like a Fernet message (starts with gAAAAA) but "
                          "it is damaged or cut off ({} characters). Copy the whole "
                          "message again.".format(len(longest)))
    return None


def _b64u(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def find_password_token(text):
    """(salt, token) of a 'pw1.' password message inside `text`, or None.
    Raises CipherError when one is there but damaged."""
    t, compact = _both_forms(text)
    if PW_PREFIX not in compact:
        return None
    matches = _PW_RE.findall(t) + _PW_RE.findall(compact)
    for salt_part, tok in matches:
        tok = _repad(tok)
        try:
            salt = _unb64u(salt_part)
        except (binascii.Error, ValueError):
            continue
        if len(salt) == 16 and _token_ok(tok):
            return salt, tok
    if matches or compact.startswith(PW_PREFIX):
        raise CipherError("This password message is damaged or cut off. Copy the "
                          "whole message again (it starts with 'pw1.').")
    return None


# ---- Password -> key (slow on purpose) -------------------------------

def key_is_cached(password, salt):
    return (password, salt) in _KEY_CACHE


def derive_key(password, salt):
    """PBKDF2-HMAC-SHA256 -> Fernet key. hashlib lets other threads run while
    it works, so the GUI calls this from a background thread (no freezing)."""
    ck = (password, salt)
    key = _KEY_CACHE.get(ck)
    if key is None:
        # "surrogatepass": a half emoji from an old Tk still gives a stable key
        raw = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8", "surrogatepass"),
                                  salt, PBKDF2_ITERATIONS, 32)
        key = base64.urlsafe_b64encode(raw)
        while len(_KEY_CACHE) >= 32:
            _KEY_CACHE.pop(next(iter(_KEY_CACHE)), None)    # forget the oldest
        _KEY_CACHE[ck] = key
    return key


# ---- Fernet (AES) ----------------------------------------------------

def _crypto():
    """The cryptography.fernet module, imported on first use."""
    global _FERNET, _CRYPTO_ERROR
    if _FERNET is None:
        if not HAVE_CRYPTO:
            raise CipherError("Fernet and Password modes need:  pip install cryptography")
        if _CRYPTO_ERROR is None:
            try:
                from cryptography import fernet
                _FERNET = fernet
            except Exception as e:   # installed but broken (e.g. a wrong build)
                _CRYPTO_ERROR = "The cryptography package failed to load: {}".format(e)
        if _FERNET is None:
            raise CipherError(_CRYPTO_ERROR)
    return _FERNET


def warm_up_crypto():
    """Import cryptography and run one tiny encryption: the first use sets up
    its AES/HMAC engine, which is slow. Called in a background thread at start."""
    try:
        f = _crypto().Fernet(new_fernet_key().encode("ascii"))
        f.decrypt(f.encrypt(b"warm-up"))
    except Exception:            # never matters: the real call reports problems
        pass


def fernet_encrypt(text, key):
    f = _crypto().Fernet(normalize_fernet_key(key).encode("ascii"))
    return f.encrypt(text.encode("utf-8")).decode("ascii")


def fernet_open(text, keys):
    """Open a Fernet message with the first key that works.
    `keys`: one key or a list of keys. Returns (plaintext, key_used)."""
    crypto = _crypto()
    if find_password_token(text):
        raise CipherError("This message is password-locked: choose Password (or "
                          "Auto) and type the password.")
    token = find_fernet_token(text)
    if token is None:
        raise CipherError("This is not a Fernet message (those start with gAAAAA).")
    usable, problems = [], []
    for k in ([keys] if isinstance(keys, str) else keys):
        try:
            k = normalize_fernet_key(k)
        except CipherError as e:
            if k.strip():
                problems.append(e)
            continue
        if k not in usable:
            usable.append(k)
    if not usable:
        if problems:
            raise problems[0]           # say what is wrong with the key that was given
        raise NeedInput("Fernet message found. Paste its key in the Fernet key box - "
                        "without the key nobody can read it.")
    for k in usable:
        try:
            plain = crypto.Fernet(k.encode("ascii")).decrypt(token.encode("ascii"))
        except crypto.InvalidToken:
            continue
        return _bytes_to_text(plain), k
    raise WrongKey("Wrong key: this message was locked with a different key. If "
                   "someone else encrypted it, paste THEIR key.")


def fernet_decrypt(text, key):
    return fernet_open(text, key)[0]


def password_encrypt(text, password, salt):
    crypto = _crypto()
    if not password:
        raise NeedInput("Type a password in box 2 first.")
    token = crypto.Fernet(derive_key(password, salt)).encrypt(text.encode("utf-8"))
    return PW_PREFIX + _b64u(salt) + "." + token.decode("ascii")


def password_decrypt(text, password):
    crypto = _crypto()
    found = find_password_token(text)
    if not found:
        raise CipherError("Not a password message (those start with 'pw1.').")
    salt, token = found
    if not password:
        raise NeedInput("Password-locked message: type the password to open it.")
    try:
        plain = crypto.Fernet(derive_key(password, salt)).decrypt(token.encode("ascii"))
    except crypto.InvalidToken:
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
    try:
        return _encrypt(mode, text, key, password, salt, shift, keyword)
    except UnicodeEncodeError:
        raise CipherError("Your message has a broken character (half of an emoji?). "
                          "Delete it and try again.")


def _encrypt(mode, text, key, password, salt, shift, keyword):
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

_PUNCT = ".,'!?-:;\"()0123456789"
_LOGP = {}                                  # character -> log-probability
for _c, _p in EN_FREQ.items():
    _LOGP[_c] = _LOGP[_c.upper()] = math.log(0.80 * _p)
_LOGP[" "] = math.log(0.16)
for _c in "\n\r\t":
    _LOGP[_c] = math.log(0.02)
for _c in _PUNCT:
    _LOGP[_c] = math.log(0.03 / len(_PUNCT))
_LOGP_OTHER = math.log(0.0005)
_LOGP_BAD = math.log(1e-6)
_WORD_RE = re.compile(r"[a-z]+")
SCORE_SAMPLE = 3000          # judging the first 3000 characters is plenty, and fast


def english_score(text):
    """Higher = more English-like. Typical English ~ -2.5, random letters ~ -4.
    Counts each distinct character once (Counter runs in C), so long texts
    stay fast even on a phone."""
    if not text:
        return -20.0
    sample = text[:SCORE_SAMPLE]
    total = 0.0
    for ch, n in Counter(sample).items():
        lp = _LOGP.get(ch)
        if lp is None:
            lp = _LOGP_OTHER if ch.isprintable() else _LOGP_BAD
        total += n * lp
    score = total / len(sample)
    words = _WORD_RE.findall(sample.lower())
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
    if find_password_token(t):
        return [Candidate("Password", "PBKDF2 + AES", password_decrypt(t, password), True)]
    if find_fernet_token(t):
        return [Candidate("Fernet", "AES key", fernet_open(t, key)[0], True)]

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
            aes = bool(find_password_token(stripped) or find_fernet_token(stripped))
        except CipherError:
            aes = True               # a damaged AES message is still AES
        if aes:
            best = Candidate("AES", "", "", certain=True)
            lines.append("AES token detected. Its characters are effectively random "
                         "(high entropy), so letter statistics reveal nothing. "
                         "Only the key/password opens it.")
        else:
            ranked = auto_decrypt(stripped)
            best = ranked[0] if ranked else None
            if best and best.method in ("Base64", "Hex", "Morse"):
                lines.append("Looks like {} - an encoding, not encryption. Decoded it "
                             "reads: \"{}\"".format(best.method, _preview(best.text, 60)))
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
            if best and best.percent >= CONFIDENT_PCT:
                lines.append("Best guess: {}  ->  \"{}\"  (English score {}%)".format(
                    best.label(), _preview(best.text, 60), best.percent))
            elif best:
                lines.append("No simple cipher fits well (best try: {} at {}%). It may "
                             "be Vigenère without its keyword, or something this app "
                             "doesn't know.".format(best.label(), best.percent))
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
#  PART 4 - SAVED KEYS AND BACKGROUND WORK (no drawing here)
# =====================================================================

KEY_FILE_NAME = ".crypto_ai_lab_key"
MAX_SAVED_KEYS = 8


def key_file_path():
    """In your home folder. On Android (Pydroid 3) that folder is private to the
    app, so other apps can't read the key. Never written to shared storage."""
    home = os.path.expanduser("~")
    if home and home != "~" and os.path.isdir(home) and os.access(home, os.W_OK):
        return os.path.join(home, KEY_FILE_NAME)
    return None


class KeyRing:
    """Your current Fernet key plus a few older (or friends') keys, saved
    between launches. Decrypt tries all of them, so old messages still open."""

    def __init__(self, path=None):
        self.path = path
        self.keys = []
        self.saved = False

    @classmethod
    def load(cls, path=None):
        ring = cls(path if path is not None else key_file_path())
        if ring.path and os.path.exists(ring.path):
            try:
                with open(ring.path, encoding="utf-8") as f:
                    for line in f:
                        try:
                            key = normalize_fernet_key(line)
                        except CipherError:
                            continue          # comment line or damaged line
                        if key not in ring.keys:
                            ring.keys.append(key)
            except OSError:
                pass
        if not ring.keys:
            ring.keys.append(new_fernet_key())
        del ring.keys[MAX_SAVED_KEYS:]
        ring.save()
        return ring

    @property
    def current(self):
        return self.keys[0]

    def use(self, key):
        """Encrypt with `key` from now on (the previous key is kept)."""
        if key in self.keys:
            self.keys.remove(key)
        self.keys.insert(0, key)
        del self.keys[MAX_SAVED_KEYS:]
        return self.save()

    def remember(self, key):
        """Keep a key that opened a message (e.g. a friend's) for next time."""
        if key not in self.keys:
            self.keys.insert(1, key)
            del self.keys[MAX_SAVED_KEYS:]
            self.save()

    def save(self):
        """Write a new file, then swap it in: a crash mid-write can't lose your keys.
        The file is created readable by you only (mode 600)."""
        self.saved = False
        if not self.path:
            return False
        tmp = self.path + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write("# Crypto & AI Lab - the first key is your current key. "
                        "Keep this file secret!\n")
                f.write("\n".join(self.keys) + "\n")
            os.replace(tmp, self.path)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
            self.saved = True
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return self.saved


class KeyWorker:
    """Runs the slow password -> key step in a background thread, so the
    window (and the phone keyboard) never freeze. Only the newest request
    waits in line; older ones are dropped."""

    def __init__(self, root, on_ready):
        self.root, self.on_ready = root, on_ready
        self.busy = None              # (password, salt) being worked on
        self.waiting = None
        self.failed = None            # a job that raised; the caller shows the error
        self.results = queue.Queue()
        self.polling = False

    def request(self, password, salt):
        job = (password, salt)
        if key_is_cached(password, salt) or job in (self.busy, self.failed):
            return
        if self.busy is None:
            self._start(job)
        else:
            self.waiting = job

    def _start(self, job):
        self.busy = job
        threading.Thread(target=self._run, args=job, daemon=True).start()
        if not self.polling:
            self.polling = True
            self.root.after(40, self._poll)

    def _run(self, password, salt):
        try:
            derive_key(password, salt)
        except Exception:
            pass                      # not cached -> _poll marks the job as failed
        finally:
            self.results.put(True)

    def _poll(self):
        finished = False
        while True:
            try:
                self.results.get_nowait()
                finished = True
            except queue.Empty:
                break
        if finished:
            if self.busy and not key_is_cached(*self.busy):
                self.failed = self.busy
            self.busy = None
            job, self.waiting = self.waiting, None
            if job and not key_is_cached(*job):
                self._start(job)          # polling is still on, so no 2nd timer
        if self.busy is None:
            self.polling = False
        else:
            try:
                self.root.after(40, self._poll)
            except tk.TclError:           # window already closed
                self.polling = False
        if finished:
            self.on_ready()


# =====================================================================
#  PART 5 - GUI
# =====================================================================

# Catppuccin Mocha palette
BG, MANTLE, CRUST = "#1e1e2e", "#181825", "#11111b"
SURF0, SURF1, SURF2 = "#313244", "#45475a", "#585b70"
OVER0, SUBTEXT, TEXT = "#6c7086", "#a6adc8", "#cdd6f4"
BLUE, LAVENDER, GREEN = "#89b4fa", "#b4befe", "#a6e3a1"
YELLOW, PEACH, RED, MAUVE, TEAL = "#f9e2af", "#fab387", "#f38ba8", "#cba6f7", "#94e2d5"

BUTTON_STYLES = {            # kind -> (background, text, pressed/hover)
    "primary": (BLUE, CRUST, LAVENDER),
    "success": (GREEN, CRUST, "#c6f0c2"),
    "warn":    (PEACH, CRUST, "#fcd0b0"),
    "neutral": (SURF1, TEXT, SURF2),
    "ghost":   (SURF0, TEXT, SURF1),
    "danger":  (SURF0, RED, SURF1),
}
STATUS_COLORS = {"info": BLUE, "ok": GREEN, "warn": PEACH, "error": RED}


def _detect_android():
    if hasattr(sys, "getandroidapilevel"):
        return True
    if "ANDROID_ROOT" in os.environ or "ANDROID_DATA" in os.environ:
        return True
    where = ((sys.executable or "") + " " + (sys.prefix or "")).lower()
    return "pydroid" in where or "/data/user/" in where or "/data/data/" in where


IS_ANDROID = _detect_android()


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
        self._pending = 0
        self._drag_job = None

    def _sync(self, event=None):
        w = self.canvas.winfo_width()
        self.canvas.itemconfigure(self._win, width=w)
        h = max(self.body.winfo_reqheight(), self.canvas.winfo_height())
        self.canvas.configure(scrollregion=(0, 0, w, h))

    def scroll(self, pixels):
        self.canvas.yview_scroll(int(pixels), "units")

    def add_keyboard_room(self, height):
        """Empty space at the bottom, so any box can be scrolled above a phone keyboard."""
        tk.Frame(self.body, bg=BG, height=height).pack(side="bottom", fill="x")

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
        self._pending = 0

    def _drag_move(self, e):
        # Many touch events arrive per second; redraw at most once per frame.
        self._pending += e.y_root - self._drag_y
        self._drag_y = e.y_root
        if self._drag_job is None:
            self._drag_job = self.after(25, self._apply_drag)

    def _apply_drag(self):
        self._drag_job = None
        dy, self._pending = self._pending, 0
        if dy:
            self.scroll(-dy)

    def show_widget(self, widget, prefer_top=False):
        """Scroll so `widget` is visible. prefer_top moves it to the upper part
        of the page, where a phone keyboard can't cover it."""
        try:
            self.update_idletasks()
            view_h = self.canvas.winfo_height()
            total = max(1, self.body.winfo_reqheight(), view_h)
            top = self.canvas.canvasy(0)
            y = widget.winfo_rooty() - self.body.winfo_rooty()
            h = widget.winfo_height()
        except tk.TclError:
            return
        if prefer_top:
            if top <= y <= top + view_h * 0.35:
                return
            target = y - view_h * 0.10
        elif y < top + 8:
            target = y - 8
        elif y + h > top + view_h - 8:
            target = min(y - 8, y + h - view_h + 8)
        else:
            return
        self.canvas.yview_moveto(max(0.0, target) / total)


class CryptoLabApp:
    def __init__(self, root, ring=None):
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
        self._built = set()           # tabs are built the first time you open them
        self._inputs = set()          # editable boxes (for the phone keyboard helpers)
        self._status = None
        self._enc_memo = self._dec_memo = self._ana_memo = None
        self._enc_waiting = self._dec_waiting = False
        self._enc_problem = False
        self._had_focus = False
        self._max_h = self._last_w = 0
        self._kb_open = False
        self._new_key_tap = 0.0
        self.ring = ring if ring is not None else KeyRing.load()
        self._salt, self._salt_pw = os.urandom(16), None
        self.worker = KeyWorker(root, self._on_key_ready)

        # shared state (survives tab switches)
        self.enc_mode = tk.StringVar(value="Fernet" if HAVE_CRYPTO else "Caesar")
        self.enc_shift = tk.IntVar(value=7)
        self.enc_pw = tk.StringVar()
        self.enc_keyword = tk.StringVar(value="LEMON")
        self.dec_mode = tk.StringVar(value="Auto")
        self.dec_key = tk.StringVar(value=self.ring.current)
        self.dec_pw = tk.StringVar()
        self.dec_keyword = tk.StringVar()
        self.dec_shift = tk.IntVar(value=7)

        self._build_header()
        self._build_status()      # packed at the bottom before the pages so it stays visible
        self._build_tabs()
        self.page_host = tk.Frame(root, bg=BG)
        self.page_host.pack(fill="both", expand=True)
        self.pages = {name: ScrollPage(self.page_host) for name in ("enc", "dec", "ana")}

        root.bind_all("<MouseWheel>", self._on_wheel)
        root.bind_all("<Button-4>", self._on_wheel)
        root.bind_all("<Button-5>", self._on_wheel)
        if IS_ANDROID:
            root.bind("<Configure>", self._on_root_resize, add="+")

        self.enc_pw.trace_add("write", lambda *a: self._on_password_typed())
        self.enc_keyword.trace_add("write", lambda *a: self._later("enc", 150, self.encrypt_now))
        self.dec_key.trace_add("write", lambda *a: self._on_dec_key_changed())
        self.dec_pw.trace_add("write", lambda *a: self._later("dec", 600, self.decrypt_now))
        self.dec_keyword.trace_add("write", lambda *a: self._later("dec", 300, self.decrypt_now))

        self.current = None
        self.show_tab("enc")
        self.on_enc_mode()
        if not HAVE_CRYPTO:
            self.set_status("Fernet/Password need:  pip install cryptography  "
                            "(other ciphers work now).", "warn")
        elif not self.ring.saved:
            self.set_status("Couldn't save your key on this device - copy it "
                            "somewhere safe.", "warn")

    # ------------------------------------------------------------ helpers
    def _later(self, name, ms, fn):
        """Debounce: run fn once the user pauses for `ms` milliseconds."""
        job = self._jobs.pop(name, None)
        if job:
            self.root.after_cancel(job)

        def run():
            self._jobs.pop(name, None)
            fn()
        self._jobs[name] = self.root.after(ms, run)

    def close(self):
        for job in list(self._jobs.values()):
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        self._jobs.clear()
        self.root.destroy()

    def set_status(self, msg, kind="info"):
        if self._status == (msg, kind):
            return
        self._status = (msg, kind)
        self.status_dot.config(fg=STATUS_COLORS.get(kind, BLUE))
        self.status_lbl.config(text=msg, fg=TEXT if kind == "info" else STATUS_COLORS[kind])

    def button(self, parent, text, cmd, kind="neutral", small=False):
        bg, fg, hover = BUTTON_STYLES[kind]
        b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg,
                      # on a touch screen the "mouse" stays where you tapped, so a
                      # hover colour would stick; give a short flash instead
                      activebackground=bg if IS_ANDROID else hover,
                      activeforeground=fg, relief="flat", bd=0, highlightthickness=0,
                      font=self.f_small if small else self.f_btn,
                      padx=10, pady=5 if small else 9, takefocus=0)
        if IS_ANDROID:
            b.bind("<ButtonPress-1>", lambda e: b.config(bg=hover), add="+")
            b.bind("<ButtonRelease-1>",
                   lambda e: b.after(120, lambda: b.config(bg=bg)), add="+")
        return b

    def card(self, parent, title, accent=BLUE):
        inner = tk.Frame(parent, bg=MANTLE, padx=10, pady=8, highlightthickness=1,
                         highlightbackground=SURF0, highlightcolor=SURF0)
        inner.pack(fill="x", pady=(0, 10))
        head = tk.Frame(inner, bg=MANTLE)
        head.pack(fill="x", pady=(0, 7))
        tk.Frame(head, bg=accent, width=4, height=16).pack(side="left", padx=(0, 8))
        tk.Label(head, text=title, bg=MANTLE, fg=TEXT, font=self.f_h2).pack(side="left")
        return inner, head

    def label(self, parent, text="", fg=SUBTEXT, font=None, **kw):
        return tk.Label(parent, text=text, bg=kw.pop("bg", MANTLE), fg=fg,
                        font=font or self.f_small, justify="left", anchor="w", **kw)

    def auto_wrap(self, lbl, slack=4):
        """Wrap a label to the width its parent really gives it (the parent's
        padding and border are subtracted, so no words are cut off at the edge)."""
        parent = lbl.master

        def px(widget, option):
            try:
                return int(float(str(widget.cget(option))))
            except (tk.TclError, ValueError):
                return 0
        used = (2 * (px(parent, "padx") + px(parent, "highlightthickness") + px(parent, "bd"))
                + 2 * px(lbl, "padx") + slack)
        parent.bind("<Configure>",
                    lambda e: lbl.config(wraplength=max(80, e.width - used)), add="+")

    def text_box(self, parent, height, mono=False, readonly=False, fg=TEXT, bg=SURF0, wrap="word"):
        t = tk.Text(parent, height=height, bg=bg, fg=fg, insertbackground=TEXT,
                    font=self.f_mono if mono else self.f_body, relief="flat", bd=0,
                    wrap=wrap, padx=8, pady=6, undo=not readonly,
                    highlightthickness=1, highlightbackground=SURF1, highlightcolor=BLUE,
                    selectbackground=SURF2, selectforeground=TEXT)
        if readonly:
            t.config(state="disabled", takefocus=0)
        else:
            self._register_input(t)
        return t

    def entry(self, parent, var, mono=False, show=""):
        e = tk.Entry(parent, textvariable=var, show=show, bg=SURF0, fg=TEXT,
                     insertbackground=TEXT, relief="flat", bd=0,
                     font=self.f_mono if mono else self.f_body,
                     highlightthickness=1, highlightbackground=SURF1, highlightcolor=BLUE)
        self._register_input(e)
        return e

    def field(self, parent, title, var, show="", mono=False, extra=()):
        """Title row (with small buttons on the right) + entry box."""
        box = tk.Frame(parent, bg=MANTLE)
        top = tk.Frame(box, bg=MANTLE)
        top.pack(fill="x")
        self.label(top, title, fg=SUBTEXT).pack(side="left")
        e = self.entry(box, var, mono=mono, show=show)
        for text, cmd in reversed(extra):
            self.button(top, text, cmd, "ghost", small=True).pack(side="right", padx=(4, 0))
        if show:
            flag = tk.BooleanVar(value=False)
            tk.Checkbutton(top, text="show", variable=flag,
                           command=lambda: e.config(show="" if flag.get() else show),
                           bg=MANTLE, fg=SUBTEXT, selectcolor=SURF0, activebackground=MANTLE,
                           activeforeground=TEXT, highlightthickness=0, bd=0,
                           font=self.f_small, takefocus=0).pack(side="right", padx=(4, 0))
        e.pack(fill="x", ipady=6, pady=(3, 0))
        return box, e

    def shift_control(self, parent, var, on_change, undo=False):
        """'Shift +7' with a slider and big -/+ buttons (sliders are fiddly on phones)."""
        box = tk.Frame(parent, bg=MANTLE)
        top = tk.Frame(box, bg=MANTLE)
        top.pack(fill="x")
        self.label(top, "Shift to undo" if undo else "Shift", fg=SUBTEXT).pack(side="left")
        value = self.label(top, "", fg=GREEN, font=self.f_big)
        value.pack(side="right")
        row = tk.Frame(box, bg=MANTLE)
        row.pack(fill="x", pady=(2, 0))

        def refresh():
            value.config(text=("-{}" if undo else "+{}").format(var.get()))

        def changed(*_):
            refresh()
            on_change()

        def step(d):
            var.set(min(25, max(1, var.get() + d)))
            changed()

        self.button(row, "−", lambda: step(-1), "ghost").pack(side="left")
        tk.Scale(row, from_=1, to=25, orient="horizontal", variable=var, command=changed,
                 bg=BLUE, fg=TEXT, troughcolor=SURF0, activebackground=LAVENDER,
                 highlightthickness=0, bd=0, showvalue=False, sliderrelief="flat",
                 sliderlength=30, width=18, takefocus=0).pack(
            side="left", fill="x", expand=True, padx=8)
        self.button(row, "+", lambda: step(1), "ghost").pack(side="left")
        refresh()
        return box, refresh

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
        """Fire on ANY change (typing, paste menu, programmatic insert)."""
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
                bg = BLUE if on else SURF0
                b.config(bg=bg, fg=CRUST if on else TEXT,
                         activebackground=bg if IS_ANDROID else (LAVENDER if on else SURF1),
                         activeforeground=CRUST if on else TEXT)

        for i, name in enumerate(options):
            b = tk.Button(grid, text=name, command=lambda n=name: pick(n), relief="flat",
                          bd=0, highlightthickness=0, font=self.f_chip, pady=8,
                          disabledforeground=OVER0, takefocus=0)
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
        self.set_status(msg, "ok")

    def clipboard(self):
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            self.set_status("Clipboard is empty.", "warn")
            return None

    def paste_into(self, widget):
        clip = self.clipboard()
        if clip is None:
            return
        self.set_text(widget, clip)     # <<Modified>> triggers the live update
        self.set_status("Pasted {} characters.".format(len(clip)), "ok")

    def paste_var(self, var, strip_all=True):
        clip = self.clipboard()
        if clip is None:
            return
        var.set(clip.strip() if strip_all else clip.strip("\r\n"))
        self.set_status("Pasted.", "ok")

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

    # ------------------------------------------------- phone keyboard helpers
    def _register_input(self, widget):
        self._inputs.add(widget)
        widget.bind("<FocusIn>",
                    lambda e: self._later("reveal", 300, lambda: self._reveal(widget)), add="+")
        if IS_ANDROID:
            widget.bind("<ButtonPress-1>", lambda e: self._remember_focus(widget), add="+")
            widget.bind("<ButtonRelease-1>", lambda e: self._tap_input(widget), add="+")

    def _focused(self):
        try:
            return self.root.focus_get()
        except (KeyError, tk.TclError):
            return None

    def _remember_focus(self, widget):
        self._had_focus = self._focused() is widget

    def _tap_input(self, widget):
        # Tapping a box that already has focus makes no new FocusIn event, so the
        # keyboard may not come back after you hid it. Re-focus to make one.
        if self._had_focus and not self._kb_open:
            self.root.focus_set()
        widget.focus_set()

    def _reveal(self, widget):
        page = self.pages.get(self.current)
        if page is None or not str(widget).startswith(str(page.body) + "."):
            return                          # the box is on another tab now
        try:
            if widget.winfo_ismapped():
                page.show_widget(widget, prefer_top=IS_ANDROID)
        except tk.TclError:
            pass

    def _on_root_resize(self, event):
        """Android: the window shrinks when the keyboard opens (on most phones)."""
        if event.widget is not self.root:
            return
        if event.width != self._last_w:          # rotated: start measuring again
            self._last_w, self._max_h = event.width, event.height
        self._max_h = max(self._max_h, event.height)
        kb_open = event.height < self._max_h * 0.85
        if kb_open == self._kb_open:
            return
        self._kb_open = kb_open
        focused = self._focused()
        if focused not in self._inputs:
            return
        if kb_open:
            self._later("reveal", 200, lambda: self._reveal(focused))
        else:
            self.root.focus_set()   # keyboard closed: drop focus so the next tap opens it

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
                          relief="flat", bd=0, highlightthickness=0, font=self.f_tab,
                          pady=9, takefocus=0)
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

    def _ensure_page(self, key):
        """Build a tab the first time it is opened (faster start-up)."""
        if key in self._built:
            return
        self._built.add(key)
        page = self.pages[key]
        {"enc": self._build_encrypt, "dec": self._build_decrypt,
         "ana": self._build_analyze}[key](page.body)
        if IS_ANDROID:
            page.add_keyboard_room(int(self.root.winfo_screenheight() * 0.4))
        page.enable_drag()
        if key == "dec":
            self.on_dec_mode(run=False)
            self._update_key_hint()

    def show_tab(self, key):
        self._ensure_page(key)
        if self.current != key and self._focused() in self._inputs:
            # a hidden box would keep the focus; then tapping it later makes no
            # FocusIn event and the phone keyboard may not appear
            self.root.focus_set()
        for name, page in self.pages.items():
            if name != key:
                page.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        self.current = key
        for name, (b, line) in self.tab_widgets.items():
            on = name == key
            b.config(bg=SURF0 if on else BG, fg=BLUE if on else SUBTEXT,
                     activebackground=SURF0 if on else BG, activeforeground=BLUE)
            line.config(bg=BLUE if on else SURF0)
        if key == "enc" and hasattr(self, "enc_how"):
            self._cipher_status()
        elif key == "dec" and not self.get_text(self.dec_in).strip():
            self.set_status("Paste an encrypted message, or use → Test in Decrypt on "
                            "the Encrypt tab.", "info")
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
        self.enc_key_lbl = tk.Label(p, text=self.ring.current, bg=SURF0, fg=RED,
                                    font=self.f_mono_small, anchor="w", justify="left",
                                    padx=8, pady=7)
        self.enc_key_lbl.pack(fill="x")
        self.auto_wrap(self.enc_key_lbl)
        row = tk.Frame(p, bg=MANTLE)
        row.pack(fill="x", pady=(6, 0))
        for i, (txt, cmd) in enumerate((("❖ Copy key", self.copy_key),
                                        ("↻ New key", self.new_key),
                                        ("» Paste key", self.paste_key))):
            self.button(row, txt, cmd, "neutral", small=True).grid(
                row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
            row.grid_columnconfigure(i, weight=1, uniform="k")
        self.enc_key_note = self.label(p, "", fg=SUBTEXT)
        self.enc_key_note.pack(fill="x", pady=(6, 0))
        self.auto_wrap(self.enc_key_note)
        self.enc_keypanels["Fernet"] = p
        self._refresh_key_note()

        p = tk.Frame(c2, bg=MANTLE)
        _box, self.enc_pw_entry = self.field(p, "Password", self.enc_pw, show="•")
        _box.pack(fill="x")
        self.enc_pw_entry.bind("<Return>", lambda e: self.encrypt_now())
        hint = self.label(p, "Share the password privately. A random salt is stored "
                             "inside the output, so the same message never looks the same.")
        hint.pack(fill="x", pady=(6, 0))
        self.auto_wrap(hint)
        self.enc_keypanels["Password"] = p

        p = tk.Frame(c2, bg=MANTLE)
        box, self._enc_shift_refresh = self.shift_control(
            p, self.enc_shift, lambda: self._later("enc", 40, self.encrypt_now))
        box.pack(fill="x")
        self.enc_keypanels["Caesar"] = p

        p = tk.Frame(c2, bg=MANTLE)
        box, self.enc_kw_entry = self.field(p, "Keyword (letters only)", self.enc_keyword)
        box.pack(fill="x")
        self.enc_keypanels["Vigenère"] = p

        p = tk.Frame(c2, bg=MANTLE)
        self.enc_nokey = self.label(p, "", fg=SUBTEXT)
        self.enc_nokey.pack(fill="x")
        self.auto_wrap(self.enc_nokey)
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
        self.watch_text(self.enc_in, lambda: self._later("enc", 150, self.encrypt_now))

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

    def _cipher_status(self):
        info = CIPHER_INFO[self.enc_mode.get()]
        self.set_status("{}: {}.".format(info["full"], info["verdict"]), "info")

    def _refresh_key_note(self):
        n = len(self.ring.keys)
        if self.ring.saved:
            text = ("Saved in {} - it stays the same next time. Decrypt also tries your "
                    "{} saved key{}.".format(self.ring.path, n, "" if n == 1 else "s"))
            self.enc_key_note.config(text=text, fg=SUBTEXT)
        else:
            self.enc_key_note.config(text="Not saved (no writable folder) - copy the key "
                                          "somewhere safe before closing.", fg=PEACH)

    def on_enc_mode(self):
        mode = self.enc_mode.get()
        self.enc_restyle()
        focused = self._focused()
        for p in self.enc_keypanels.values():
            if focused is not None and str(focused).startswith(str(p) + "."):
                self.root.focus_set()        # don't leave focus in a hidden box
            p.pack_forget()
        panel = mode if mode in self.enc_keypanels else "none"
        if panel == "none":
            self.enc_nokey.config(text="No key needed for {} - anyone who knows the method "
                                       "can read it. That's the lesson.".format(mode))
        self.enc_keypanels[panel].pack(fill="x")
        self.enc_how.config(text=CIPHER_INFO[mode]["how"])
        self._update_meter()
        self._cipher_status()
        self._enc_problem = False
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

    def _on_password_typed(self):
        if "enc" in self._built:
            self._update_meter()
        self._later("enc", 700, self.encrypt_now)   # wait for a pause before the slow step

    def encrypt_now(self):
        if "enc" not in self._built:
            return
        raw = self.get_text(self.enc_in)
        mode = self.enc_mode.get()
        pw = self.enc_pw.get()
        if mode == "Password" and pw and pw != self._salt_pw:
            self._salt, self._salt_pw = os.urandom(16), pw      # new password -> new salt
        memo = (mode, raw, self.ring.current,
                (pw, self._salt) if mode == "Password" else None,
                self.enc_shift.get() if mode == "Caesar" else None,
                self.enc_keyword.get() if mode == "Vigenère" else None)
        if memo == self._enc_memo:
            return                       # nothing changed: skip the work
        self._enc_memo = memo
        self.enc_count.config(text="{} chars".format(len(raw)))
        self._enc_waiting = False
        out = ""
        slow = (mode == "Password" and pw and HAVE_CRYPTO and not key_is_cached(pw, self._salt)
                and (pw, self._salt) != self.worker.failed)
        if slow:
            self.worker.request(pw, self._salt)   # starts now, even before a message
        if raw.strip():
            try:
                if slow:
                    self._enc_waiting = True
                    self._enc_memo = None
                    self.set_text(self.enc_out, "… making a key from your password "
                                                "(600,000 rounds) …")
                    self.enc_out_count.config(text="")
                    self.set_status("Making a key from your password in the background - "
                                    "the app stays usable.", "info")
                    self._enc_problem = True
                    return
                out = encrypt_text(mode, raw, key=self.ring.current, password=pw,
                                   salt=self._salt, shift=self.enc_shift.get(),
                                   keyword=self.enc_keyword.get())
                if self._enc_problem:
                    self._cipher_status()
                    self._enc_problem = False
            except CipherError as e:
                self.set_status(str(e), "warn" if isinstance(e, NeedInput) else "error")
                self._enc_problem = True
        self.set_text(self.enc_out, out)
        self.enc_out_count.config(text="{} chars".format(len(out)) if out else "")

    def _on_key_ready(self):
        if self._enc_waiting:
            self._enc_memo = None
            self.encrypt_now()
        if self._dec_waiting:
            self._dec_memo = None
            self.decrypt_now()

    def key_description(self, mode):
        if mode == "Fernet":
            return "Fernet key: " + self.ring.current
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

    def _ready_output(self):
        if self._enc_waiting:
            self.set_status("Still making the key from your password - one moment.", "warn")
            return ""
        return self.get_text(self.enc_out).strip()

    def copy_cipher(self):
        ct = self._ready_output()
        if ct or not self._enc_waiting:
            self.copy(ct, "✓ Ciphertext copied.")

    def copy_ai_prompt(self, with_key):
        ct = self._ready_output()
        if not ct:
            if not self._enc_waiting:
                self.set_status("Type a secret message first.", "warn")
            return
        mode = self.enc_mode.get()
        prompt = ai_prompt(mode, ct, self.key_description(mode), with_key)
        self.copy(prompt, "★ AI prompt copied (with key)." if with_key
                  else "⚡ Blind challenge copied - paste it into any AI chat.")

    def copy_key(self):
        self.copy(self.ring.current, "✓ Fernet key copied. Keep it secret!")

    def _use_key(self, key):
        old = self.ring.current
        self.ring.use(key)
        self.enc_key_lbl.config(text=key)
        self._refresh_key_note()
        if self.dec_key.get().strip() in ("", old):   # don't overwrite a friend's key
            self.dec_key.set(key)
        self.encrypt_now()

    def new_key(self):
        now = time.monotonic()
        if now - self._new_key_tap > 4:
            self._new_key_tap = now
            self.set_status("Tap ↻ New key again to confirm. Friends will need the new "
                            "key for new messages (your old key stays saved).", "warn")
            return
        self._new_key_tap = 0.0
        self._use_key(new_fernet_key())
        self.set_status("↻ New key made. Your old key is still saved, so old "
                        "messages still open in Decrypt.", "ok")

    def paste_key(self):
        clip = self.clipboard()
        if clip is None:
            return
        try:
            key = normalize_fernet_key(clip)
        except CipherError as e:
            self.set_status("Clipboard: " + str(e), "error")
            return
        self._use_key(key)
        self.set_status("✓ Now encrypting with the pasted key (your previous key is "
                        "kept for decrypting).", "ok")

    def send_to_decrypt(self):
        ct = self._ready_output()
        if not ct:
            if not self._enc_waiting:
                self.set_status("Type a secret message first.", "warn")
            return
        self._ensure_page("dec")
        self.dec_key.set(self.ring.current)
        self.dec_pw.set(self.enc_pw.get())
        self.dec_keyword.set(self.enc_keyword.get() if self.enc_mode.get() == "Vigenère" else "")
        self.dec_shift.set(self.enc_shift.get())
        self._dec_shift_refresh()
        self.dec_mode.set("Auto")
        self.on_dec_mode(run=False)
        self.set_text(self.dec_in, ct)
        self.show_tab("dec")
        self.decrypt_now()

    # ------------------------------------------------------------ DECRYPT tab
    def _build_decrypt(self, body):
        c1, _ = self.card(body, "1. Encrypted message", BLUE)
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
        self.watch_text(self.dec_in, lambda: self._later("dec", 300, self.decrypt_now))

        c2, _ = self.card(body, "2. Method & keys", YELLOW)
        grid, self.dec_chips, self.dec_restyle = self.chips(
            c2, ["Auto"] + MODES, self.dec_mode, self.on_dec_mode, cols=3)
        grid.pack(fill="x")
        holder = tk.Frame(c2, bg=MANTLE)
        holder.pack(fill="x", pady=(8, 0))
        self.dec_rows = {}
        box, e = self.field(holder, "Fernet key", self.dec_key, mono=True,
                            extra=(("» Paste", self.paste_dec_key),
                                   ("↺ My key", self.use_my_key)))
        e.config(font=self.f_mono_small)
        self.dec_key_hint = self.label(box, "", fg=SUBTEXT)
        self.dec_key_hint.pack(fill="x", pady=(3, 0))
        self.auto_wrap(self.dec_key_hint)
        self.dec_rows["key"] = box
        box, _e = self.field(holder, "Password", self.dec_pw, show="•",
                             extra=(("» Paste", lambda: self.paste_var(self.dec_pw, False)),))
        self.dec_rows["pw"] = box
        box, _e = self.field(holder, "Vigenère keyword", self.dec_keyword,
                             extra=(("» Paste", lambda: self.paste_var(self.dec_keyword)),))
        self.dec_rows["kw"] = box
        box, self._dec_shift_refresh = self.shift_control(
            holder, self.dec_shift, lambda: self._later("dec", 60, self.decrypt_now), undo=True)
        self.dec_rows["shift"] = box
        self.dec_hint = self.label(holder, "", fg=SUBTEXT)
        self.auto_wrap(self.dec_hint)

        c3, _ = self.card(body, "3. Result", GREEN)
        self.dec_method_lbl = self.label(c3, "Waiting for an encrypted message...",
                                         fg=SUBTEXT, font=self.f_h2)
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
                             "log-probability, plus a bonus for common words, is its "
                             "score. That's a unigram language model - the simplest NLP model.")
        how.pack(fill="x", pady=(6, 0))
        self.auto_wrap(how)

    def on_dec_mode(self, run=True):
        if "dec" not in self._built:
            return
        mode = self.dec_mode.get()
        self.dec_restyle()
        show = {"Auto": ["key", "pw", "kw"], "Fernet": ["key"], "Password": ["pw"],
                "Caesar": ["shift"], "Vigenère": ["kw"]}.get(mode, [])
        focused = self._focused()
        for k, r in self.dec_rows.items():
            if k not in show and focused is not None and str(focused).startswith(str(r) + "."):
                self.root.focus_set()
            r.pack_forget()
        self.dec_hint.pack_forget()
        for k in ("key", "pw", "kw", "shift"):
            if k in show:
                self.dec_rows[k].pack(fill="x", pady=(0, 8))
        if mode == "Auto":
            self.dec_hint.config(text="Auto tries every method and ranks the results. "
                                      "Your saved keys are tried automatically; fill a box "
                                      "only if you have that key.")
            self.dec_hint.pack(fill="x")
        elif not show:
            self.dec_hint.config(text="No key needed for {}.".format(mode))
            self.dec_hint.pack(fill="x")
        self._dec_shift_refresh()
        if run:
            self.decrypt_now()

    def paste_dec_key(self):
        clip = self.clipboard()
        if clip is None:
            return
        try:
            key = normalize_fernet_key(clip)
        except CipherError as e:
            self.dec_key.set(clip.strip())
            self.set_status("Clipboard: " + str(e), "warn" if isinstance(e, NeedInput) else "error")
            return
        self.dec_key.set(key)
        cleaned = key != clip.strip()
        self.set_status("✓ Key pasted" + (" and cleaned up (extra text, spaces or the "
                                               "missing '=' fixed)." if cleaned else "."), "ok")

    def use_my_key(self):
        self.dec_key.set(self.ring.current)
        self.set_status("Using your current key.", "info")

    def _on_dec_key_changed(self):
        self._update_key_hint()
        self._later("dec", 400, self.decrypt_now)

    def _update_key_hint(self):
        if "dec" not in self._built:
            return
        raw = self.dec_key.get()
        if not raw.strip():
            self.dec_key_hint.config(text="Empty - your saved keys will be tried.", fg=SUBTEXT)
            return
        try:
            key = normalize_fernet_key(raw)
        except NeedInput as e:
            self.dec_key_hint.config(text=str(e), fg=PEACH)
            return
        except CipherError as e:
            self.dec_key_hint.config(text=str(e), fg=RED)
            return
        whose = (" (your current key)" if key == self.ring.current else
                 " (one of your saved keys)" if key in self.ring.keys else "")
        fixed = "" if key == raw.strip() else " - cleaned up automatically"
        self.dec_key_hint.config(text="✓ Valid key" + whose + fixed, fg=GREEN)

    def _box_key(self):
        try:
            return normalize_fernet_key(self.dec_key.get())
        except CipherError:
            return None

    def _decrypt_keys(self, text):
        """Keys to try, best first: key box, a key inside the pasted text
        (e.g. a whole AI prompt), then every saved key."""
        keys = []
        box = self._box_key()
        if box:
            keys.append(box)
        try:
            keys.append(normalize_fernet_key(text))
        except CipherError:
            pass
        keys += self.ring.keys
        return list(dict.fromkeys(keys))   # drop repeats, keep the order

    def _fix_swapped_boxes(self, t, key_raw):
        """A key pasted in the message box (and maybe the message in the key box)."""
        compact = "".join(t.split())
        if len(compact) > 50:
            return False
        try:
            key = normalize_fernet_key(compact)
        except CipherError:
            return False
        if not _looks_random(key):
            return False
        try:
            b64_decode(compact)
            return False                 # readable Base64 text, not a key
        except CipherError:
            pass
        try:
            msg_in_key_box = bool(find_password_token(key_raw) or find_fernet_token(key_raw))
        except CipherError:
            msg_in_key_box = True
        self.dec_key.set(key)
        if msg_in_key_box:
            self.set_text(self.dec_in, key_raw.strip())
            self.set_status("The key and the message were in each other's boxes - "
                            "I swapped them.", "ok")
        else:
            self.set_text(self.dec_in, "")
            self.set_status("That was a key, so I moved it to the Fernet key box. Now "
                            "paste the encrypted message.", "ok")
        return True

    def _dec_from_encrypt(self):
        ct = self._ready_output()
        if not ct:
            if not self._enc_waiting:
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

    def _show_problem(self, msg, error=True):
        self._show_result(("✕ " if error else "") + msg, RED if error else PEACH, "", 0, "")
        self.set_status(msg, "error" if error else "warn")

    @staticmethod
    def _format_guesses(cands, limit=10, mark=None):
        lines = []
        for c in cands[:limit]:
            tag = "▶" if mark is not None and c.detail == mark else " "
            lines.append("{}{:>3}%  {:<10} {}".format(tag, c.percent, c.short(),
                                                    _preview(c.text, 48)))
        return "\n".join(lines)

    def _fernet_opened(self, plain, used):
        box = self._box_key()
        note = ""
        if used != box:
            note = (" with your key" if used == self.ring.current else
                    " with one of your saved keys" if used in self.ring.keys else
                    " with the key found in the pasted text")
        if used not in self.ring.keys:
            self.ring.remember(used)
            note += " (key saved for next time)"
        self._show_result("✓ Fernet message - opened and verified", GREEN, plain, 100, "")
        self.set_status("✓ Decrypted" + note + ".", "ok")

    def decrypt_now(self):
        if "dec" not in self._built:
            return
        t = self.get_text(self.dec_in).strip()
        mode = self.dec_mode.get()
        key_raw, pw, kw = self.dec_key.get(), self.dec_pw.get(), self.dec_keyword.get()
        shift = self.dec_shift.get()
        memo = (t, mode, key_raw, pw, kw, shift, tuple(self.ring.keys))
        if memo == self._dec_memo:
            return                       # nothing changed: skip the work
        self._dec_memo = memo
        self._dec_waiting = False
        if not t:
            self._show_result("Waiting for an encrypted message...", SUBTEXT, "", 0, "")
            return
        if mode in ("Auto", "Fernet") and self._fix_swapped_boxes(t, key_raw):
            return                       # the boxes changed; that triggers a new run
        try:
            if mode in ("Auto", "Password") and pw:
                found = find_password_token(t) if HAVE_CRYPTO else None
                if (found and not key_is_cached(pw, found[0])
                        and (pw, found[0]) != self.worker.failed):
                    self._dec_waiting = True
                    self._dec_memo = None
                    self.worker.request(pw, found[0])
                    self._show_result("… Making a key from the password "
                                      "(600,000 rounds)", BLUE, "", 0, "")
                    self.set_status("Unlocking in the background - the app stays usable.",
                                    "info")
                    return
            if mode == "Auto":
                self._decrypt_auto(t, pw, kw)
            elif mode == "Fernet":
                plain, used = fernet_open(t, self._decrypt_keys(t))
                self._fernet_opened(plain, used)
            else:
                plain = decrypt_text(mode, t, password=pw, shift=shift, keyword=kw)
                others = ""
                if mode == "Caesar":
                    others = self._format_guesses(caesar_ranking(t), 25,
                                                  mark="shift {}".format(shift))
                cert = mode == "Password"
                pct = 100 if cert else english_percent(english_score(plain))
                title = "✓ Decrypted with {}".format(mode) + (
                    " - verified" if cert else "  ·  English score {}%".format(pct))
                self._show_result(title, GREEN, plain, pct, others)
                self.set_status("✓ Decrypted with {}.".format(mode), "ok")
        except WrongKey as e:
            raw = key_raw.strip()
            problem = None
            if raw:
                try:
                    normalize_fernet_key(raw)
                except CipherError as ke:
                    problem = str(ke)
            self._show_problem("Key box: " + problem if problem else str(e), error=True)
        except NeedInput as e:
            self._show_problem(str(e), error=False)
        except CipherError as e:
            self._show_problem(str(e), error=True)

    def _decrypt_auto(self, t, pw, kw):
        if find_password_token(t):
            plain = password_decrypt(t, pw)
            self._show_result("✓ Password message - opened and verified", GREEN,
                              plain, 100, "")
            self.set_status("✓ Decrypted with the password.", "ok")
            return
        if find_fernet_token(t):
            plain, used = fernet_open(t, self._decrypt_keys(t))
            self._fernet_opened(plain, used)
            return
        cands = auto_decrypt(t, keyword=kw)
        best = cands[0]
        if best.percent < CONFIDENT_PCT:
            title = ("Low confidence: no simple cipher fits. Maybe Vigenère without its "
                     "keyword, or a cipher this app doesn't know.")
        elif is_ambiguous(cands):
            title = ("Ambiguous: short text, several readings look like English. "
                     "Best: {} - check the list below.".format(best.label()))
        elif best.method == "Plain text":
            title = "This already looks like normal text (no cipher found)"
        else:
            word = "High" if best.percent >= HIGH_PCT else "Medium"
            title = "Best guess: {}  ·  {} confidence".format(best.label(), word)
        good = best.percent >= CONFIDENT_PCT
        self._show_result(title, GREEN if good else PEACH, best.text, best.percent,
                          self._format_guesses(cands[1:]) or "(no other candidates)")
        self.set_status("Tried {} decodings; best: {}.".format(len(cands), best.label()),
                        "ok" if good else "warn")

    # ------------------------------------------------------------ ANALYZE tab
    def _build_analyze(self, body):
        c1, _ = self.card(body, "Text to analyze", TEAL)
        tools = tk.Frame(c1, bg=MANTLE)
        tools.pack(fill="x", pady=(0, 6))
        self.button(tools, "» Paste", lambda: self.paste_into(self.ana_in),
                    "ghost", small=True).pack(side="left")
        self.button(tools, "← Encrypt output", lambda: self.set_text(
            self.ana_in, self.get_text(self.enc_out) if not self._enc_waiting else ""),
            "ghost", small=True).pack(side="left", padx=(6, 0))
        self.button(tools, "← Decrypt input", lambda: self.set_text(
            self.ana_in, self.get_text(self.dec_in) if "dec" in self._built else ""),
            "ghost", small=True).pack(side="left", padx=(6, 0))
        self.ana_in = self.text_box(c1, height=4)
        self.ana_in.pack(fill="x")
        self.watch_text(self.ana_in, lambda: self._later("ana", 300, self.analyze_now))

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
            cap_lbl = tk.Label(t, text=cap, bg=SURF0, fg=SUBTEXT, font=self.f_small,
                               anchor="w", justify="left")
            cap_lbl.pack(fill="x")
            self.auto_wrap(cap_lbl)          # narrow phones: wrap instead of cutting off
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
        if "ana" not in self._built:
            return
        text = self.get_text(self.ana_in)
        if text == self._ana_memo:
            return
        self._ana_memo = text
        stats = analyze_text(text)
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
    if HAVE_CRYPTO:      # load it while you read the screen, not on your first key press
        root.after(400, lambda: threading.Thread(target=warm_up_crypto, daemon=True).start())
    root.mainloop()


if __name__ == "__main__":
    main()
