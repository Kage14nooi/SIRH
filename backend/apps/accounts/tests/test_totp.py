from apps.accounts import totp

RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890" en base32 (RFC 6238)


def test_rfc6238_vectors():
    # Vecteurs SHA-1 de l'annexe B, tronqués à 6 chiffres.
    assert totp.code_at(RFC_SECRET, 59 // 30) == "287082"
    assert totp.code_at(RFC_SECRET, 1111111109 // 30) == "081804"
    assert totp.code_at(RFC_SECRET, 20000000000 // 30) == "353130"


def test_verify_accepts_window_and_rejects_replay():
    now = 1_000_000.0
    step = totp.current_step(now)
    assert totp.verify(RFC_SECRET, totp.code_at(RFC_SECRET, step), now=now) == step
    assert totp.verify(RFC_SECRET, totp.code_at(RFC_SECRET, step - 1), now=now) == step - 1
    assert totp.verify(RFC_SECRET, totp.code_at(RFC_SECRET, step), last_step=step, now=now) is None
    assert totp.verify(RFC_SECRET, totp.code_at(RFC_SECRET, step + 5), now=now) is None


def test_verify_rejects_malformed_codes():
    for bad in ("", "abc123", "12345", "1234567", None):
        assert totp.verify(RFC_SECRET, bad) is None
