import { useMemo, useState } from "react";

export type SelectedMediaType = "image" | "video";
export type MediaWorkspaceModule = "copy" | "import" | "library" | "management";
export type ImportSurface = "image" | "video";
export type LibrarySurface = "browse" | "cluster";

export type FacetFilter = {
  include: string[];
  exclude: string[];
};

export function emptyFacetFilter(): FacetFilter {
  return { include: [], exclude: [] };
}

export function facetFilterKey(filter: FacetFilter) {
  return `+${filter.include.join(",")};-${filter.exclude.join(",")}`;
}

export function facetFilterLabel(label: string, filter: FacetFilter, uppercase = false) {
  const format = (value: string) => (uppercase ? value.toUpperCase() : value);
  const include = filter.include.map(format);
  const exclude = filter.exclude.map(format);
  if (!include.length && !exclude.length) return label;
  const parts = [];
  if (include.length) parts.push(`✓ ${include.length === 1 ? include[0] : include.length}`);
  if (exclude.length) parts.push(`× ${exclude.length === 1 ? exclude[0] : exclude.length}`);
  return parts.join(" ");
}

export function useGalleryFilters(workspaceModule: MediaWorkspaceModule, importSurface: ImportSurface) {
  const [selectedMediaTypes, setSelectedMediaTypes] = useState<SelectedMediaType[]>(["image", "video"]);
  const [tagFilter, setTagFilter] = useState("");
  const [cameraModelFilter, setCameraModelFilter] = useState<FacetFilter>(() => emptyFacetFilter());
  const [lensModelFilter, setLensModelFilter] = useState<FacetFilter>(() => emptyFacetFilter());
  const [fileFormatFilter, setFileFormatFilter] = useState<FacetFilter>(() => emptyFacetFilter());
  const [shotYearFilter, setShotYearFilter] = useState<FacetFilter>(() => emptyFacetFilter());
  const [shotMonthFilter, setShotMonthFilter] = useState<FacetFilter>(() => emptyFacetFilter());
  const [shotDayFilter, setShotDayFilter] = useState<FacetFilter>(() => emptyFacetFilter());

  const effectiveMediaTypes: SelectedMediaType[] = useMemo(() => {
    if (workspaceModule === "import" && importSurface === "image") return ["image"];
    if (workspaceModule === "import" && importSurface === "video") return ["video"];
    return selectedMediaTypes;
  }, [importSurface, selectedMediaTypes, workspaceModule]);

  const effectiveMediaTypesKey = effectiveMediaTypes.join(",");
  const metadataFilterKey = useMemo(
    () =>
      [
        facetFilterKey(cameraModelFilter),
        facetFilterKey(lensModelFilter),
        facetFilterKey(fileFormatFilter),
        facetFilterKey(shotYearFilter),
        facetFilterKey(shotMonthFilter),
        facetFilterKey(shotDayFilter),
      ].join("|"),
    [cameraModelFilter, fileFormatFilter, lensModelFilter, shotDayFilter, shotMonthFilter, shotYearFilter],
  );

  function clearFilters() {
    setTagFilter("");
    setCameraModelFilter(emptyFacetFilter());
    setLensModelFilter(emptyFacetFilter());
    setFileFormatFilter(emptyFacetFilter());
    setShotYearFilter(emptyFacetFilter());
    setShotMonthFilter(emptyFacetFilter());
    setShotDayFilter(emptyFacetFilter());
  }

  function toggleMediaTypeFilter(mediaType: SelectedMediaType) {
    setSelectedMediaTypes((current) => {
      const next = current.includes(mediaType)
        ? current.filter((item) => item !== mediaType)
        : [...current, mediaType];
      return next.length ? next : ["image", "video"];
    });
  }

  return {
    selectedMediaTypes,
    setSelectedMediaTypes,
    effectiveMediaTypes,
    effectiveMediaTypesKey,
    tagFilter,
    setTagFilter,
    cameraModelFilter,
    setCameraModelFilter,
    lensModelFilter,
    setLensModelFilter,
    fileFormatFilter,
    setFileFormatFilter,
    shotYearFilter,
    setShotYearFilter,
    shotMonthFilter,
    setShotMonthFilter,
    shotDayFilter,
    setShotDayFilter,
    metadataFilterKey,
    clearFilters,
    toggleMediaTypeFilter,
  };
}
