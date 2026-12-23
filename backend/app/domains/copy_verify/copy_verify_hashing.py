from __future__ import annotations

import hashlib

ALGORITHMS = {"xxhash64", "md5", "sha1"}
EXPERIMENTAL_ALGORITHMS = {"blake3"}
CHUNK_SIZE = 8 * 1024 * 1024


class XxHash64:
    _PRIME1 = 11400714785074694791
    _PRIME2 = 14029467366897019727
    _PRIME3 = 1609587929392839161
    _PRIME4 = 9650029242287828579
    _PRIME5 = 2870177450012600261
    _MASK = (1 << 64) - 1

    def __init__(self, seed: int = 0):
        self.seed = seed & self._MASK
        self.total_len = 0
        self.mem = b""
        self.v1 = (self.seed + self._PRIME1 + self._PRIME2) & self._MASK
        self.v2 = (self.seed + self._PRIME2) & self._MASK
        self.v3 = self.seed & self._MASK
        self.v4 = (self.seed - self._PRIME1) & self._MASK

    @staticmethod
    def _rotl(value: int, bits: int) -> int:
        return ((value << bits) | (value >> (64 - bits))) & XxHash64._MASK

    @staticmethod
    def _read64(data: bytes, offset: int) -> int:
        return int.from_bytes(data[offset : offset + 8], "little")

    @staticmethod
    def _read32(data: bytes, offset: int) -> int:
        return int.from_bytes(data[offset : offset + 4], "little")

    @classmethod
    def _round(cls, acc: int, lane: int) -> int:
        acc = (acc + lane * cls._PRIME2) & cls._MASK
        acc = cls._rotl(acc, 31)
        return (acc * cls._PRIME1) & cls._MASK

    @classmethod
    def _merge_round(cls, acc: int, lane: int) -> int:
        lane = cls._round(0, lane)
        acc ^= lane
        return (acc * cls._PRIME1 + cls._PRIME4) & cls._MASK

    def update(self, data: bytes) -> None:
        if not data:
            return
        self.total_len += len(data)
        data = self.mem + data
        offset = 0
        limit = len(data) - 32
        while offset <= limit:
            self.v1 = self._round(self.v1, self._read64(data, offset))
            self.v2 = self._round(self.v2, self._read64(data, offset + 8))
            self.v3 = self._round(self.v3, self._read64(data, offset + 16))
            self.v4 = self._round(self.v4, self._read64(data, offset + 24))
            offset += 32
        self.mem = data[offset:]

    def hexdigest(self) -> str:
        data = self.mem
        offset = 0
        if self.total_len >= 32:
            acc = (
                self._rotl(self.v1, 1)
                + self._rotl(self.v2, 7)
                + self._rotl(self.v3, 12)
                + self._rotl(self.v4, 18)
            ) & self._MASK
            acc = self._merge_round(acc, self.v1)
            acc = self._merge_round(acc, self.v2)
            acc = self._merge_round(acc, self.v3)
            acc = self._merge_round(acc, self.v4)
        else:
            acc = (self.seed + self._PRIME5) & self._MASK

        acc = (acc + self.total_len) & self._MASK
        while offset + 8 <= len(data):
            lane = self._read64(data, offset)
            acc ^= self._round(0, lane)
            acc = (self._rotl(acc, 27) * self._PRIME1 + self._PRIME4) & self._MASK
            offset += 8
        if offset + 4 <= len(data):
            acc ^= (self._read32(data, offset) * self._PRIME1) & self._MASK
            acc = (self._rotl(acc, 23) * self._PRIME2 + self._PRIME3) & self._MASK
            offset += 4
        while offset < len(data):
            acc ^= (data[offset] * self._PRIME5) & self._MASK
            acc = (self._rotl(acc, 11) * self._PRIME1) & self._MASK
            offset += 1

        acc ^= acc >> 33
        acc = (acc * self._PRIME2) & self._MASK
        acc ^= acc >> 29
        acc = (acc * self._PRIME3) & self._MASK
        acc ^= acc >> 32
        return f"{acc & self._MASK:016x}"



def make_hasher(algorithm: str):
    normalized = normalize_algorithm(algorithm)
    if normalized == "xxhash64":
        try:
            import xxhash  # type: ignore

            return xxhash.xxh64()
        except Exception:
            return XxHash64()
    if normalized == "md5":
        return hashlib.md5(usedforsecurity=False)
    if normalized == "sha1":
        return hashlib.sha1(usedforsecurity=False)
    if normalized == "blake3":
        try:
            import blake3  # type: ignore
        except Exception as exc:  # pragma: no cover - optional dependency
            raise ValueError("BLAKE3 is experimental and is not installed") from exc
        return blake3.blake3()
    raise ValueError(f"Unsupported copy verification algorithm: {algorithm}")


def normalize_algorithm(algorithm: str) -> str:
    value = algorithm.strip().lower().replace("-", "")
    if value == "xxh64":
        return "xxhash64"
    if value == "sha1":
        return "sha1"
    if value == "md5":
        return "md5"
    if value == "blake3":
        return "blake3"
    if value == "xxhash64":
        return "xxhash64"
    raise ValueError(f"Unsupported copy verification algorithm: {algorithm}")


def public_algorithm_name(algorithm: str) -> str:
    return {
        "xxhash64": "xxHash64",
        "md5": "MD5",
        "sha1": "SHA-1",
        "blake3": "BLAKE3",
    }[normalize_algorithm(algorithm)]



