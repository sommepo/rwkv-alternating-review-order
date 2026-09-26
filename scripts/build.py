"""Create a reproducible Anki add-on archive from an explicit file list."""
from hashlib import sha256
from pathlib import Path
import json
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
FILES = ("__init__.py", "engine.py", "config.json", "config.md",
         "manifest.json", "README.md", "LICENSE")


def build():
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["package"] == "rwkv_alternating_order"
    assert manifest["human_version"] == "0.1.0"
    json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    package = dist / "RWKV-Alternating-Review-Order.ankiaddon"
    with ZipFile(package, "w") as archive:
        for name in FILES:
            content = (ROOT / name).read_text(encoding="utf-8").replace("\r\n", "\n")
            if name.endswith(".py"):
                compile(content, name, "exec")
            entry = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content.encode("utf-8"))
    with ZipFile(package) as archive:
        assert archive.testzip() is None
        assert archive.namelist() == list(FILES)
    checksum = sha256(package.read_bytes()).hexdigest()
    (dist / "SHA256SUMS.txt").write_text(
        f"{checksum}  {package.name}\n", encoding="utf-8")
    print(f"Built {package.name} (v{manifest['human_version']})")
    print(f"SHA-256: {checksum}")


if __name__ == "__main__":
    build()
