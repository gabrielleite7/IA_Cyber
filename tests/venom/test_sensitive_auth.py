import time

from ultron.venom.sensitive_auth import (
    AuthVerdict,
    PresenceToken,
    SensitiveAuth,
    SensitiveOp,
)


def test_unregistered_speaker_is_rejected():
    auth = SensitiveAuth()
    v = auth.verify(SensitiveOp.SHUTDOWN, speaker_registered=False, typed_confirmation=True)
    assert v is AuthVerdict.UNVERIFIED_SPEAKER


def test_registered_without_secondary_rejected():
    auth = SensitiveAuth()
    v = auth.verify(SensitiveOp.DEPLOY, speaker_registered=True)
    assert v is AuthVerdict.MISSING_FACTOR


def test_registered_with_typed_confirmation_granted():
    auth = SensitiveAuth()
    v = auth.verify(SensitiveOp.DEPLOY, speaker_registered=True, typed_confirmation=True)
    assert v is AuthVerdict.GRANTED


def test_token_valid_then_expired():
    clock = [1000.0]
    auth = SensitiveAuth(cooldown_s=0.0, now=lambda: clock[0])
    token = auth.issue_token(SensitiveOp.EXFIL)
    v1 = auth.verify(SensitiveOp.EXFIL, speaker_registered=True, presence_token=token)
    assert v1 is AuthVerdict.GRANTED
    clock[0] += 10_000  # way past ttl
    v2 = auth.verify(SensitiveOp.EXFIL, speaker_registered=True, presence_token=token)
    assert v2 is AuthVerdict.EXPIRED_TOKEN


def test_out_of_scope_rejected():
    auth = SensitiveAuth()
    v = auth.verify(
        SensitiveOp.SEND_PAYMENT,
        speaker_registered=True,
        typed_confirmation=True,
        scope_ok=False,
    )
    assert v is AuthVerdict.OUT_OF_SCOPE


def test_cooldown_blocks_rapid_repeat():
    clock = [1000.0]
    auth = SensitiveAuth(cooldown_s=30.0, now=lambda: clock[0])
    v1 = auth.verify(SensitiveOp.WIPE, speaker_registered=True, typed_confirmation=True)
    assert v1 is AuthVerdict.GRANTED
    clock[0] += 5.0
    v2 = auth.verify(SensitiveOp.WIPE, speaker_registered=True, typed_confirmation=True)
    assert v2 is AuthVerdict.COOLDOWN
    clock[0] += 60.0
    v3 = auth.verify(SensitiveOp.WIPE, speaker_registered=True, typed_confirmation=True)
    assert v3 is AuthVerdict.GRANTED
