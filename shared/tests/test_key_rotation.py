"""Key rotation in three steps: during the change both keys are trusted, so tokens signed
with the old key or the new one verify; after the retire step, the old key's tokens are
refused and the new key's still verify; an issuer's last key cannot be removed."""

from __future__ import annotations

from pathlib import Path

import pytest

from govhub_shared.auth.devkeys import generate
from govhub_shared.auth.principal import Principal
from govhub_shared.auth.rotate import main, new_key, retire_key
from govhub_shared.auth.tokens import SigningKey, TokenError, TrustStore, mint, verify

WHO = Principal(kind="service", id="rulebook")


def _key(folder: Path, issuer: str) -> SigningKey:
    kid = (folder / f"{issuer}.kid").read_text("utf-8").strip()
    return SigningKey.from_file(issuer, kid, folder / f"{issuer}.pem")


def test_rotation_keeps_tokens_valid_then_retires_the_old_key(tmp_path: Path) -> None:
    generate(tmp_path / "old")
    trust = tmp_path / "old/trust.json"
    old = _key(tmp_path / "old", "rulebook")
    old_token = mint(old, WHO, "review-desk")

    new_kid = new_key(trust, "rulebook", tmp_path / "new", kid="rulebook-2026b")
    new = _key(tmp_path / "new", "rulebook")
    assert new.kid == new_kid == "rulebook-2026b"
    both = TrustStore.from_file(trust)  # services reload the trust file: both keys trusted
    assert verify(old_token, both, "review-desk").id == "rulebook"
    assert verify(mint(new, WHO, "review-desk"), both, "review-desk").id == "rulebook"

    retire_key(trust, "rulebook", old.kid)
    after = TrustStore.from_file(trust)
    with pytest.raises(TokenError) as refused:
        verify(old_token, after, "review-desk")
    assert refused.value.code == "key"  # unknown key ID
    assert verify(mint(new, WHO, "review-desk"), after, "review-desk").id == "rulebook"
    assert (tmp_path / "new/rulebook.pem").stat().st_mode & 0o777 == 0o600


def test_refusals(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    generate(tmp_path)
    trust = tmp_path / "trust.json"
    kid = (tmp_path / "rulebook.kid").read_text("utf-8").strip()
    assert main(["retire", "rulebook", kid, "--trust", str(trust)]) == 2  # its only key
    assert "only key" in capsys.readouterr().err
    assert main(["new", "not-an-issuer", "--trust", str(trust), "--out", str(tmp_path / "x")]) == 2
    assert main(["new", "rulebook", "--trust", str(trust), "--out", str(tmp_path / "y"),
                 "--kid", kid]) == 2  # fmt: skip
    assert main(["list", "--trust", str(trust)]) == 0
    assert f"rulebook {kid}" in capsys.readouterr().out
