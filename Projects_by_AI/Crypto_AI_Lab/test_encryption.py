"""Tests for the cipher logic in Encryption.py (no window opens).

Run:  python test_encryption.py      (or: pytest test_encryption.py)
"""

import base64
import os
import random
import stat
import string
import sys
import tempfile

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
    assert E.find_fernet_token(token) == token
    for key, words in (("", "Paste its key"), (E.new_fernet_key(), "Wrong key"),
                       ("abc", "too short"), (token, "not a key")):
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
        assert "damaged" in str(e), str(e)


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


KEY = E.new_fernet_key()


def test_key_is_found_and_repaired():
    """The phone-copy mistakes that caused "not a valid Fernet key"."""
    bare = KEY.rstrip("=")
    std_b64 = KEY.replace("-", "+").replace("_", "/")
    prompt = E.ai_prompt("Fernet", E.fernet_encrypt("hi", KEY), "Fernet key: " + KEY, True)
    good = {
        "exact": KEY,
        "missing '='": bare,
        "spaces and new lines": "  " + KEY[:20] + "\n" + KEY[20:] + "  \n",
        "label in front": "Fernet key: " + KEY,
        "label, no '='": "my key is " + bare + ".",
        "in backticks": "`" + KEY + "`",
        "invisible characters": KEY[:10] + "\u200b" + KEY[10:] + "\ufeff",
        "standard Base64 letters": std_b64,
        "whole AI prompt": prompt,
    }
    for name, raw in good.items():
        assert E.normalize_fernet_key(raw) == KEY, name


def test_bad_keys_get_a_precise_reason():
    token = E.fernet_encrypt("hi", KEY)
    pw_token = E.password_encrypt("hi", "pw", os.urandom(16))
    cases = [
        ("", E.NeedInput, "Paste the Fernet key"),
        (KEY[:30], E.NeedInput, "30 of 44"),          # finger-selection missed the end
        (KEY.rstrip("=") + "AB", E.CipherError, "too long"),
        (KEY[:20] + "!" + KEY[21:], E.CipherError, "can't contain '!'"),
        (token, E.CipherError, "encrypted message, not a key"),
        (pw_token, E.CipherError, "password-locked message"),
        (KEY + " and " + E.new_fernet_key(), E.CipherError, "2 different keys"),
        ("This sentence has no key in it at all, just ordinary words.",
         E.CipherError, "No complete 44-character key"),
    ]
    for raw, kind, words in cases:
        try:
            E.normalize_fernet_key(raw)
            raise AssertionError("accepted: " + raw[:30])
        except E.CipherError as e:
            assert isinstance(e, kind) and words in str(e), (raw[:30], str(e))


def test_long_words_are_not_mistaken_for_keys():
    text = "a" * 43 + " " + "Supercalifragilisticexpialidociousnessesxyz"
    try:
        E.normalize_fernet_key(text)
        raise AssertionError("a run of letters was taken as a key")
    except E.CipherError:
        pass


def test_damaged_and_wrapped_tokens():
    token = E.fernet_encrypt("hello there", KEY)
    no_pad = token.rstrip("=")
    wrapped = "\n".join(token[i:i + 30] for i in range(0, len(token), 30))
    in_text = "Ciphertext:\n```\n" + token + "\n```\nPlease decrypt it."
    for name, raw in (("exact", token), ("lost '=' padding", no_pad),
                      ("line-wrapped", wrapped), ("inside a prompt", in_text)):
        assert E.fernet_decrypt(raw, KEY) == "hello there", name
    try:
        E.fernet_decrypt(token[:-10], KEY)
        raise AssertionError("cut token accepted")
    except E.CipherError as e:
        assert "damaged or cut off" in str(e), str(e)


def test_saved_keys_are_tried_in_order():
    a, b = E.new_fernet_key(), E.new_fernet_key()
    token = E.fernet_encrypt("from a friend", a)
    plain, used = E.fernet_open(token, [b, a.rstrip("=")])
    assert plain == "from a friend" and used == a


def test_hashlib_key_matches_cryptography():
    salt = bytes(range(16))
    mine = E.derive_key("correct horse", salt)
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    except ImportError:
        return                     # nothing to compare with
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt,
                     iterations=E.PBKDF2_ITERATIONS)
    assert mine == base64.urlsafe_b64encode(kdf.derive(b"correct horse"))


def test_key_ring_is_saved_between_launches():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "keys")
        ring = E.KeyRing.load(path)
        first = ring.current
        assert ring.saved and E.KeyRing.load(path).current == first
        if os.name == "posix":
            assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        new = E.new_fernet_key()
        ring.use(new)
        again = E.KeyRing.load(path)
        assert again.keys[:2] == [new, first]       # old key kept for old messages
        friend = E.new_fernet_key()
        again.remember(friend)
        assert E.KeyRing.load(path).keys == [new, friend, first]
        for _ in range(20):
            again.use(E.new_fernet_key())
        assert len(E.KeyRing.load(path).keys) == E.MAX_SAVED_KEYS
        assert os.listdir(tmp) == ["keys"]              # no half-written temp file left


def test_broken_emoji_does_not_crash():
    half_emoji = "\ud83d"              # what an old Tk can hand over for an emoji
    salt = os.urandom(16)
    ct = E.password_encrypt("hi", "pw" + half_emoji, salt)
    assert E.password_decrypt(ct, "pw" + half_emoji) == "hi"
    for mode in ("Fernet", "Base64", "Hex"):
        try:
            E.encrypt_text(mode, "hi " + half_emoji, key=KEY)
            raise AssertionError(mode + " accepted a broken character")
        except E.CipherError as e:
            assert "broken character" in str(e), str(e)


def test_caesar_table_matches_simple_version():
    def slow(text, s):
        out = []
        for ch in text:
            if "a" <= ch <= "z":
                out.append(chr((ord(ch) - 97 + s) % 26 + 97))
            elif "A" <= ch <= "Z":
                out.append(chr((ord(ch) - 65 + s) % 26 + 65))
            else:
                out.append(ch)
        return "".join(out)
    text = "The Quick brown fox, 123 - Ünïcödé!"
    for s in range(-30, 31):
        assert E.caesar(text, s) == slow(text, s), s


def test_score_uses_a_sample_of_long_texts():
    long_text = "the cat sat on the mat. " * 1000          # 24,000 characters
    assert E.english_score(long_text) == E.english_score(long_text[:E.SCORE_SAMPLE])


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
