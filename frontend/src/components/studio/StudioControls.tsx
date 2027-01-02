import { type ReactNode } from "react";
import {
  Check,
  ChevronDown,
  Copy,
  Gem,
  Image as ImageIcon,
  SlidersHorizontal,
  Sparkles,
  Volume2,
  Zap,
} from "lucide-react";
import type { Aspect, Quality, Size, VideoAspect } from "../../lib/api";
import { FolderPicker } from "../folders/FolderPicker";
import { Popover, cx, textareaClass, usePopover } from "../ui";
import s from "./StudioControls.module.css";

type PopPlacement = "bottom-start" | "bottom-end" | "top-start" | "top-end";

export interface AspectMeta<T extends string = string> {
  value: T;
  label: string;
  tag: string;
  px: string;
  w: number;
  h: number;
}

export const IMAGE_ASPECT_META: AspectMeta<Exclude<Aspect, "auto">>[] = [
  { value: "1:1", label: "1:1", tag: "Vuông · Feed", px: "1024×1024", w: 1, h: 1 },
  { value: "4:5", label: "4:5", tag: "Facebook Feed", px: "1024×1280", w: 4, h: 5 },
  { value: "3:4", label: "3:4", tag: "IG · Threads", px: "896×1184", w: 3, h: 4 },
  { value: "9:16", label: "9:16", tag: "Story · Reels", px: "768×1376", w: 9, h: 16 },
  { value: "4:3", label: "4:3", tag: "Ảnh cổ điển", px: "1184×896", w: 4, h: 3 },
  { value: "16:9", label: "16:9", tag: "Banner · Web", px: "1376×768", w: 16, h: 9 },
  { value: "3:2", label: "3:2", tag: "DSLR ngang", px: "1248×832", w: 3, h: 2 },
  { value: "2:3", label: "2:3", tag: "Poster dọc", px: "832×1248", w: 2, h: 3 },
];

export const VIDEO_ASPECT_META: AspectMeta<VideoAspect>[] = [
  { value: "9:16", label: "9:16", tag: "TikTok · Reels", px: "720×1280", w: 9, h: 16 },
  { value: "3:4", label: "3:4", tag: "IG · Threads", px: "720×960", w: 3, h: 4 },
  { value: "4:5", label: "4:5", tag: "Facebook Feed", px: "768×960", w: 4, h: 5 },
  { value: "1:1", label: "1:1", tag: "Vuông · Social", px: "960×960", w: 1, h: 1 },
  { value: "4:3", label: "4:3", tag: "Thuyết trình", px: "960×720", w: 4, h: 3 },
  { value: "16:9", label: "16:9", tag: "YouTube · Web", px: "1280×720", w: 16, h: 9 },
];

function RatioGlyph({ w, h, size = 14 }: { w: number; h: number; size?: number }) {
  const scale = size / Math.max(w, h);
  return (
    <span className={s.ratioFrame} style={{ width: size + 2, height: size + 2 }} aria-hidden="true">
      <span className={s.ratioRect} style={{ width: Math.max(4, Math.round(w * scale)), height: Math.max(4, Math.round(h * scale)) }} />
    </span>
  );
}

