"""Positive and negative tests for MSIX preparation, manifest, version, and inventory."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
from PIL import Image

from sellbird.msix_identity import (
    TEST_DISPLAY_NAME,
    TEST_PACKAGE_NAME,
    TEST_PUBLISHER,
    TEST_PUBLISHER_DISPLAY_NAME,
    ensure_monotonic_msix_version,
    product_version_to_msix_version,
    resolve_msix_identity,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
LOGO = REPO_ROOT / "sellbird" / "web" / "lodege_prospection_logo.png"

_SPEC = importlib.util.spec_from_file_location(
    "msix_builder_mod", REPO_ROOT / "packaging" / "msix" / "msix_builder.py"
)
mb = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(mb)


def _make_fake_dist(root: Path) -> Path:
    dist = root / "dist" / "Sellbird"
    vendor = dist / "_internal" / "sellbird" / "vendor"
    share = dist / "_internal" / "share" / "sellbird"
    vendor.mkdir(parents=True)
    share.mkdir(parents=True)
    (dist / mb.PRODUCT_EXE).write_bytes(b"MZ-fake-app")
    (vendor / "codex.exe").write_bytes(b"MZ-fake-codex")
    (vendor / "LICENSE.txt").write_text("Apache-2.0", encoding="utf-8")
    (vendor / "NOTICE.txt").write_text("Codex notice", encoding="utf-8")
    (share / ".env.example").write_text("KEY=\n", encoding="utf-8")
    (dist / "_internal" / "python312.dll").write_bytes(b"MZ-py")
    return dist


def test_version_mapping_monotonic_and_bounds():
    assert product_version_to_msix_version("0.5.21") == "1.5.21.0"
    assert product_version_to_msix_version("0.5.22") == "1.5.22.0"
    ensure_monotonic_msix_version("1.5.21.0", "1.5.22.0")
    assert product_version_to_msix_version("65534.65535.65535") == "65535.65535.65535.0"

    for bad in ("", "0.5", "0.5.21.0", "65535.0.0", "0.65536.0", "a.b.c"):
        with pytest.raises(ValueError):
            product_version_to_msix_version(bad)

    for prev, nxt in (("1.5.22.0", "1.5.21.0"), ("1.5.21.0", "1.5.21.0"), ("0.5.21.0", "1.5.22.0"), ("1.5.21.1", "1.5.22.0")):
        with pytest.raises(ValueError):
            ensure_monotonic_msix_version(prev, nxt)


def test_identities_test_vs_store_validation():
    test_id = resolve_msix_identity("test")
    assert test_id.package_name == TEST_PACKAGE_NAME
    assert test_id.publisher == TEST_PUBLISHER
    assert "TEST" in test_id.display_name

    store_id = resolve_msix_identity(
        "store",
        package_name="Lodege.LodegeProspection",
        publisher="CN=12345678-AAAA-BBBB-CCCC-1234567890AB",
        publisher_display_name="Lodége",
        display_name="Lodége Prospection",
    )
    assert store_id.mode == "store"
    assert store_id.display_name == "Lodége Prospection"

    # Reject missing, test, placeholder, bad CN, or wrong display name
    bad_cases = [
        dict(package_name="", publisher="CN=Abc", publisher_display_name="Lodége", display_name="Lodége Prospection"),
        dict(package_name=TEST_PACKAGE_NAME, publisher="CN=Abc", publisher_display_name="Lodége", display_name="Lodége Prospection"),
        dict(package_name="Lodege.App", publisher=TEST_PUBLISHER, publisher_display_name="Lodége", display_name="Lodége Prospection"),
        dict(package_name="Lodege.App", publisher="CN=Abc", publisher_display_name=TEST_PUBLISHER_DISPLAY_NAME, display_name="Lodége Prospection"),
        dict(package_name="Lodege.App", publisher="CN=Abc", publisher_display_name="Lodége", display_name=TEST_DISPLAY_NAME),
        dict(package_name="Lodege.App", publisher="InvalidPub", publisher_display_name="Lodége", display_name="Lodége Prospection"),
        dict(package_name="Lodege.App", publisher="CN=Example", publisher_display_name="Lodége", display_name="Lodége Prospection"),
        dict(package_name="Lodege.App", publisher="CN=Abc", publisher_display_name="Lodége", display_name="Other Name"),
    ]
    for kwargs in bad_cases:
        with pytest.raises(ValueError):
            resolve_msix_identity("store", **kwargs)


def test_path_validation_refuses_missing_overlap_and_non_empty(tmp_path):
    dist = _make_fake_dist(tmp_path)
    out = tmp_path / "out"

    with pytest.raises(FileNotFoundError):
        mb.validate_paths(tmp_path / "missing", out)
    with pytest.raises(ValueError):
        mb.validate_paths(dist, dist / "nested")
    with pytest.raises(ValueError):
        mb.validate_paths(dist, dist.parent)

    out.mkdir()
    (out / "existing.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        mb.validate_paths(dist, out)


@pytest.mark.parametrize(
    "rel_path",
    [
        "Sellbird.exe",
        "Lodege-Prospection-Setup-0.5.21.exe",
        "unins000.exe",
        ".env",
        "_internal/secret.key",
        "_internal/app.sqlite3",
        "_internal/app.sqlite3-wal",
        "_internal/debug.log",
        "_internal/__pycache__/mod.cpython-312.pyc",
        "_internal/data/user.json",
        "_internal/profiles/default/config.json",
        "_internal/exports/leads.csv",
        "_internal/.env.example",
        "_internal/contacts.csv",
        "_internal/credentials.json",
        "_internal/prospects.xlsx",
        "_internal/fiches.db-wal",
        "_internal/backup.sql",
        "_internal/share/sellbird/skills/competitive_intel.md",
        "_internal/share/sellbird/sellbird.local.yaml",
    ],
)
def test_staging_refuses_forbidden_files_and_keeps_env_example(tmp_path, rel_path):
    dist = _make_fake_dist(tmp_path)
    bad = dist / rel_path
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_bytes(b"forbidden")

    with pytest.raises(ValueError):
        mb.stage_application(dist, tmp_path / "staging")


def test_clean_staging_assets_manifest_and_unpack_verification(tmp_path):
    dist = _make_fake_dist(tmp_path)
    staging = tmp_path / "staging"
    info = mb.stage_application(dist, staging)
    assert info["files"] >= 5
    assert (staging / "App" / "_internal" / "share" / "sellbird" / ".env.example").is_file()

    assets = mb.generate_assets(LOGO, staging / "Assets")
    for name, (w, h) in mb.ASSET_SPECS.items():
        assert name in assets
        with Image.open(staging / "Assets" / name) as img:
            assert img.size == (w, h)

    identity = resolve_msix_identity("test")
    manifest = mb.render_and_validate_manifest(
        staging_dir=staging, identity=identity, msix_version="1.5.21.0"
    )
    summary = mb.validate_manifest(manifest, staging)
    assert summary["architecture"] == "x64"
    assert summary["executable"] == f"App\\{mb.PRODUCT_EXE}"
    assert summary["capabilities"] == ["runFullTrust"]
    assert "fr-FR" in summary["languages"] and "en-US" in summary["languages"]

    # Simulated unpack: exact match + MakeAppx technical files pass
    unpacked = tmp_path / "unpacked"
    import shutil
    shutil.copytree(staging, unpacked)
    (unpacked / "[Content_Types].xml").write_text("<Types/>", encoding="utf-8")
    (unpacked / "AppxBlockMap.xml").write_text("<BlockMap/>", encoding="utf-8")
    res = mb.verify_unpacked_package(staging, unpacked)
    assert res["matched_exact"] == res["staged_file_count"]
    assert "AppxBlockMap.xml" in res["technical_files"]

    # Tampered file or unexpected extra file fails
    (unpacked / "App" / mb.PRODUCT_EXE).write_bytes(b"TAMPERED")
    with pytest.raises(ValueError):
        mb.verify_unpacked_package(staging, unpacked)

    (unpacked / "App" / mb.PRODUCT_EXE).write_bytes((staging / "App" / mb.PRODUCT_EXE).read_bytes())
    (unpacked / "unexpected.bin").write_bytes(b"x")
    with pytest.raises(ValueError):
        mb.verify_unpacked_package(staging, unpacked)


def test_component_inventory_and_comparison(tmp_path):
    dist = _make_fake_dist(tmp_path)
    out_a = tmp_path / "inv_a.json"
    out_csv = tmp_path / "inv_a.csv"
    inv = mb.generate_component_inventory(dist, out_a, out_csv)
    assert inv["codex_present"] is True
    assert inv["python_runtime_present"] is True
    assert out_csv.is_file()
    codex = next(i for i in inv["items"] if i["component_group"] == "openai-codex-cli")
    assert codex["sha256"] == hashlib.sha256(b"MZ-fake-codex").hexdigest()
    assert codex["redistribution_review_required"] is True

    # Second inventory identical -> 0 diffs
    out_b = tmp_path / "inv_b.json"
    mb.generate_component_inventory(dist, out_b, tmp_path / "inv_b.csv")
    cmp_ok = mb.compare_inventories(out_a, out_b)
    assert cmp_ok["sha256_differs"] == [] and cmp_ok["only_in_a"] == [] and cmp_ok["only_in_b"] == []


def test_exact_collect_membership_and_test_exclusion(tmp_path):
    dist = _make_fake_dist(tmp_path)
    collect = tmp_path / "COLLECT-00.toc"
    entries = [(mb.PRODUCT_EXE, "ignored", "EXECUTABLE")]
    entries += [(str(p.relative_to(dist / "_internal")), "ignored", "DATA")
                for p in (dist / "_internal").rglob("*") if p.is_file()]
    collect.write_text(repr((entries,)), encoding="utf-8")
    expected = mb.expected_files(collect)
    upstream = dist / "_internal/google/genai/tests/example.py"
    upstream.parent.mkdir(parents=True)
    upstream.write_text("test", encoding="utf-8")
    info = mb.stage_application(dist, tmp_path / "ok", expected)
    assert info["skipped_upstream_tests"] == 1
    assert info["files"] == len(expected)
    with pytest.raises(ValueError, match="Missing COLLECT files"):
        mb.stage_application(dist, tmp_path / "missing", expected | {"_internal/missing.js"})
    (dist / "_internal/extra.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="outside PyInstaller COLLECT"):
        mb.stage_application(dist, tmp_path / "extra", expected)


def test_verify_public_templates_and_vendor_hashes(tmp_path, monkeypatch):
    dist = _make_fake_dist(tmp_path)
    monkeypatch.setattr(mb, "REPO_ROOT", tmp_path)
    (tmp_path / "scripts").mkdir()
    manifest = {"codex.exe": {"sha256": hashlib.sha256(b"MZ-fake-codex").hexdigest()}}
    (tmp_path / "scripts/windows_codex_assets.json").write_text(json.dumps(manifest), encoding="utf-8")
    share = dist / "_internal/share/sellbird"
    (tmp_path / ".env.example").write_bytes((share / ".env.example").read_bytes())
    for folder in [tmp_path, share]:
        (folder / "sellbird.yaml").write_bytes(b"test")
    mb.verify_public_files(dist)
    (share / ".env.example").write_bytes(b"other")
    with pytest.raises(ValueError, match="template differs"):
        mb.verify_public_files(dist)
    (dist / "_internal/sellbird/vendor/codex.exe").write_bytes(b"other")
    with pytest.raises(ValueError, match="Unrecognized Codex"):
        mb.verify_public_files(dist)


def test_reject_external_runtime_and_exclude_debug_symbols(tmp_path):
    toc = tmp_path / "COLLECT-00.toc"
    records = [(mb.PRODUCT_EXE, "local", "EXECUTABLE"),
               ("api-ms-win-core-fibers-l1-1-1.dll", "unrelated-app", "BINARY")]
    toc.write_text(repr((records,)), encoding="utf-8")
    with pytest.raises(ValueError, match="Unexpected system library"):
        mb.expected_files(toc)
    dist = _make_fake_dist(tmp_path)
    for rel in mb.NON_RUNTIME_FILES:
        path = dist / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"unused")
    result = mb.stage_application(dist, tmp_path / "stage")
    assert result["excluded_files"] == sorted(mb.NON_RUNTIME_FILES)


def test_package_resource_descriptions_and_minimal_capabilities(tmp_path):
    import xml.etree.ElementTree as ET

    staging = tmp_path / "staging"
    mb.stage_application(_make_fake_dist(tmp_path), staging)
    mb.generate_assets(LOGO, staging / "Assets")
    manifest = mb.render_and_validate_manifest(
        staging_dir=staging, identity=resolve_msix_identity("test"), msix_version="1.5.21.0"
    )
    descriptions = []
    for lang in ("fr-FR", "en-US"):
        resw = mb.TEMPLATE_PATH.parent / "resources/Strings" / lang / "Resources.resw"
        descriptions.append(ET.parse(resw).findtext("data[@name='AppDescription']/value"))
    assert all(descriptions) and len(set(descriptions)) == 2
    xml = manifest.read_text(encoding="utf-8")
    assert xml.count("ms-resource:AppDescription") == 2
    manifest.write_text(xml.replace("<Capabilities>", '<Capabilities><Capability Name="internetClient"/>'),
                        encoding="utf-8")
    with pytest.raises(ValueError, match="runFullTrust"):
        mb.validate_manifest(manifest, staging)


def test_external_extensions_are_not_mislabeled_as_system_libraries(tmp_path, monkeypatch):
    dist = _make_fake_dist(tmp_path)
    library = dist / "_internal/win32/win32api.pyd"
    library.parent.mkdir()
    library.write_bytes(b"wheel fixture")
    monkeypatch.setattr(mb, "_wheel_records", lambda: {
        hashlib.sha256(b"wheel fixture").hexdigest(): ("pywin32", "999", "")
    })
    inv = mb.generate_component_inventory(dist, tmp_path / "inv.json", tmp_path / "inv.csv")
    item = next(x for x in inv["items"] if x["relative_path"].endswith("win32api.pyd"))
    assert item["category"] == "third_party_dependency"
    assert item["redistribution_review_required"] and "pywin32 999" in item["origin"]
