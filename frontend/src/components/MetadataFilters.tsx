import { useState } from "react";
import { X } from "lucide-react";
import { emptyFacetFilter, facetFilterLabel, type FacetFilter } from "../hooks/useGalleryFilters";
import type { MetadataFacets } from "../types";

export function MetadataFilters(props: {
  facets: MetadataFacets | null;
  cameraModel: FacetFilter;
  setCameraModel: (value: FacetFilter) => void;
  lensModel: FacetFilter;
  setLensModel: (value: FacetFilter) => void;
  fileFormat: FacetFilter;
  setFileFormat: (value: FacetFilter) => void;
  shotYear: FacetFilter;
  setShotYear: (value: FacetFilter) => void;
  shotMonth: FacetFilter;
  setShotMonth: (value: FacetFilter) => void;
  shotDay: FacetFilter;
  setShotDay: (value: FacetFilter) => void;
  clearFilters: () => void;
}) {
  return (
    <div className="metadata-filter-bar">
      <FacetMultiSelect label="全部相机型号" value={props.cameraModel} onChange={props.setCameraModel} items={props.facets?.camera_models} />
      <FacetMultiSelect label="全部镜头" value={props.lensModel} onChange={props.setLensModel} items={props.facets?.lens_models} />
      <FacetMultiSelect label="全部格式" value={props.fileFormat} onChange={props.setFileFormat} items={props.facets?.file_formats} uppercase />
      <FacetMultiSelect label="拍摄年份" value={props.shotYear} onChange={props.setShotYear} items={props.facets?.shot_years} />
      <FacetMultiSelect label="拍摄月份" value={props.shotMonth} onChange={props.setShotMonth} items={props.facets?.shot_months} />
      <FacetMultiSelect label="拍摄日期" value={props.shotDay} onChange={props.setShotDay} items={props.facets?.shot_days} />
      <button type="button" title="清空筛选" onClick={props.clearFilters}>
        <X size={15} />
      </button>
    </div>
  );
}

function FacetMultiSelect({
  label,
  value,
  onChange,
  items,
  uppercase = false,
}: {
  label: string;
  value: FacetFilter;
  onChange: (value: FacetFilter) => void;
  items?: Array<{ value: string; count: number }>;
  uppercase?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const displayText = facetFilterLabel(label, value, uppercase);

  function setMode(itemValue: string, mode: "include" | "exclude") {
    const opposite = mode === "include" ? "exclude" : "include";
    const currentValues = value[mode];
    const nextValues = currentValues.includes(itemValue)
      ? currentValues.filter((item) => item !== itemValue)
      : [...currentValues, itemValue];
    onChange({
      [mode]: nextValues,
      [opposite]: value[opposite].filter((item) => item !== itemValue),
    } as FacetFilter);
  }

  return (
    <div className={open ? "facet-multiselect open" : "facet-multiselect"}>
      <button type="button" className="facet-trigger" title={displayText} onClick={() => setOpen(!open)}>
        <span>{displayText}</span>
        <span className="facet-trigger-arrow">▾</span>
      </button>
      {open && (
        <div className="facet-menu">
          <button className="facet-clear" type="button" onClick={() => onChange(emptyFacetFilter())} disabled={!value.include.length && !value.exclude.length}>
            清除
          </button>
          {(items || []).map((item) => {
            const included = value.include.includes(item.value);
            const excluded = value.exclude.includes(item.value);
            const title = uppercase ? item.value.toUpperCase() : item.value;
            return (
              <div className="facet-option" key={item.value}>
                <span title={title}>{title}</span>
                <em>{item.count}</em>
                <button
                  type="button"
                  className={included ? "active include" : "include"}
                  title="筛选包含该项"
                  onClick={() => setMode(item.value, "include")}
                >
                  ✓
                </button>
                <button
                  type="button"
                  className={excluded ? "active exclude" : "exclude"}
                  title="排除该项"
                  onClick={() => setMode(item.value, "exclude")}
                >
                  ×
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
