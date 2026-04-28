from hunt.auth.passwords import hash_password, verify_password


def test_hash_password_returns_string_starting_with_2b():
    h = hash_password("hunter2!")
    assert isinstance(h, str)
    assert h.startswith("$2b$")


def test_verify_password_accepts_correct_password():
    h = hash_password("hunter2!")
    assert verify_password("hunter2!", h) is True


def test_verify_password_rejects_wrong_password():
    h = hash_password("hunter2!")
    assert verify_password("wrong", h) is False


def test_hash_password_produces_different_hash_each_call():
    a = hash_password("hunter2!")
    b = hash_password("hunter2!")
    assert a != b
