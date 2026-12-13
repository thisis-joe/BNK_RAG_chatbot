"""Local inference for Apple Silicon. No remote downloads during an ask."""
from threading import Lock
from functools import lru_cache
import os
from pathlib import Path

import numpy as np

MODELS = Path(__file__).resolve().parents[1] / "models"
# llama.cpp maintains a mutable KV cache. Serialize access, never share dialog objects.
_inference = Lock()


@lru_cache(maxsize=1)
def _model():
    from llama_cpp import Llama

    return Llama(model_path=str(MODELS / "qwen-cpu.gguf"), n_ctx=6144,
                 n_threads=4, n_threads_batch=6, n_gpu_layers=0, verbose=False)


def complete(system, data, limit, schema):
    # Enforce field lengths in Pydantic, not as large repeated grammar rules.
    for field in schema["properties"].values():
        field.pop("maxLength", None)
    with _inference:
        response = _model().create_chat_completion(
            messages=[{"role": "system", "content": system}, {"role": "user", "content": data}],
            max_tokens=limit, temperature=0, seed=42,
            response_format={"type": "json_object", "schema": schema},
        )
    return response["choices"][0]["message"]["content"].strip()


def generation_mode():
    default = "local" if (MODELS / "qwen-cpu.gguf").is_file() else "template"
    return os.getenv("RAG_GENERATION_MODE", default).lower()


class LocalEmbeddings:
    max_tokens = 256
    overlap = 32

    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(MODELS / "e5/tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=self.max_tokens, stride=self.overlap)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = ort.InferenceSession(str(MODELS / "e5/onnx/model_quantized.onnx"),
                                           options, providers=["CPUExecutionProvider"])

    def encode(self, texts, batch_size=8, **kwargs):
        # Include every overflow window. A page chunk still contributes one vector.
        encoded = self.tokenizer.encode_batch(texts)
        windows = [window for item in encoded for window in [item, *item.overflowing]]
        vectors = []
        for start in range(0, len(windows), batch_size):
            tokens = windows[start:start + batch_size]
            inputs = {"input_ids": np.array([t.ids for t in tokens], dtype=np.int64),
                      "attention_mask": np.array([t.attention_mask for t in tokens], dtype=np.int64)}
            inputs["token_type_ids"] = np.zeros_like(inputs["input_ids"])
            hidden = self.session.run(None, inputs)[0]
            mask = inputs["attention_mask"][:, :, None].astype(np.float32)
            vectors.append((hidden * mask).sum(axis=1) / mask.sum(axis=1))
        counts = np.array([1 + len(item.overflowing) for item in encoded])
        starts = np.cumsum(counts) - counts
        # Keep the full overlap as attention context. Scale each window mean by
        # newly covered content so a tiny tail does not outweigh a full window.
        weights = np.array([t.special_tokens_mask.count(0)
                            for t in windows], dtype=np.float32)
        weights -= self.overlap
        weights[starts] += self.overlap
        weights = np.maximum(weights, 1)[:, None]
        pooled = np.add.reduceat(np.vstack(vectors) * weights, starts, axis=0)
        pooled /= np.add.reduceat(weights, starts, axis=0)
        normalized = pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)
        return normalized.astype(np.float32)
