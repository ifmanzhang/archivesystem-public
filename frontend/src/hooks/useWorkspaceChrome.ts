import { useState } from "react";
import { useResizablePanels } from "./useResizablePanels";

export function useWorkspaceChrome() {
  const [leftRailCollapsed, setLeftRailCollapsed] = useState(false);
  const [rightRailCollapsed, setRightRailCollapsed] = useState(false);
  const [filmstripCollapsed, setFilmstripCollapsed] = useState(false);
  const [filterBarCollapsed, setFilterBarCollapsed] = useState(false);
  const { leftRailWidth, rightRailWidth, filmstripHeight, startRailResize, startFilmstripResize } = useResizablePanels();

  return {
    leftRailCollapsed,
    setLeftRailCollapsed,
    rightRailCollapsed,
    setRightRailCollapsed,
    filmstripCollapsed,
    setFilmstripCollapsed,
    filterBarCollapsed,
    setFilterBarCollapsed,
    leftRailWidth,
    rightRailWidth,
    filmstripHeight,
    startRailResize,
    startFilmstripResize,
  };
}
