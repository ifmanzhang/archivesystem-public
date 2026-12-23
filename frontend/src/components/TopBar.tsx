import { BookmarkPlus, ChevronsUpDown, GitBranch, Search, X } from "lucide-react";
import { MetadataFilters } from "./MetadataFilters";
import { clampColumns, clampPercent, type SortBy, type SortDir } from "../utils/gallery";
import type { MetadataFacets } from "../types";
import type { FacetFilter, ImportSurface, LibrarySurface, MediaWorkspaceModule } from "../hooks/useGalleryFilters";

type TopBarProps = {
  workspaceModule: MediaWorkspaceModule;
  setWorkspaceModule: (module: MediaWorkspaceModule) => void;
  importSurface: ImportSurface;
  setImportSurface: (surface: ImportSurface) => void;
  librarySurface: LibrarySurface;
  setLibrarySurface: (surface: LibrarySurface) => void;
  refreshStorageSummary: () => void;
  isMediaWorkspace: boolean;
  isLibraryWorkspace: boolean;
  filterBarCollapsed: boolean;
  setFilterBarCollapsed: (value: boolean) => void;
  currentLocationTitle: string;
  libraryCount: number;
  query: string;
  setQuery: (value: string) => void;
  textSearch: () => void;
  searchBusy: boolean;
  activeListingViewLabel: string;
  saveCurrentListingView: () => void;
  clearCurrentListingView: () => void;
  clusterBusy: boolean;
  hasClusterResult: boolean;
  clusterDisabledReason: string;
  clusterVectorHint: string;
  clusterVectorHintLabel: string;
  startClusterAnalysis: () => void;
  retentionPercent: number;
  setRetentionPercent: (value: number) => void;
  thumbnailColumns: number;
  setThumbnailColumns: (value: number) => void;
  sortBy: SortBy;
  setSortBy: (value: SortBy) => void;
  sortDir: SortDir;
  setSortDir: (value: SortDir) => void;
  facets: MetadataFacets | null;
  cameraModelFilter: FacetFilter;
  setCameraModelFilter: (value: FacetFilter) => void;
  lensModelFilter: FacetFilter;
  setLensModelFilter: (value: FacetFilter) => void;
  fileFormatFilter: FacetFilter;
  setFileFormatFilter: (value: FacetFilter) => void;
  shotYearFilter: FacetFilter;
  setShotYearFilter: (value: FacetFilter) => void;
  shotMonthFilter: FacetFilter;
  setShotMonthFilter: (value: FacetFilter) => void;
  shotDayFilter: FacetFilter;
  setShotDayFilter: (value: FacetFilter) => void;
  clearFilters: () => void;
};

