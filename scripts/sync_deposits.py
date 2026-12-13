"""Validate both catalogs before publishing one atomic MySQL snapshot."""
import argparse
import hashlib
import os
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

import fitz
import pymysql

from deposit_sources import Document, catalog, client, download
from import_busanbank_installment_pdfs import normalize_text, split_text

SOURCE = "BNK 예적금 공시 PDF"
ARCHIVED = "BNK 예적금 공시 PDF (이전 버전)"
ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.getenv("BNK_PDF_DIR", ROOT / "data/raw/bnk"))


def chunks(data):
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:
        raise ValueError("Invalid or incomplete PDF")
    with fitz.open(stream=data, filetype="pdf") as pdf:
        for page in pdf:
            text = normalize_text(page.get_text())
            if text:
                for number, part in enumerate(split_text(text), 1):
                    yield page.number + 1, number, part


def store_pdf(directory, digest, data):
    target = directory / (digest + ".pdf")
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == digest:
        return
    directory.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=directory, delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(target)


def prepare(docs, fetch, current, directory):
    versions = {}
    additions = {}
    for doc in docs:
        if doc.url not in versions:
            data = fetch(doc.url)
            digest = hashlib.sha256(data).hexdigest()
            parts = None
            if current.get(doc) != digest or directory is None:
                parts = list(chunks(data))
                if not parts:
                    raise ValueError(f"Empty text: {doc.name}")
            if directory is not None:
                store_pdf(directory, digest, data)
            versions[doc.url] = digest, parts
        digest, parts = versions[doc.url]
        if current.get(doc) != digest:
            if parts is None:
                parts = list(chunks((directory / (digest + ".pdf")).read_bytes()))
            additions[doc] = (digest, parts)
    removed = set(current) - set(docs)
    for bank_category, count in Counter((d.bank, d.category) for d in current).items():
        if sum((d.bank, d.category) == bank_category for d in removed) > count * 0.25:
            raise ValueError(f"Review missing URLs before publishing: {bank_category}")
    return additions, removed


def read_current(cursor):
    cursor.execute("""
        select distinct institution, product_type, source_url,
               substring_index(content, char(10), 2)
        from financial_documents where source=%s
    """, (SOURCE,))
    result = {}
    for bank, category, url, header in cursor.fetchall():
        filename, digest = header.split("\n")
        name = filename.removeprefix("[출처파일] ").removesuffix(".pdf")
        result[Document(bank, category, name, url)] = digest.removeprefix("[SHA256] ")
    return result


def publish(cursor, current, additions, removed):
    for doc in removed | (current.keys() & additions.keys()):
        cursor.execute("""
            update financial_documents set source=%s
            where source=%s and institution=%s and product_type=%s and binary source_url=%s
        """, (ARCHIVED, SOURCE, doc.bank, doc.category, doc.url))
    for doc, (digest, parts) in additions.items():
        cursor.executemany("""
            insert into financial_documents
            (title, category, institution, product_name, product_type, source, source_url, content, created_at)
            values (%s,%s,%s,%s,%s,%s,%s,%s,now())
        """, [
            (f"{doc.bank} {doc.name} p{page}-{number}", "예금상품>" + doc.category,
             doc.bank, doc.product, doc.category, SOURCE, doc.url,
             f"[출처파일] {doc.name}.pdf\n[SHA256] {digest}\n[상품명] {doc.product}\n[페이지] {page}\n\n{text}")
            for page, number, text in parts
        ])


def connect():
    return pymysql.connect(host=os.getenv("DB_HOST", "127.0.0.1"),
                           port=int(os.getenv("DB_PORT", "3306")),
                           user=os.getenv("DB_USERNAME", "finance"),
                           password=os.getenv("DB_PASSWORD", "finance"),
                           database=os.getenv("DB_NAME", "finance_rag"),
                           charset="utf8mb4", autocommit=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Publish verified PDFs to MySQL")
    args = parser.parse_args()
    with client() as session:
        fetch = lambda url: download(session, url)
        if not args.apply:
            docs = catalog(session)
            prepare(docs, fetch, {}, None)
            print(f"Validated {len(docs)} entries")
            return
        with connect() as db, db.cursor() as cursor:
            cursor.execute("select get_lock('bnk_deposit_sync', 0)")
            if cursor.fetchone()[0] != 1:
                raise RuntimeError("Another sync is running")
            current = read_current(cursor)
            db.commit()
            docs = catalog(session)
            additions, removed = prepare(docs, fetch, current, STORE)
            publish(cursor, current, additions, removed)
            db.commit()
            print(f"total={len(docs)} changed={len(additions)} retired={len(removed)}")


if __name__ == "__main__":
    main()
