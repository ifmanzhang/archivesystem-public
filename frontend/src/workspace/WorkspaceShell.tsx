import type React from "react";
import { LibraryShell } from "../components/LayoutPrimitives";
import type { Status } from "../types";
import { WorkspaceCenter } from "./WorkspaceCenter";
import { WorkspaceLeftRail } from "./WorkspaceLeftRail";
import { WorkspaceOverlays } from "./WorkspaceOverlays";
import { WorkspaceRightRail } from "./WorkspaceRightRail";
import { WorkspaceTopChrome } from "./WorkspaceTopChrome";
import {
  useWorkspaceController,
  type WorkspaceLayoutCapability,
  type WorkspaceNavigationCapability,
} from "./useWorkspaceController";

type WorkspaceShellProps = {
  status: Status;
  error: string;
  setError: (value: string) => void;
};

const COLLAPSED_RAIL_HEIGHT = 10;
const MEDIA_TOP_RAIL_HEIGHT = 96;

function topRailHeightFor(layout: WorkspaceLayoutCapability) {
  if (layout.filterBarCollapsed) return COLLAPSED_RAIL_HEIGHT;
  return MEDIA_TOP_RAIL_HEIGHT;
}

function bottomRailHeightFor(layout: WorkspaceLayoutCapability, navigation: WorkspaceNavigationCapability) {
  if (navigation.workspaceModule === "library" && navigation.librarySurface === "cluster") return 0;
  if (!navigation.isMediaWorkspace) return 0;
  return layout.filmstripCollapsed ? COLLAPSED_RAIL_HEIGHT : layout.filmstripHeight;
}

export function WorkspaceShell({ status, error, setError }: WorkspaceShellProps) {
  const controller = useWorkspaceController({ status, setError });
  const topRailHeight = topRailHeightFor(controller.layout);
  const bottomRailHeight = bottomRailHeightFor(controller.layout, controller.navigation);

  return (
    <LibraryShell
      className={[
        controller.navigation.workspaceModule === "copy" ? "copy-mode" : "",
        controller.navigation.workspaceModule === "library" && controller.navigation.librarySurface === "cluster" ? "cluster-workspace-mode" : "",
        controller.layout.leftRailCollapsed ? "left-collapsed" : "",
        controller.layout.rightRailCollapsed ? "right-collapsed" : "",
      ]
        .filter(Boolean)
        .join(" ")}
      style={
        {
          "--left-rail-width": `${controller.layout.leftRailWidth}px`,
          "--right-rail-width": `${controller.layout.rightRailWidth}px`,
          "--filmstrip-height": `${controller.layout.filmstripHeight}px`,
          "--top-rail-height": `${topRailHeight}px`,
          "--bottom-rail-height": `${bottomRailHeight}px`,
        } as React.CSSProperties
      }
    >
      <WorkspaceLeftRail
        layout={controller.layout}
        navigation={controller.navigation}
        library={controller.library}
        jobs={controller.jobs}
        copy={controller.copy}
        storage={controller.storage}
        overlays={controller.overlays}
      />
      <WorkspaceTopChrome
        layout={controller.layout}
        navigation={controller.navigation}
        library={controller.library}
        clusters={controller.clusters}
        storage={controller.storage}
      />
      <WorkspaceCenter
        layout={controller.layout}
        navigation={controller.navigation}
        library={controller.library}
        jobs={controller.jobs}
        clusters={controller.clusters}
        storage={controller.storage}
        copy={controller.copy}
        overlays={controller.overlays}
        error={error}
        onError={setError}
      />
      <WorkspaceRightRail
        layout={controller.layout}
        navigation={controller.navigation}
        library={controller.library}
        clusters={controller.clusters}
        storage={controller.storage}
        copy={controller.copy}
      />
      <WorkspaceOverlays
        layout={controller.layout}
        navigation={controller.navigation}
        library={controller.library}
        overlays={controller.overlays}
      />
    </LibraryShell>
  );
}
