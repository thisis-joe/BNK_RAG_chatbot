"""Download local inference weights and verify them before activation."""
import hashlib
from pathlib import Path
import shutil
import urllib.request

ROOT = Path(__file__).resolve().parents[1] / "models"
E5 = "Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/"
FILES = [
    ("e5/tokenizer.json", E5 + "tokenizer.json",
     "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
    ("e5/onnx/model_quantized.onnx", E5 + "onnx/model_quantized.onnx",
     "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"),
    ("qwen-cpu.gguf", "unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
     "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"),
]


def verify(path, checksum):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
            raise ValueError(f"SHA-256 mismatch: {path}")


if __name__ == "__main__":
    for name, source, checksum in FILES:
        target = ROOT / name
        if target.is_file():
            verify(target, checksum)
        else:
            target.parent.mkdir(exist_ok=True, parents=True)
            temporary = target.with_suffix(target.suffix + ".partial")
            with urllib.request.urlopen("https://huggingface.co/" + source, timeout=90) as response:
                with temporary.open("wb") as stream:
                    shutil.copyfileobj(response, stream, length=1024 * 1024)
            verify(temporary, checksum)
            temporary.replace(target)
        print(f"Verified {name}")
