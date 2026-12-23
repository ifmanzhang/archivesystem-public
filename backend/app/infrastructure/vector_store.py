from __future__ import annotations

from dataclasses import dataclass
import json
import math
import urllib.error
import urllib.request
from typing import Any

from ..dtos.vector import VectorPayload, VectorSearchFilter, VectorSearchRequest, VectorSearchResult, VectorSnapshotPoint, VectorStoreResponse


@dataclass(frozen=True)
class VectorResult:
    embedding_id: str
    score: float
    payload: VectorPayload


@dataclass(frozen=True)
class VectorSnapshotPage:
    points: list[VectorSnapshotPoint]
    next_page_offset: Any | None


@dataclass(frozen=True)
class VectorRecord:
    embedding_id: str
    vector: list[float]
    payload: VectorPayload


class InMemoryVectorStore:
    def __init__(self):
        self._collections: dict[str, dict[str, tuple[list[float], VectorPayload]]] = {}

    def ensure_collection(self, collection: str, vector_size: int) -> None:
        self._collections.setdefault(collection, {})

    def upsert_embedding(
        self,
        collection: str,
        embedding_id: str,
        vector: list[float],
        payload: VectorPayload,
    ) -> None:
        self._collections.setdefault(collection, {})[embedding_id] = (list(vector), dict(payload))

    def upsert_embeddings(
        self,
        collection: str,
        points: list[tuple[str, list[float], VectorPayload]],
    ) -> None:
        target = self._collections.setdefault(collection, {})
        for embedding_id, vector, payload in points:
            target[embedding_id] = (list(vector), dict(payload))

    def delete_embedding(self, collection: str, embedding_id: str) -> None:
        self._collections.get(collection, {}).pop(embedding_id, None)

    def delete_embeddings(self, collection: str, embedding_ids: list[str]) -> None:
        target = self._collections.get(collection, {})
        for embedding_id in embedding_ids:
            target.pop(embedding_id, None)

    def delete_collection(self, collection: str) -> None:
        self._collections.pop(collection, None)

    def list_collections(self) -> list[str]:
        return sorted(self._collections)

    def search_vector(
        self,
        collection: str,
        vector: list[float],
        limit: int,
        score_threshold: float | None = None,
        payload_filter: VectorSearchFilter | None = None,
    ) -> list[VectorResult]:
        points = self._collections.get(collection, {})
        scored = [
            VectorResult(point_id, _cosine(vector, stored_vector), payload)
            for point_id, (stored_vector, payload) in points.items()
            if _payload_matches(payload, payload_filter)
        ]
        if score_threshold is not None:
            scored = [result for result in scored if result.score >= score_threshold]
        return sorted(scored, key=lambda result: result.score, reverse=True)[:limit]

    def recommend_by_point(
        self,
        collection: str,
        embedding_id: str,
        limit: int,
        score_threshold: float | None = None,
        payload_filter: VectorSearchFilter | None = None,
    ) -> list[VectorResult]:
        point = self._collections.get(collection, {}).get(embedding_id)
        if not point:
            return []
        vector, _payload = point
        return [
            result
            for result in self.search_vector(collection, vector, limit + 1, score_threshold, payload_filter)
            if result.embedding_id != embedding_id
        ][:limit]

    def point_ids(self, collection: str) -> set[str]:
        return set(self._collections.get(collection, {}).keys())

    def collection_point_count(self, collection: str) -> int:
        return len(self._collections.get(collection, {}))

    def payload_for(self, collection: str, embedding_id: str) -> VectorPayload | None:
        point = self._collections.get(collection, {}).get(embedding_id)
        return dict(point[1]) if point else None

    def points_exist(self, collection: str, embedding_ids: list[str]) -> set[str]:
        points = self._collections.get(collection, {})
        return {embedding_id for embedding_id in embedding_ids if embedding_id in points}

    def retrieve_vectors(self, collection: str, embedding_ids: list[str]) -> list[VectorRecord]:
        points = self._collections.get(collection, {})
        records: list[VectorRecord] = []
        for embedding_id in embedding_ids:
            point = points.get(embedding_id)
            if not point:
                continue
            vector, payload = point
            records.append(VectorRecord(embedding_id=embedding_id, vector=list(vector), payload=dict(payload)))
        return records

    def scroll_vectors(self, collection: str, *, limit: int = 256, offset: Any | None = None) -> VectorSnapshotPage:
        point_items = sorted(self._collections.get(collection, {}).items(), key=lambda item: item[0])
        start = int(offset or 0)
        end = max(start, start + max(1, min(int(limit), 1000)))
        page = [
            {"id": point_id, "vector": list(vector), "payload": dict(payload)}
            for point_id, (vector, payload) in point_items[start:end]
        ]
        next_offset = end if end < len(point_items) else None
        return VectorSnapshotPage(points=page, next_page_offset=next_offset)