// ---------- 1. Aspect Ratio Popover Button ----------
export function AspectPopoverButton<T extends Aspect | VideoAspect>({
  value,
  options,
  onChange,
  allowAuto = false,
  hasImages = false,
  placement = "top-start",
  title = "Tỷ lệ khung hình",
}: {
  value: T;
  options: AspectMeta<Exclude<T, "auto">>[];
  onChange: (next: T) => void;
  allowAuto?: boolean;
  hasImages?: boolean;
  placement?: PopPlacement;
  title?: string;
}) {
  const pop = usePopover();
  const isAuto = value === "auto";
  const effective = isAuto && !hasImages ? ("1:1" as T) : value;
  const activeMeta = options.find((o) => o.value === effective);

  return (
    <>
      <button
        ref={pop.anchor}
        type="button"
        className={cx(s.capsule, pop.open && s.capsuleOpen)}
        aria-haspopup="dialog"
        aria-expanded={pop.open}
        aria-label={`${title}: ${effective === "auto" ? "Auto" : effective}`}
        onClick={pop.toggle}
      >
        {effective === "auto" ? (
          <ImageIcon size={14} aria-hidden="true" />
        ) : activeMeta ? (
          <RatioGlyph w={activeMeta.w} h={activeMeta.h} size={13} />
        ) : null}
        <span className={s.capsuleValue}>{effective === "auto" ? "Auto" : effective}</span>
        <ChevronDown size={13} className={s.chevron} aria-hidden="true" />
      </button>

      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement={placement} title={title} width={324}>
        <div className={s.aspectGrid}>
          {allowAuto && hasImages && (
            <button
              type="button"
              className={cx(s.aspectCard, s.aspectWide, isAuto && s.cardOn)}
              onClick={() => {
                onChange("auto" as T);
                pop.close();
              }}
            >
              <ImageIcon size={15} aria-hidden="true" />
              <div className={s.aspectText}>
                <strong>Auto · Theo ảnh gốc</strong>
                <small>Tự khớp tỷ lệ với ảnh tham chiếu 1</small>
              </div>
              {isAuto && <Check size={14} className={s.cardCheck} aria-hidden="true" />}
            </button>
          )}
          {options.map((opt) => {
            const selected = effective === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                className={cx(s.aspectCard, selected && s.cardOn)}
                onClick={() => {
                  onChange(opt.value);
                  pop.close();
                }}
              >
                <span className={s.aspectPreviewBox}>
                  <RatioGlyph w={opt.w} h={opt.h} size={22} />
                </span>
                <div className={s.aspectText}>
                  <span className={s.aspectTopRow}>
                    <strong>{opt.label}</strong>
                    {selected && <Check size={13} className={s.cardCheck} aria-hidden="true" />}
                  </span>
                  <small>{opt.tag}</small>
                  <span className={s.pxMeta}>{opt.px}</span>
                </div>
              </button>
            );
          })}
        </div>
      </Popover>
    </>
  );
}

// ---------- 2. Size & Quality Popover Button ----------
const QUALITY_META: { value: Quality; label: string; desc: string; icon: typeof Zap }[] = [
  { value: "fast", label: "Nhanh", desc: "Nháp nhanh, tiết kiệm thời gian", icon: Zap },
  { value: "standard", label: "Chuẩn", desc: "Cân bằng độ nét & tốc độ", icon: Sparkles },
  { value: "best", label: "Cao nhất", desc: "Chi tiết tối đa cho ấn phẩm", icon: Gem },
];

