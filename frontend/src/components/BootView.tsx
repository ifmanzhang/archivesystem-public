import { ShieldCheck } from "lucide-react";

export function BootView({ message, error }: { message: string; error: string }) {
  return (
    <main className="boot-screen">
      <section className="boot-panel">
        <ShieldCheck size={30} />
        <h1>ArchiveSystem</h1>
        <p>{message}</p>
        {error && <div className="error-banner">{error}</div>}
      </section>
    </main>
  );
}
