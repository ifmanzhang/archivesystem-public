import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MetadataFilters } from "../components/MetadataFilters";
import { emptyFacetFilter } from "../hooks/useGalleryFilters";
import { makeMetadataFacets } from "./componentTestFactories";

afterEach(() => {
  vi.clearAllMocks();
});

describe("MetadataFilters component regressions", () => {
  it("keeps include/exclude controls wired to the selected facet", async () => {
    const user = userEvent.setup();
    const setCameraModel = vi.fn();
    const clearFilters = vi.fn();
    const { container } = render(
      <MetadataFilters
        facets={makeMetadataFacets()}
        cameraModel={emptyFacetFilter()}
        setCameraModel={setCameraModel}
        lensModel={emptyFacetFilter()}
        setLensModel={vi.fn()}
        fileFormat={emptyFacetFilter()}
        setFileFormat={vi.fn()}
        shotYear={emptyFacetFilter()}
        setShotYear={vi.fn()}
        shotMonth={emptyFacetFilter()}
        setShotMonth={vi.fn()}
        shotDay={emptyFacetFilter()}
        setShotDay={vi.fn()}
        clearFilters={clearFilters}
      />,
    );

    await user.click(container.querySelector(".facet-trigger") as HTMLButtonElement);
    await user.click(container.querySelector(".facet-option .include") as HTMLButtonElement);
    await user.click(container.querySelector(".facet-option .exclude") as HTMLButtonElement);
    await user.click(screen.getByTitle("清空筛选"));

    expect(setCameraModel).toHaveBeenNthCalledWith(1, { include: ["Sony A7"], exclude: [] });
    expect(setCameraModel).toHaveBeenNthCalledWith(2, { include: [], exclude: ["Sony A7"] });
    expect(clearFilters).toHaveBeenCalledTimes(1);
  });

  it("keeps individual facet clear isolated from other filter groups", async () => {
    const user = userEvent.setup();
    const setFileFormat = vi.fn();
    const { container } = render(
      <MetadataFilters
        facets={makeMetadataFacets()}
        cameraModel={emptyFacetFilter()}
        setCameraModel={vi.fn()}
        lensModel={emptyFacetFilter()}
        setLensModel={vi.fn()}
        fileFormat={{ include: ["jpg"], exclude: ["mp4"] }}
        setFileFormat={setFileFormat}
        shotYear={emptyFacetFilter()}
        setShotYear={vi.fn()}
        shotMonth={emptyFacetFilter()}
        setShotMonth={vi.fn()}
        shotDay={emptyFacetFilter()}
        setShotDay={vi.fn()}
        clearFilters={vi.fn()}
      />,
    );

    await user.click(container.querySelectorAll(".facet-trigger")[2] as HTMLButtonElement);
    await user.click(container.querySelector(".facet-clear") as HTMLButtonElement);

    expect(setFileFormat).toHaveBeenCalledWith(emptyFacetFilter());
  });
});