class QdrantVectorStore:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def ensure_collection(self, collection: str, vector_size: int) -> None:
        payload = {"vectors": {"size": vector_size, "distance": "Cosine"}}
        try:
            self._request("PUT", f"/collections/{collection}", payload)
        except RuntimeError as exc:
            if "already exists" not in str(exc).lower() and "409" not in str(exc):
                raise

    def upsert_embedding(
        self,
        collection: str,
        embedding_id: str,
        vector: list[float],
        payload: VectorPayload,
    ) -> None:
        body = {
            "points": [
                {
                    "id": embedding_id,
                    "vector": vector,
                    "payload": payload,
                }
            ]
        }
        self._request("PUT", f"/collections/{collection}/points?wait=true", body)

    def upsert_embeddings(
        self,
        collection: str,
        points: list[tuple[str, list[float], VectorPayload]],
    ) -> None:
        if not points:
            return
        body = {
            "points": [
                {
                    "id": embedding_id,
                    "vector": vector,
                    "payload": payload,
                }
                for embedding_id, vector, payload in points
            ]
        }
        self._request("PUT", f"/collections/{collection}/points?wait=true", body)

    def delete_embedding(self, collection: str, embedding_id: str) -> None:
        body = {"points": [embedding_id]}
        self._request("POST", f"/collections/{collection}/points/delete?wait=true", body)

    def delete_embeddings(self, collection: str, embedding_ids: list[str]) -> None:
        if not embedding_ids:
            return
        body = {"points": embedding_ids}
        self._request("POST", f"/collections/{collection}/points/delete?wait=true", body)

    def delete_collection(self, collection: str) -> None:
        try:
            self._request("DELETE", f"/collections/{collection}", {})
        except RuntimeError as exc:
            if "404" not in str(exc):
                raise

    def list_collections(self) -> list[str]:
        data = self._request("GET", "/collections", {})
        return [str(item["name"]) for item in (data.get("result") or {}).get("collections") or []]

    def collection_point_count(self, collection: str) -> int:
        data = self._request("GET", f"/collections/{collection}", {})
        result = data.get("result") or {}
        for key in ("points_count", "indexed_vectors_count", "vectors_count"):
            value = result.get(key)
            if value is not None:
                return int(value)
        return 0

    def search_vector(
        self,
        collection: str,
        vector: list[float],
        limit: int,
        score_threshold: float | None = None,
        payload_filter: VectorSearchFilter | None = None,
    ) -> list[VectorResult]:
        body = {"vector": vector, "limit": limit, "with_payload": True, "with_vector": False}
        if score_threshold is not None:
            body["score_threshold"] = score_threshold
        if payload_filter:
            body["filter"] = _qdrant_filter(payload_filter)
        data = self._request("POST", f"/collections/{collection}/points/search", body)
        return _parse_results(data)

    def recommend_by_point(
        self,
        collection: str,
        embedding_id: str,
        limit: int,
        score_threshold: float | None = None,
        payload_filter: VectorSearchFilter | None = None,
    ) -> list[VectorResult]:
        body = {
            "positive": [embedding_id],
            "limit": limit,
            "with_payload": True,
            "with_vector": False,
        }
        if score_threshold is not None:
            body["score_threshold"] = score_threshold
        if payload_filter:
            body["filter"] = _qdrant_filter(payload_filter)
        data = self._request("POST", f"/collections/{collection}/points/recommend", body)
        return _parse_results(data)

    def points_exist(self, collection: str, embedding_ids: list[str]) -> set[str]:
        if not embedding_ids:
            return set()
        body = {"ids": embedding_ids, "with_payload": False, "with_vector": False}
        data = self._request("POST", f"/collections/{collection}/points", body)
        return {str(item["id"]) for item in data.get("result") or []}

    def retrieve_vectors(self, collection: str, embedding_ids: list[str]) -> list[VectorRecord]:
        records: list[VectorRecord] = []
        for index in range(0, len(embedding_ids), 256):
            batch = embedding_ids[index : index + 256]
            if not batch:
                continue
            body = {"ids": batch, "with_payload": True, "with_vector": True}
            data = self._request("POST", f"/collections/{collection}/points", body)
            for item in data.get("result") or []:
                vector = item.get("vector")
                if isinstance(vector, dict):
                    vector = next(iter(vector.values()), [])
                if not isinstance(vector, list):
                    vector = []
                records.append(
                    VectorRecord(
                        embedding_id=str(item["id"]),
                        vector=[float(value) for value in vector],
                        payload=dict(item.get("payload") or {}),
                    )
                )
        order = {embedding_id: index for index, embedding_id in enumerate(embedding_ids)}
        return sorted(records, key=lambda record: order.get(record.embedding_id, len(order)))

    def scroll_vectors(self, collection: str, *, limit: int = 256, offset: Any | None = None) -> VectorSnapshotPage:
        body = {
            "limit": max(1, min(int(limit), 1000)),
            "with_payload": True,
            "with_vector": True,
        }
        if offset is not None:
            body["offset"] = offset
        data = self._request("POST", f"/collections/{collection}/points/scroll", body)
        result = data.get("result") or {}
        return VectorSnapshotPage(
            points=[dict(item) for item in result.get("points") or []],
            next_page_offset=result.get("next_page_offset"),
        )

    def _request(self, method: str, path: str, payload: VectorSearchRequest | dict[str, Any] | None) -> VectorStoreResponse:
        encoded = None if payload is None or method.upper() == "GET" else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=encoded,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Qdrant 请求失败，状态码 {exc.code}：{body}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Qdrant 当前不可用：{exc}") from exc
        return json.loads(raw.decode("utf-8")) if raw else {}


def _parse_results(data: VectorStoreResponse) -> list[VectorResult]:
    results = data.get("result") or []
    return [
        VectorResult(str(item["id"]), float(item.get("score", 0.0)), dict(item.get("payload") or {}))
        for item in results
    ]


def _payload_matches(payload: VectorPayload, payload_filter: VectorSearchFilter | None) -> bool:
    if not payload_filter:
        return True
    for key, expected in payload_filter.items():
        value = payload.get(key)
        if isinstance(expected, list):
            if value not in expected:
                return False
        elif value != expected:
            return False
    return True


def _qdrant_filter(payload_filter: VectorSearchFilter) -> dict[str, Any]:
    must = []
    for key, expected in payload_filter.items():
        if isinstance(expected, list):
            must.append({"key": key, "match": {"any": expected}})
        else:
            must.append({"key": key, "match": {"value": expected}})
    return {"must": must}


def _cosine(left: list[float], right: list[float]) -> float:
    denominator = math.sqrt(sum(v * v for v in left)) * math.sqrt(sum(v * v for v in right))
    if denominator == 0:
        return 0.0
    return sum(a * b for a, b in zip(left, right)) / denominator
