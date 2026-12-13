"""Install the pinned CPU-only llama.cpp binding in the current Python 3.12 venv."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import urllib.request

URL = ("https://files.pythonhosted.org/packages/d7/0f/"
       "b26ceec20294f5d592ac137ccc2f10e91fa1f35bb8555906b5718a625ac1/llama_cpp_python-0.3.19.tar.gz")
SHA = "6816e4a0a74ae9a356e7a0546e13147543f01f695c86a28d940e4b86519acf13"


def main():
    if sys.prefix == sys.base_prefix:
        raise SystemExit("Activate the project's virtual environment first.")
    with TemporaryDirectory() as directory:
        path = Path(directory)
        archive = path / "source.tar.gz"
        with urllib.request.urlopen(URL, timeout=90) as response, archive.open("wb") as target:
            shutil.copyfileobj(response, target)
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != SHA:
                raise ValueError("Unexpected llama-cpp-python archive")
        with tarfile.open(archive) as package:
            package.extractall(path, filter="data")
        source = next(path.glob("*/CMakeLists.txt"))
        # 0.3.19 forces Metal ON on macOS, overriding CMAKE_ARGS.
        cmake = source.read_text()
        for setting in ("GGML_METAL", "GGML_METAL_EMBED_LIBRARY"):
            cmake = cmake.replace(f'set({setting} "ON"', f'set({setting} "OFF"')
        source.write_text(cmake)
        installer = (["uv", "pip", "install", "--python", sys.executable] if shutil.which("uv")
                     else [sys.executable, "-m", "pip", "install"])
        subprocess.run([*installer, "--no-deps", "--force-reinstall", str(source.parent)],
                       check=True, env={**os.environ, "CMAKE_BUILD_PARALLEL_LEVEL": "6"})


if __name__ == "__main__":
    main()
