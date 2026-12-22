"""
AIチャットで使う WASM（ONNX Runtime Web）を取ってきて、static に置く。

大きい（合わせて約40MB）ので .wasm は Git に入れていない。クローンしたあとと、デプロイのときに実行する。
中身の sha256 が下の表と違うときは、何も置かずに止まる。
版を変えるときは ONNXRUNTIME_VERSION と FILES を両方書き換える（docs/aichat-model-update.md を参照）。

使い方（peace/ フォルダで実行）:
    python tools/fetch_wasm.py
"""
import hashlib
import sys
import urllib.error
import urllib.request
from pathlib import Path

# Transformers.js 4.3.2 が使う版と同じにする
ONNXRUNTIME_VERSION = '1.31.0-dev.20260914-8d85527a0'
BASE_URL = f'https://cdn.jsdelivr.net/npm/onnxruntime-web@{ONNXRUNTIME_VERSION}/dist/'
DESTINATION = Path(__file__).resolve().parent.parent / 'mentalhealth/static/mentalhealth/aichat/ort'
TIMEOUT_SECONDS = 60

# .mjs は小さいので Git に入れているが、.wasm と版がずれないよう一緒に確かめる
FILES = {
    'ort-wasm-simd-threaded.mjs': 'c57ca56328877353a575e51bbca6f18450027d6c9bf2307a2cb2c41363b4de9f',
    'ort-wasm-simd-threaded.wasm': '06ba057753da3847e4c24f02d91ab133455b0817c69a44993a9a53a2146df9e3',
    'ort-wasm-simd-threaded.asyncify.mjs': '0966b6105cd936744498aa60df7a22cbd47af3374dbc64a9ab561c08a71e3611',
    'ort-wasm-simd-threaded.asyncify.wasm': '49871f5a4409519797e127440868a6d1923339d9185907f301a5b2a1d90af082',
}


class HashMismatchError(Exception):
    """取ってきたファイルの中身が、決めたものと違う。"""


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_current(path: Path, expected: str) -> bool:
    return path.is_file() and sha256_of(path.read_bytes()) == expected


def download_verified(name: str, expected: str) -> bytes:
    with urllib.request.urlopen(BASE_URL + name, timeout=TIMEOUT_SECONDS) as response:
        data = response.read()
    actual = sha256_of(data)
    if actual != expected:
        raise HashMismatchError(f'{name} の sha256 が違います\n  期待: {expected}\n  実際: {actual}')
    return data


def fetch_all(destination: Path) -> None:
    missing = {name: digest for name, digest in FILES.items() if not is_current(destination / name, digest)}
    # 一部だけ新しい版になるのを防ぐため、全部確かめてから置く
    verified = {name: download_verified(name, digest) for name, digest in missing.items()}
    destination.mkdir(parents=True, exist_ok=True)
    for name, data in verified.items():
        (destination / name).write_bytes(data)
    for name in FILES:
        print(f"{'取得しました' if name in verified else '確認しました'}: {name}")


def main() -> None:
    try:
        fetch_all(DESTINATION)
    except (HashMismatchError, urllib.error.URLError, TimeoutError) as error:
        sys.exit(f'[エラー] WASM を置けませんでした。{error}')


if __name__ == '__main__':
    main()
