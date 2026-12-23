import React from "react";
import { createRoot } from "react-dom/client";
import { getCurrentWebviewWindow } from "@tauri-apps/api/webviewWindow";
import { App } from "./App";
import "./styles.css";

const revealDesktopWindow = () => {
  if (!("__TAURI_INTERNALS__" in window) && !("__TAURI__" in window)) {
    return;
  }

  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      const appWindow = getCurrentWebviewWindow();
      appWindow.setBackgroundColor("#0f1113").catch(() => undefined);
      appWindow.show().then(() => appWindow.setFocus()).catch(() => undefined);
    });
  });
};

function formatStartupError(error: unknown) {
  if (error instanceof Error) return error.message;
  if (typeof error === "string") return error;
  return "Unknown startup error";
}

function StartupFailure({ error }: { error: unknown }) {
  return (
    <main className="boot-screen">
      <section className="boot-panel">
        <h1>ArchiveSystem</h1>
        <p>Desktop UI failed to render.</p>
        <div className="error-banner">{formatStartupError(error)}</div>
      </section>
    </main>
  );
}

class RootErrorBoundary extends React.Component<{ children: React.ReactNode }, { error: unknown }> {
  state = { error: null };

  static getDerivedStateFromError(error: unknown) {
    return { error };
  }

  componentDidCatch(error: unknown) {
    console.error("ArchiveSystem UI render failed", error);
    revealDesktopWindow();
  }

  render() {
    if (this.state.error) return <StartupFailure error={this.state.error} />;
    return this.props.children;
  }
}

const rootElement = document.getElementById("root");

try {
  if (!rootElement) {
    throw new Error("Missing #root element");
  }

  createRoot(rootElement).render(
    <React.StrictMode>
      <RootErrorBoundary>
        <App />
      </RootErrorBoundary>
    </React.StrictMode>,
  );
} catch (error) {
  if (rootElement) {
    createRoot(rootElement).render(<StartupFailure error={error} />);
  }
  revealDesktopWindow();
}

revealDesktopWindow();
