import type { CSSProperties, ReactNode } from "react";

export function LibraryShell({ children, className = "", style }: { children: ReactNode; className?: string; style?: CSSProperties }) {
  return (
    <main className={["lightroom-shell", className].filter(Boolean).join(" ")} style={style}>
      {children}
    </main>
  );
}

export function CenterWorkspace({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={["library-stage", className].filter(Boolean).join(" ")}>{children}</section>;
}
