"""Generate the APK-only base index. File names are UTF-8, sizes are bytes."""
import hashlib
from pathlib import Path
import sys


def manifest(root, stamp):
    yield stamp+"\n"
    for item in sorted(root.rglob("*")):
        if item.is_symlink():
            raise ValueError(item)
        if not item.is_file() or item == root/"manifest.txt":
            continue
        name = item.relative_to(root).as_posix()
        if any(c in name for c in "\t\n\r\\") or name.split("/")[0] in {"pvp_userdata", "updates84"}:
            raise ValueError(name)
        h = hashlib.sha256()
        with item.open("rb") as src:
            for block in iter(lambda: src.read(65536), b""):
                h.update(block)
        yield f"{h.hexdigest()}\t{item.stat().st_size}\t{name}\n"


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    (folder/"manifest.txt").write_bytes("".join(manifest(folder,sys.argv[2])).encode())
