#!/bin/sh
# Run at the repository root. Only application inputs go into the build context.
set -eu
./gradlew test bootJar >&2
export COPYFILE_DISABLE=1
tar -cf - deploy/compose.yaml deploy/check.py deploy/.dockerignore \
    deploy/Web.Dockerfile deploy/Rag.Dockerfile \
    build/libs/finance-rag-*-SNAPSHOT.jar \
    rag-service/*.py rag-service/*.json \
    rag-service/requirements.txt rag-service/requirements-local.txt \
    scripts/sync_deposits.py scripts/deposit_sources.py scripts/import_busanbank_installment_pdfs.py
