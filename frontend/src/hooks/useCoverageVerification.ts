import { useEffect, useRef, type MutableRefObject } from "react";
import { assetsApi } from "../api";
import type { CoverageQueryParams } from "../api/assets";
import type { EmbeddingCoverage, ThumbnailCoverage } from "../types";

type UseCoverageVerificationOptions = {
  unlocked: boolean;
  hasProgressJobs: boolean;
  isMediaWorkspace: boolean;
  coverageScopes: CoverageQueryParams[];
  coverageScopeKey: string;
  coverageVerifyToken: number;
  thumbnailCoverageKey: MutableRefObject<string>;
  setCoverage: (coverage: EmbeddingCoverage) => void;
  setThumbnailCoverage: (coverage: ThumbnailCoverage) => void;
  setThumbnailReloadToken: (token: number) => void;
  setCoverageVerifying: (verifying: boolean) => void;
  setError: (message: string) => void;
};

export function useCoverageVerification({
  unlocked,
  hasProgressJobs,
  isMediaWorkspace,
  coverageScopes,
  coverageScopeKey,
  coverageVerifyToken,
  thumbnailCoverageKey,
  setCoverage,
  setThumbnailCoverage,
  setThumbnailReloadToken,
  setCoverageVerifying,
  setError,
}: UseCoverageVerificationOptions) {
  const coverageVerifyKey = useRef("");
  const coverageVerifyInFlight = useRef(false);

  useEffect(() => {
    if (!unlocked || hasProgressJobs || !isMediaWorkspace || !coverageScopes.some((scope) => scope.root_id)) return;
    const key = `${coverageScopeKey}|${coverageVerifyToken}`;
    if (coverageVerifyKey.current === key && coverageVerifyInFlight.current) return;
    let cancelled = false;
    coverageVerifyKey.current = key;
    coverageVerifyInFlight.current = true;
    setCoverageVerifying(true);
    Promise.all([
      fetchVerifiedEmbeddingCoverage(coverageScopes),
      fetchVerifiedThumbnailCoverage(coverageScopes),
    ])
      .then(([nextCoverage, nextThumbnailCoverage]) => {
        if (cancelled || coverageVerifyKey.current !== key) return;
        setCoverage(nextCoverage);
        setThumbnailCoverage(nextThumbnailCoverage);
        const nextThumbnailCoverageKey = `${nextThumbnailCoverage.generated_images}/${nextThumbnailCoverage.total_images}/${nextThumbnailCoverage.missing_images}`;
        if (thumbnailCoverageKey.current && thumbnailCoverageKey.current !== nextThumbnailCoverageKey) {
          setThumbnailReloadToken(Date.now());
        }
        thumbnailCoverageKey.current = nextThumbnailCoverageKey;
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "覆盖率核验失败");
      })
      .finally(() => {
        if (!cancelled) setCoverageVerifying(false);
        coverageVerifyInFlight.current = false;
      });
    return () => {
      cancelled = true;
    };
  }, [
    unlocked,
    hasProgressJobs,
    isMediaWorkspace,
    coverageScopeKey,
    coverageVerifyToken,
  ]);
}

async function fetchVerifiedEmbeddingCoverage(scopes: CoverageQueryParams[]): Promise<EmbeddingCoverage> {
  const coverages = await Promise.all(scopes.map((scope) => assetsApi.embeddingCoverage({ ...scope, verify: true })));
  return coverages.reduce<EmbeddingCoverage>(
    (total, item) => ({
      model_id: total.model_id || item.model_id,
      qdrant_collection: total.qdrant_collection || item.qdrant_collection,
      indexed_images: total.indexed_images + item.indexed_images,
      total_images: total.total_images + item.total_images,
      missing_images: total.missing_images + item.missing_images,
    }),
    { model_id: "", qdrant_collection: "", indexed_images: 0, total_images: 0, missing_images: 0 },
  );
}

async function fetchVerifiedThumbnailCoverage(scopes: CoverageQueryParams[]): Promise<ThumbnailCoverage> {
  const coverages = await Promise.all(scopes.map((scope) => assetsApi.thumbnailCoverage({ ...scope, verify: true })));
  return coverages.reduce<ThumbnailCoverage>(
    (total, item) => ({
      generated_images: total.generated_images + item.generated_images,
      total_images: total.total_images + item.total_images,
      missing_images: total.missing_images + item.missing_images,
      coverage_source: total.coverage_source === "verified" && item.coverage_source === "verified" ? "verified" : "sqlite",
      verified_at: total.verified_at && item.verified_at ? total.verified_at : null,
    }),
    { generated_images: 0, total_images: 0, missing_images: 0, coverage_source: "verified", verified_at: null },
  );
}
