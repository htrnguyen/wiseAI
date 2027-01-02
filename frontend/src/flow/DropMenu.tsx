// Tiny menu shown where a dragged connection was dropped on empty canvas.
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { Camera, Clapperboard, Crop, FileText, Film, ImagePlus, MessageSquareText, Package, Scissors, Sparkles, Type, UserRound } from "lucide-react";
import type { NodeType } from "../lib/api";
import { Menu, type MenuItem } from "../components/ui";
import s from "./flow.module.css";

export interface DropMenuState {
  x: number;
  y: number;
  /** The node the connection was dragged from. */
  nodeId: string;
  /** "source" = dragged out of an output (add a node after it); "target" = out of an input (add one before it). */
  handle: "source" | "target";
}

export function DropMenu({ state, onPick, onClose }: { state: DropMenuState; onPick: (type: NodeType) => void; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onDown = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && onClose();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  const items: MenuItem[] =
    state.handle === "source"
      ? [
          { label: "Tạo ảnh", icon: <Sparkles size={16} />, onSelect: () => onPick("generate") },
          { label: "Kế hoạch Prompt", icon: <MessageSquareText size={16} />, onSelect: () => onPick("promptPlan") },
          { label: "Tách nền", icon: <Scissors size={16} />, onSelect: () => onPick("removeBackground") },
          { label: "Banner & Chữ", icon: <Type size={16} />, onSelect: () => onPick("bannerOverlay") },
          { label: "Đa kích cỡ", icon: <Crop size={16} />, onSelect: () => onPick("resizeCrop") },
          { label: "Tạo video", icon: <Clapperboard size={16} />, onSelect: () => onPick("video") },
          { label: "Lấy ảnh khung", icon: <Camera size={16} />, onSelect: () => onPick("extractFrame") },
          { label: "Ghép video", icon: <Film size={16} />, onSelect: () => onPick("stitchVideo") },
          { label: "Caption MXH", icon: <FileText size={16} />, onSelect: () => onPick("socialCopy") },
        ]
      : [
          { label: "KOL", icon: <UserRound size={16} />, onSelect: () => onPick("kol") },
          { label: "Sản phẩm", icon: <Package size={16} />, onSelect: () => onPick("product") },
          { label: "Ảnh mẫu", icon: <ImagePlus size={16} />, onSelect: () => onPick("image") },
          { label: "Kế hoạch Prompt", icon: <MessageSquareText size={16} />, onSelect: () => onPick("promptPlan") },
          { label: "Tạo ảnh", icon: <Sparkles size={16} />, onSelect: () => onPick("generate") },
          { label: "Tạo video", icon: <Clapperboard size={16} />, onSelect: () => onPick("video") },
          { label: "Lấy ảnh khung", icon: <Camera size={16} />, onSelect: () => onPick("extractFrame") },
        ];

  const left = Math.min(state.x + 8, window.innerWidth - 220);
  const top = Math.min(state.y + 8, window.innerHeight - 280);
  return createPortal(
    <div ref={ref} className={s.dropMenu} style={{ left, top }} role="dialog" aria-label="Thêm bước mới">
      <div className={s.dropMenuTitle}>{state.handle === "source" ? "Thêm bước tiếp" : "Thêm đầu vào"}</div>
      <Menu items={items} onDone={onClose} />
    </div>,
    document.body,
  );
}
