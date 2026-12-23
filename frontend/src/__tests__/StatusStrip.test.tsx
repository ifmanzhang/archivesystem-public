import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { StatusStrip } from "../components/StatusStrip";
import { makeAsset, makeCanonicalJob } from "./componentTestFactories";

describe("StatusStrip current asset state", () => {
  afterEach(() => cleanup());

  it("uses the complete visible asset set when filtering or searching changes the center count", () => {
    render(
      <StatusStrip
        thumbnailCoverage={{ generated_images: 99, total_images: 99, missing_images: 0 }}
        coverage={{ model_id: "model", qdrant_collection: "archive", indexed_images: 99, total_images: 99, missing_images: 0 }}
        metadataCoverage={null}
        activeJobs={[makeCanonicalJob({ job_kind: "thumbnail", processed_items: 3, total_items: 99 })]}
        visibleAssets={[
          makeAsset({ asset_id: "ready-indexed", thumbnail_status: "ready", embedding_status: "indexed" }),
          makeAsset({ asset_id: "missing-vector", thumbnail_status: "missing", embedding_status: "missing" }),
        ]}
        totalAssets={2}
        viewMode="browse"
      />,
    );

    expect(screen.getAllByText("1/2")).toHaveLength(2);
    expect(screen.queryByText("3/99")).toBeNull();
    expect(screen.queryByText("99/99")).toBeNull();
  });

  it("falls back to backend coverage while a browsed folder is still paginated", () => {
    render(
      <StatusStrip
        thumbnailCoverage={{ generated_images: 5, total_images: 10, missing_images: 5 }}
        coverage={{ model_id: "model", qdrant_collection: "archive", indexed_images: 6, total_images: 10, missing_images: 4 }}
        metadataCoverage={{ read_images: 4, total_images: 10, missing_images: 6 }}
        activeJobs={[]}
        visibleAssets={[makeAsset({ asset_id: "page-asset", thumbnail_status: "ready", embedding_status: "indexed" })]}
        totalAssets={10}
        viewMode="browse"
      />,
    );

    expect(screen.getByText("5/10")).toBeTruthy();
    expect(screen.getByText("6/10")).toBeTruthy();
    expect(screen.getByText("4/10")).toBeTruthy();
  });

  it("uses retained vector search results as the current status scope", () => {
    render(
      <StatusStrip
        thumbnailCoverage={null}
        coverage={null}
        metadataCoverage={null}
        activeJobs={[]}
        visibleAssets={[
          makeAsset({ asset_id: "search-1", thumbnail_status: "ready", embedding_status: "indexed", score: 0.9 }),
          makeAsset({ asset_id: "search-2", thumbnail_status: "ready", embedding_status: "indexed", score: 0.8 }),
          makeAsset({ asset_id: "search-3", thumbnail_status: "missing", embedding_status: "missing", score: 0.7 }),
        ]}
        totalAssets={100}
        viewMode="search"
      />,
    );

    expect(screen.getAllByText("2/3")).toHaveLength(2);
  });

  it("shows metadata coverage as EXIF read images over total images", () => {
    render(
      <StatusStrip
        thumbnailCoverage={null}
        coverage={null}
        metadataCoverage={{ read_images: 12, total_images: 20, missing_images: 8 }}
        activeJobs={[]}
        visibleAssets={[]}
        totalAssets={20}
        viewMode="browse"
      />,
    );

    expect(screen.getByTitle("EXIF 已读取数量 / 全部图片数量").textContent).toContain("12/20");
  });

  it("adds successful metadata job progress to the last known coverage count", () => {
    render(
      <StatusStrip
        thumbnailCoverage={null}
        coverage={null}
        metadataCoverage={{ read_images: 12, total_images: 20, missing_images: 8 }}
        activeJobs={[makeCanonicalJob({ job_kind: "metadata", processed_items: 3, success_items: 2, failed_items: 1, total_items: 8 })]}
        visibleAssets={[]}
        totalAssets={20}
        viewMode="browse"
      />,
    );

    expect(screen.getByTitle("EXIF 已读取数量 / 全部图片数量").textContent).toContain("14/20");
  });
});
