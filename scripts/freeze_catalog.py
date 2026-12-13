"""Fail if a local model or PDF differs from the checksum for this run."""
import hashlib
import json
import os
from pathlib import Path
import re

import app
from download_dialog_models import FILES, ROOT, verify


def snapshot():
    models = {}
    for name, _, digest in FILES:
        verify(ROOT / name, digest)
        models[name] = digest
    directory = Path(os.getenv("BNK_PDF_DIR", ROOT.parent / "data/raw/bnk"))
    catalog = {}
    for bank in ("BNK경남은행", "BNK부산은행"):
        pages = app.fetch_documents(bank).sort_values("id")
        versions = {}
        for row in pages.itertuples():
            assert row.institution == bank and row.source == app.LIVE_SOURCE
            digest = re.search(r"(?m)^\[SHA256\] ([a-f0-9]{64})$", row.content)[1]
            if digest not in versions:
                verify(directory / (digest + ".pdf"), digest)
                versions[digest] = []
            versions[digest].append([row.id, row.title, hashlib.sha256(row.content.encode()).hexdigest()])
        catalog[bank] = versions
    return dict(models=models, catalog=catalog)


if __name__ == "__main__":
    print(json.dumps(snapshot(), ensure_ascii=False, indent=1))