export function TopBar(props: TopBarProps) {
  const clusterButtonTitle = props.clusterBusy
    ? "正在创建或刷新聚类图谱"
    : props.clusterDisabledReason || props.clusterVectorHint || (props.hasClusterResult ? "返回最近一次聚类图谱" : "按当前范围聚合相似图片");
  const clusterButtonLabel = props.clusterBusy ? "分析中" : "聚类整理";
  const showBrowseTools = props.workspaceModule === "library" && props.librarySurface === "browse";

  function openModule(module: MediaWorkspaceModule) {
    props.setWorkspaceModule(module);
    if (module === "library") props.setLibrarySurface("browse");
    if (module === "management") props.refreshStorageSummary();
  }

  function openClusterSurface() {
    props.setWorkspaceModule("library");
    props.setLibrarySurface("cluster");
    props.startClusterAnalysis();
  }

  return (
    <header className={props.filterBarCollapsed ? "library-topbar collapsed" : "library-topbar"}>
      <div className="top-filter-content">
        <div className="library-topbar-main">
          <div className="top-main-left">
            <nav className="top-module-switch" aria-label="页面">
              <button className={props.workspaceModule === "copy" ? "active" : ""} onClick={() => openModule("copy")}>拷贝</button>
              <span>|</span>
              <button className={props.workspaceModule === "import" ? "active" : ""} onClick={() => openModule("import")}>导入</button>
              <span>|</span>
              <button className={props.workspaceModule === "library" ? "active" : ""} onClick={() => openModule("library")}>图库</button>
              <span>|</span>
              <button className={props.workspaceModule === "management" ? "active" : ""} onClick={() => openModule("management")}>管理</button>
            </nav>
            {props.workspaceModule === "library" && (
              <div className="library-title">
                <strong>{props.currentLocationTitle}</strong>
                <span>{props.libraryCount.toLocaleString()} 个素材</span>
              </div>
            )}
          </div>
          {showBrowseTools && (
            <div className="top-primary-tools" aria-label="浏览工具">
              <div className="search-field" hidden={!props.isLibraryWorkspace}>
                <button className="search-icon-button" title="向量检索" onClick={props.textSearch} aria-busy={props.searchBusy}>
                  <Search size={16} />
                </button>
                <input
                  value={props.query}
                  onChange={(event) => props.setQuery(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") props.textSearch();
                  }}
                  placeholder="向量检索"
                />
              </div>
              <label className="retain-control" hidden={!props.isLibraryWorkspace} title="保留相似度排序靠前的比例">
                <span>保留</span>
                <input type="range" min="1" max="100" value={props.retentionPercent} onChange={(event) => props.setRetentionPercent(Number(event.target.value))} />
                <input type="number" min="1" max="100" value={props.retentionPercent} onChange={(event) => props.setRetentionPercent(clampPercent(event.target.value))} />
              </label>
              {props.isLibraryWorkspace && (
                <div className="saved-view-toolbar">
                  <button title="保存当前筛选" onClick={props.saveCurrentListingView}>
                    <BookmarkPlus size={15} />
                    保存
                  </button>
                  {props.activeListingViewLabel && (
                    <button title="清除当前视图" onClick={props.clearCurrentListingView}>
                      <span>{props.activeListingViewLabel}</span>
                      <X size={14} />
                    </button>
                  )}
                </div>
              )}
              {props.clusterVectorHint && <span className="cluster-vector-hint" title={props.clusterVectorHint}>{props.clusterVectorHintLabel || "部分缺向量"}</span>}
              <label className="columns-control" title="每行显示的缩略图数量">
                <span>每行显示</span>
                <input type="range" min="3" max="10" value={props.thumbnailColumns} onChange={(event) => props.setThumbnailColumns(Number(event.target.value))} />
                <input type="number" min="3" max="10" value={props.thumbnailColumns} onChange={(event) => props.setThumbnailColumns(clampColumns(event.target.value))} />
              </label>
            </div>
          )}
        </div>
        <div className="top-filter-row">
          <div className="top-secondary-zone">
            <SecondaryNavigation
              workspaceModule={props.workspaceModule}
              importSurface={props.importSurface}
              librarySurface={props.librarySurface}
              clusterBusy={props.clusterBusy}
              clusterDisabledReason={props.clusterDisabledReason}
              clusterButtonTitle={clusterButtonTitle}
              clusterButtonLabel={clusterButtonLabel}
              onImportSurface={props.setImportSurface}
              onBrowseLibrary={() => props.setLibrarySurface("browse")}
              onClusterLibrary={openClusterSurface}
            />
          </div>
          {showBrowseTools && (
            <div className="top-filter-tools">
            <label className="sort-control" title="选择素材排序方式">
              <span>排序</span>
              <select value={props.sortBy} onChange={(event) => props.setSortBy(event.target.value as SortBy)}>
                <option value="filename">文件名</option>
                <option value="similarity">余弦相似度</option>
                <option value="shot_at">拍摄时间</option>
                <option value="file_format">文件格式</option>
                <option value="media_type">文件类型</option>
                <option value="file_size">文件大小</option>
              </select>
              <button title={props.sortDir === "asc" ? "升序" : "降序"} onClick={() => props.setSortDir(props.sortDir === "asc" ? "desc" : "asc")}>
                <ChevronsUpDown size={15} />
                {props.sortDir === "asc" ? "升序" : "降序"}
              </button>
            </label>
            <MetadataFilters
              facets={props.facets}
              cameraModel={props.cameraModelFilter}
              setCameraModel={props.setCameraModelFilter}
              lensModel={props.lensModelFilter}
              setLensModel={props.setLensModelFilter}
              fileFormat={props.fileFormatFilter}
              setFileFormat={props.setFileFormatFilter}
              shotYear={props.shotYearFilter}
              setShotYear={props.setShotYearFilter}
              shotMonth={props.shotMonthFilter}
              setShotMonth={props.setShotMonthFilter}
              shotDay={props.shotDayFilter}
              setShotDay={props.setShotDayFilter}
              clearFilters={props.clearFilters}
            />
          </div>
          )}
        </div>
      </div>
      <button
        className="collapse-strip top-filter-collapse"
        title={props.filterBarCollapsed ? "展开筛选栏" : "收起筛选栏"}
        onClick={() => props.setFilterBarCollapsed(!props.filterBarCollapsed)}
        aria-label={props.filterBarCollapsed ? "展开筛选栏" : "收起筛选栏"}
      />
    </header>
  );
}

function SecondaryNavigation({
  workspaceModule,
  importSurface,
  librarySurface,
  clusterBusy,
  clusterDisabledReason,
  clusterButtonTitle,
  clusterButtonLabel,
  onImportSurface,
  onBrowseLibrary,
  onClusterLibrary,
}: {
  workspaceModule: MediaWorkspaceModule;
  importSurface: ImportSurface;
  librarySurface: LibrarySurface;
  clusterBusy: boolean;
  clusterDisabledReason: string;
  clusterButtonTitle: string;
  clusterButtonLabel: string;
  onImportSurface: (surface: ImportSurface) => void;
  onBrowseLibrary: () => void;
  onClusterLibrary: () => void;
}) {
  if (workspaceModule === "import") {
    return (
      <nav className="top-surface-switch" aria-label="导入类型">
        <button className={importSurface === "image" ? "active" : ""} onClick={() => onImportSurface("image")}>图片导入</button>
        <button className={importSurface === "video" ? "active" : ""} onClick={() => onImportSurface("video")}>视频导入</button>
      </nav>
    );
  }
  if (workspaceModule === "library") {
    return (
      <nav className="top-surface-switch" aria-label="图库工作区">
        <button className={librarySurface === "browse" ? "active" : ""} onClick={onBrowseLibrary}>浏览素材</button>
        <button
          className={librarySurface === "cluster" ? "active" : ""}
          title={clusterButtonTitle}
          onClick={onClusterLibrary}
          disabled={clusterBusy || Boolean(clusterDisabledReason)}
          aria-busy={clusterBusy || undefined}
        >
          <GitBranch size={14} />
          {clusterButtonLabel}
        </button>
      </nav>
    );
  }
  return (
    <nav className="top-surface-switch" aria-label="当前工作区">
      <button className="active">{workspaceModule === "copy" ? "校验" : "存储管理"}</button>
    </nav>
  );
}
