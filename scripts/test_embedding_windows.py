import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import app
from local_models import LocalEmbeddings, MODELS


class EvidenceTests(unittest.TestCase):
    def test_adjacent_rows_do_not_supply_unrelated_conditions(self):
        body = "자동재예치 \n불가 \n분할해지 \n만기 전 2회 가능 \n계약의 해지 \n휴일에는 별도 조건"
        self.assertEqual(app.short_condition_row(body, ["분할해지"]), "분할해지 만기 전 2회 가능")
        self.assertEqual(app.short_condition_row(body, ["자동재예치"]), "자동재예치 불가")
        self.assertEqual(app.short_condition_row(body, ["분할해지", "자동재예치"]), "")

    def test_simple_row_does_not_trigger_enrollment(self):
        bank = "BNK경남은행"
        result = app.conversation.respond(dict(
            original="정기예금 분할해지 가능한가요?", bank=bank,
            contexts=[dict(productName="정기예금", documentId=7, conditionRow="분할해지 2회 이내 가능")],
            citations=[dict(institution=bank, documentId=7)]))
        self.assertEqual(result["status"], "OK")
        self.assertIn("2회 이내 가능", result["answer"])
        self.assertNotIn("가입", result["answer"])

    def test_long_body_reaches_encoder(self):
        text = "본문 " * 600 + "마지막 조건"
        self.assertTrue(app.build_embedding_texts(pd.DataFrame([{"content": text}]))[0].endswith("마지막 조건"))

    @patch.dict("os.environ", RAG_RETRIEVAL_MODE="tfidf")
    def test_condition_survives_notice_penalty_and_excerpt(self):
        rows = pd.DataFrame([
            dict(id=i, institution="BNK경남은행", source=app.LIVE_SOURCE, product_type="예금", category="예금",
                 title=f"정기예금 p{i}", product_name="정기예금", content=body)
            for i, body in enumerate(["정기예금 상품특징", "정기예금 거래조건",
                                      "중도해지 금융감독원 " + "본문 " * 320 + "분할 해지 2회 이내"])
        ])
        q = "정기예금 분할해지는 가능한가요?"
        result = app.retrieve_documents(dict(question=q + " 중도해지", original=q,
                                             documents=rows, plan={"goal": "조건조회"}))
        self.assertEqual(result["contexts"][0]["documentId"], 2)
        self.assertIn("분할 해지 2회 이내", result["contexts"][0]["content"])
        self.assertIn("분할 해지 2회 이내", result["citations"][0]["snippet"])


@unittest.skipUnless((MODELS / "e5/onnx/model_quantized.onnx").exists(), "local E5 unavailable")
class WindowTests(unittest.TestCase):
    def test_overflow_changes_embedding_across_batches(self):
        from profile_chunks import verify_windows
        from tokenizers import Tokenizer
        model = LocalEmbeddings()
        full = Tokenizer.from_file(str(MODELS / "e5/tokenizer.json"))
        full.no_padding()
        full.no_truncation()
        prefix = "passage: " + "정기예금 " * 300
        texts = [prefix + "분할해지 " * 30, "query: 이자", prefix + "우대금리 " * 30]
        encoded = model.tokenizer.encode_batch(texts)
        self.assertEqual(encoded[0].ids, encoded[-1].ids)
        for text, item in zip(texts, encoded):
            verify_windows(full.encode(text), item, model)
        vectors = model.encode(texts, batch_size=2)
        self.assertEqual(vectors.shape, (3, 384))
        np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)
        self.assertGreater(np.linalg.norm(vectors[0] - vectors[2]), 1e-3)