export function QualitySizePopoverButton({
  size,
  quality,
  onSizeChange,
  onQualityChange,
  placement = "top-start",
  compact = false,
}: {
  size: Size;
  quality: Quality;
  onSizeChange: (next: Size) => void;
  onQualityChange: (next: Quality) => void;
  placement?: PopPlacement;
  compact?: boolean;
}) {
  const pop = usePopover();
  const qLabel = QUALITY_META.find((q) => q.value === quality)?.label ?? "Chuẩn";

  return (
    <>
      <button
        ref={pop.anchor}
        type="button"
        className={cx(s.capsule, pop.open && s.capsuleOpen)}
        aria-haspopup="dialog"
        aria-expanded={pop.open}
        aria-label={`Độ phân giải và chất lượng: ${size.toUpperCase()} · ${qLabel}`}
        onClick={pop.toggle}
      >
        <Sparkles size={13} aria-hidden="true" />
        <span className={s.capsuleValue}>{compact ? (size === "2k" ? "2K" : "1K") : `${size === "2k" ? "2K" : "1K"} · ${qLabel}`}</span>
        <ChevronDown size={13} className={s.chevron} aria-hidden="true" />
      </button>

      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement={placement} width={276}>
        <div className={s.popStack}>
          <div className={s.popGroup}>
            <div className={s.groupLabel}>Độ phân giải</div>
            <div className={s.pillRow}>
              {(
                [
                  { value: "1k", label: "1K", sub: "~1 MP" },
                  { value: "2k", label: "2K", sub: "~4 MP" },
                ] as { value: Size; label: string; sub: string }[]
              ).map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  className={cx(s.choiceTile, size === opt.value && s.cardOn)}
                  onClick={() => onSizeChange(opt.value)}
                >
                  <strong>{opt.label}</strong>
                  <small>{opt.sub}</small>
                </button>
              ))}
            </div>
          </div>

          <div className={s.popDivider} />

          <div className={s.popGroup}>
            <div className={s.groupLabel}>Chất lượng render</div>
            <div className={s.listStack}>
              {QUALITY_META.map((opt) => {
                const selected = quality === opt.value;
                const QIcon = opt.icon;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    className={cx(s.listRow, selected && s.cardOn)}
                    onClick={() => {
                      onQualityChange(opt.value);
                      pop.close();
                    }}
                  >
                    <div className={s.listRowMain}>
                      <QIcon size={14} className={s.listRowIcon} aria-hidden="true" />
                      <div className={s.listCopy}>
                        <strong>{opt.label}</strong>
                        <small>{opt.desc}</small>
                      </div>
                    </div>
                    {selected && <Check size={14} className={s.cardCheck} aria-hidden="true" />}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </Popover>
    </>
  );
}

// ---------- 3. Variations Count Popover Button ----------
export function CountPopoverButton({
  value,
  onChange,
  placement = "top-start",
}: {
  value: number;
  onChange: (next: number) => void;
  placement?: PopPlacement;
}) {
  const pop = usePopover();
  return (
    <>
      <button
        ref={pop.anchor}
        type="button"
        className={cx(s.capsule, pop.open && s.capsuleOpen)}
        aria-haspopup="dialog"
        aria-expanded={pop.open}
        aria-label={`Số lượng biến thể: ${value}`}
        onClick={pop.toggle}
      >
        <Copy size={13} aria-hidden="true" />
        <span className={s.capsuleValue}>×{value}</span>
        <ChevronDown size={13} className={s.chevron} aria-hidden="true" />
      </button>
      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement={placement} title="Số ảnh mỗi lượt" width={208}>
        <div className={s.countRow}>
          {[1, 2, 3, 4].map((n) => (
            <button
              key={n}
              type="button"
              className={cx(s.countBtn, value === n && s.cardOn)}
              onClick={() => {
                onChange(n);
                pop.close();
              }}
            >
              {n}
            </button>
          ))}
        </div>
      </Popover>
    </>
  );
}

// ---------- 4. Create Advanced Popover Button ----------
export function CreateAdvancedPopoverButton({
  avoid,
  folder,
  onAvoidChange,
  onFolderChange,
  placement = "top-end",
}: {
  avoid: string;
  folder: string | null;
  onAvoidChange: (next: string) => void;
  onFolderChange: (next: string | null) => void;
  placement?: PopPlacement;
}) {
  const pop = usePopover();
  const hasActive = Boolean(avoid.trim()) || Boolean(folder);

  return (
    <>
      <button
        ref={pop.anchor}
        type="button"
        className={cx(s.iconCapsule, pop.open && s.capsuleOpen, hasActive && s.hasDot)}
        aria-haspopup="dialog"
        aria-expanded={pop.open}
        aria-label="Tùy chọn nâng cao"
        title="Tùy chọn nâng cao"
        onClick={pop.toggle}
      >
        <SlidersHorizontal size={14} aria-hidden="true" />
      </button>
      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement={placement} title="Tùy chọn nâng cao" width={312}>
        <div className={s.popStack}>
          <label className={s.fieldBlock}>
            <span className={s.groupLabel}>Tránh xuất hiện (Avoid)</span>
            <textarea
              className={cx(textareaClass, s.compactArea)}
              rows={2}
              placeholder="Ví dụ: chữ méo, tay thừa, logo lạ…"
              value={avoid}
              onChange={(e) => onAvoidChange(e.target.value)}
            />
          </label>

          <div className={s.popDivider} />

          <div className={s.fieldBlock}>
            <span className={s.groupLabel}>Thư mục lưu</span>
            <FolderPicker value={folder} onChange={onFolderChange} prefix="Lưu vào" />
          </div>
        </div>
      </Popover>
    </>
  );
}

// ---------- 8. Small Helper Capsule Trigger ----------
export function PlatformOverlayButton({
  icon,
  label,
  children,
  placement = "bottom-start",
  width = 236,
}: {
  icon?: ReactNode;
  label: string;
  children: (close: () => void) => ReactNode;
  placement?: PopPlacement;
  width?: number;
}) {
  const pop = usePopover();
  return (
    <>
      <button
        ref={pop.anchor}
        type="button"
        className={cx(s.capsule, pop.open && s.capsuleOpen)}
        aria-haspopup="dialog"
        aria-expanded={pop.open}
        aria-label={label}
        onClick={pop.toggle}
      >
        {icon ?? <Volume2 size={13} aria-hidden="true" />}
        <span className={s.capsuleValue}>{label}</span>
        <ChevronDown size={13} className={s.chevron} aria-hidden="true" />
      </button>
      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement={placement} width={width}>
        {children(pop.close)}
      </Popover>
    </>
  );
}
