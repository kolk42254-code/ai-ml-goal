"""Tests for the cipher logic in Encryption.py (no window opens).

Run:  python test_encryption.py      (or: pytest test_encryption.py)
"""

import os
import random
import string
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import Encryption as E  # noqa: E402

SAMPLES = [
    "Hello world",
    "meet me at the park tonight",
    "The quick brown fox jumps over the lazy dog.",
    "Attack at dawn!",
    "line one\nline two",            # multi-line: the old app failed on this
    "Python 3 is fun :)",
    "tree",
]


def test_round_trip_every_mode():
    key = E.new_fernet_key()
    salt = os.urandom(16)
    for mode in E.MODES:
        for text in SAMPLES + ["Ünïcödé ✓ text"]:
            ct = E.encrypt_text(mode, text, key=key, password="s3cret!", salt=salt,
                                shift=7, keyword="LEMON")
            back = E.decrypt_text(mode, ct, key=key, password="s3cret!", shift=7,
                                  keyword="LEMON")
            # Morse has no lowercase; letters without a Morse code are kept as-is
            if mode == "Morse":
                expected = "".join(c.upper() if c.upper() in E.MORSE else c for c in text)
            else:
                expected = text
            assert back == expected, (mode, text, ct, back)


def test_caesar_and_vigenere_known_answers():
    assert E.caesar("Hello, World", 3) == "Khoor, Zruog"
    assert E.vigenere("ATTACKATDAWN", "LEMON") == "LXFOPVEFRNHR"   # classic textbook example
    assert E.atbash("abcXYZ") == "zyxCBA"
    assert E.morse_encode("SOS hi") == "... --- ... / .... .."


def test_auto_detect_finds_the_message():
    makers = {
        "Caesar": lambda t: E.caesar(t, 7),
        "Atbash": E.atbash,
        "Base64": E.b64_encode,
        "Hex": E.hex_encode,
        "Morse": E.morse_encode,
        "Vigenère": lambda t: E.vigenere(t, "LEMON"),
    }
    for text in SAMPLES:
        for name, make in makers.items():
            kw = "LEMON" if name == "Vigenère" else ""
            best = E.auto_decrypt(make(text), keyword=kw)[0]
            want = text.upper() if name == "Morse" else text
            assert best.text == want, (name, text, best.label(), best.text)


def test_old_false_positive_fixed():
    # Old app decoded Caesar('tree', +7) = 'ayll' as Base64 -> 'k)e'
    best = E.auto_decrypt("ayll")[0]
    assert best.text == "tree" and best.method == "Caesar", best.label()


def test_two_letter_messages_are_flagged_ambiguous():
    for ct in (E.caesar("hi", 7), E.atbash("hi"), E.caesar("Ok", 7)):
        cands = E.auto_decrypt(ct)
        assert E.is_ambiguous(cands), ct


def test_unknown_cipher_gets_low_confidence():
    # Vigenère WITHOUT the keyword: no candidate is right, so the app must not sound sure
    for text, kw in (("Meet me at the old library at seven", "QWERTY"),
                     ("Machine learning needs a lot of good data", "ZEBRAS"),
                     ("Bring snacks and water for the long walk", "KITE")):
        best = E.auto_decrypt(E.vigenere(text, kw))[0]
        assert best.percent < E.CONFIDENT_PCT, (text, best.label(), best.percent)


def test_plain_english_is_recognised():
    best = E.auto_decrypt("see you at the station at noon")[0]
    assert best.method == "Plain text", best.label()


def test_fernet_errors_are_explained():
    token = E.fernet_encrypt("hi", E.new_fernet_key())
    assert E.looks_like_fernet(token)
    for key, words in (("", "key"), (E.new_fernet_key(), "Wrong key"), ("abc", "not a valid")):
        try:
            E.auto_decrypt(token, key=key)
            raise AssertionError("should have failed")
        except E.CipherError as e:
            assert words in str(e), str(e)


def test_password_mode():
    salt = os.urandom(16)
    ct = E.password_encrypt("top secret", "correct horse", salt)
    assert ct.startswith("pw1.")
    assert E.auto_decrypt(ct, password="correct horse")[0].text == "top secret"
    for pw, words in (("", "type the password"), ("wrong", "Wrong password")):
        try:
            E.password_decrypt(ct, pw)
            raise AssertionError("should have failed")
        except E.CipherError as e:
            assert words in str(e), str(e)
    try:
        E.password_decrypt(ct[:20], "correct horse")
        raise AssertionError("should have failed")
    except E.CipherError as e:
        assert "broken" in str(e), str(e)


def test_password_strength_order():
    weak = E.password_strength("password")[0]
    fair = E.password_strength("tiger42x")[0]
    strong = E.password_strength("Gr8-Lunar!Tide#2026")[0]
    assert weak < fair < strong, (weak, fair, strong)


def test_strict_decoders_reject_junk():
    for fn, bad in ((E.b64_decode, "abc"), (E.b64_decode, "ab c!"),
                    (E.hex_decode, "xyz"), (E.hex_decode, "abc"),
                    (E.hex_decode, "ff fe")):          # valid hex, not text
        try:
            fn(bad)
            raise AssertionError((fn.__name__, bad))
        except E.CipherError:
            pass


def test_analysis_features():
    english = ("It was the best of times, it was the worst of times, it was the age "
               "of wisdom, it was the age of foolishness, it was the epoch of belief")
    plain = E.analyze_text(english)
    shifted = E.analyze_text(E.caesar(english, 5))
    vig = E.analyze_text(E.vigenere(english, "CRYPTOGRAPHY"))
    assert abs(plain["ic"] - shifted["ic"]) < 1e-12      # Caesar keeps the IC exactly
    assert plain["ic"] > 0.058 and vig["ic"] < plain["ic"]
    assert abs(sum(plain["freq"].values()) - 1) < 1e-9
    assert plain["best"].method == "Plain text"
    assert shifted["best"].label() == "Caesar (shift 5)"


def test_english_score_separates_text_from_noise():
    random.seed(0)
    noise = "".join(random.choice(string.ascii_lowercase + " ") for _ in range(60))
    assert E.english_score("the cat sat on the mat and looked at me") > E.english_score(noise) + 1


def test_source_is_bmp_safe():
    # Older Tk (8.6 before 8.6.10) crashes on characters above U+FFFF (most emoji).
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Encryption.py")
    with open(path, encoding="utf-8") as f:
        bad = [c for c in f.read() if ord(c) > 0xFFFF]
    assert not bad, bad


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS", name)
        except Exception as e:      # show every failure, keep going
            failed += 1
            print("FAIL", name, "->", repr(e))
    print("\n{} passed, {} failed".format(len(tests) - failed, failed))
    sys.exit(1 if failed else 0)
