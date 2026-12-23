import { Image as ImageIcon, Play } from "lucide-react";

export function VideoPlaceholder({ format, large = false }: { format: string; large?: boolean }) {
  return (
    <div className={large ? "raw-placeholder detail-thumb" : "raw-placeholder"}>
      <Play size={large ? 40 : 28} />
      <strong>VIDEO</strong>
      <span>{format.toUpperCase()}</span>
    </div>
  );
}

export function RawPlaceholder({ format, large = false }: { format: string; large?: boolean }) {
  return (
    <div className={large ? "raw-placeholder detail-thumb" : "raw-placeholder"}>
      <ImageIcon size={large ? 40 : 28} />
      <strong>RAW</strong>
      <span>{format.toUpperCase()}</span>
    </div>
  );
}
