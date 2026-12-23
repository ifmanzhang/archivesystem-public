import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ImportPreflightPanel } from "../components/ImportPreflightPanel";
import { makeImportPreflightPlan } from "./componentTestFactories";

describe("ImportPreflightPanel", () => {
  it("shows preflight groups and requires a changed-file decision", () => {
    const setUpdateChangedFiles = vi.fn();
    render(
      <ImportPreflightPanel
        plan={makeImportPreflightPlan()}
        updateChangedFiles={null}
        setUpdateChangedFiles={setUpdateChangedFiles}
        onRegenerate={vi.fn()}
        loading={false}
      />,
    );

    expect(screen.getByText("导入预检")).toBeTruthy();
    expect(screen.getAllByText("新增").length).toBeGreaterThan(0);
    expect(screen.getAllByText("需更新").length).toBeGreaterThan(0);
    expect(screen.getAllByText("重复").length).toBeGreaterThan(0);
    expect(screen.getAllByText("跳过").length).toBeGreaterThan(0);
    expect(screen.getByText("必须选择是否更新，才会执行导入。")).toBeTruthy();
    expect(screen.getByText("Day1/new.png")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: /需更新/ }));
    expect(screen.getByText("Day1/changed.png")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "保持现状" }));
    expect(setUpdateChangedFiles).toHaveBeenCalledWith(false);
  });
});
