from __future__ import annotations

from pathlib import Path

from virtual_insanity.browser.session import hostname_authorized, path_inside_root


def test_path_inside_root_rejects_prefix_sibling(tmp_path: Path) -> None:
    root = tmp_path / "fixtures"
    root.mkdir()
    (root / "ok.txt").write_text("ok", encoding="utf-8")
    sibling = tmp_path / "fixtures-evil"
    sibling.mkdir()
    target = sibling / "secret.txt"
    target.write_text("nope", encoding="utf-8")
    assert path_inside_root(root, root / "ok.txt") is True
    assert path_inside_root(root, target) is False
    assert str(target).startswith(str(root)) is True


def test_path_inside_root_rejects_symlink_escape(tmp_path: Path) -> None:
    root = tmp_path / "fixtures"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("nope", encoding="utf-8")
    link = root / "link.txt"
    link.symlink_to(outside)
    assert path_inside_root(root, link) is False


def test_hostname_authorized_is_exact() -> None:
    assert hostname_authorized("vi.fixtures.test", allowed="vi.fixtures.test") is True
    assert hostname_authorized("evil.vi.fixtures.test", allowed="vi.fixtures.test") is False
    assert hostname_authorized("vi.fixtures.test.evil", allowed="vi.fixtures.test") is False
