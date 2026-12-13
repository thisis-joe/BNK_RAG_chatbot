from pathlib import Path
import hashlib
import json
from tempfile import TemporaryDirectory
import unittest
import fitz

from verify_citations import verify


class PDFTest(unittest.TestCase):
    def test_bank_download_and_quote_are_checked_independently(self):
        bank = 'BNK경남은행'
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with fitz.open() as doc:
                doc.new_page().insert_text((30, 30), 'At least 5 months')
                content = doc.tobytes()
            digest = hashlib.sha256(content).hexdigest()
            (folder / (digest + '.pdf')).write_bytes(content)
            snapshot = {'catalog': {bank: {digest: [[42, 'name p1-1', 'unused']]}}}
            item = dict(documentId=42, institution=bank, title='name · 1쪽', snippet='At least 5 months')
            data = dict(bank=bank, response=dict(citations=[item]), downloads={'42': digest})
            path = folder / 'turns'
            path.write_text(json.dumps(data))
            self.assertEqual(verify(path, snapshot, folder)['errors'], [])
            data.update(bank='BNK부산은행', downloads={})
            item.update(snippet='At most 5 months')
            path.write_text(json.dumps(data))
            errors = verify(path, snapshot, folder)['errors']
            self.assertEqual([e['error'] for e in errors], ['bank', 'download', 'quotation'])
