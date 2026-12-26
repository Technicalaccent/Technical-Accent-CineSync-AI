"""Explicit, offline local registration of digest-pinned releases."""
from src.learned import ROOT, RELEASES, runtime
from src.enhance_models import Registry, digest
from src.project import write_json


def register():
    runtime()
    registry = Registry(ROOT)
    rows = registry.entries()
    found = False
    for slot,(filename,version,sha) in RELEASES.items():
        path = ROOT/"weights71"/filename
        if not path.exists():
            continue
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected a regular local model file: "+filename)
        found = True
        if digest(path)!=sha:
            raise ValueError("Wrong release: "+filename)
        if slot in rows and rows[slot]["sha256"]!=sha:
            raise ValueError("Remove existing registration first: "+slot)
        rows[slot]=dict(path=str(path),size=path.stat().st_size,sha256=sha,version=version,
                        license="See MODEL_LICENSES.md for separate terms",backend="torch")
    if not found:
        raise ValueError("Place at least one approved release in .cache/weights71. See MODEL_INSTALLATION.md")
    write_json(registry.file,rows)


if __name__=="__main__":
    register()
