import { useRef, type ReactNode } from "react";
import {
  Camera,
  Check,
  ChevronDown,
  Copy,
  Image as ImageIcon,
  Mic,
  Music2,
  Play,
  SlidersHorizontal,
  Sparkles,
  Upload,
  Volume2,
} from "lucide-react";
import type {
  Aspect,
  Quality,
  Size,
  Video3DAspect,
  Video3DBgm,
  Video3DCameraMotion,
  Video3DTransition,
  Video3DVoiceOption,
} from "../../lib/api";
import { FolderPicker } from "../folders/FolderPicker";
import { Popover, Spinner, Switch, cx, inputClass, textareaClass, usePopover } from "../ui";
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

export const VIDEO_ASPECT_META: AspectMeta<Video3DAspect>[] = [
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
export function AspectPopoverButton<T extends Aspect | Video3DAspect>({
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
const QUALITY_META: { value: Quality; label: string; desc: string }[] = [
  { value: "fast", label: "Nhanh", desc: "Nháp nhanh, tiết kiệm thời gian" },
  { value: "standard", label: "Chuẩn", desc: "Cân bằng độ nét & tốc độ" },
  { value: "best", label: "Cao nhất", desc: "Chi tiết tối đa cho ấn phẩm" },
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
                    <div className={s.listCopy}>
                      <strong>{opt.label}</strong>
                      <small>{opt.desc}</small>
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

// ---------- 5. Video Audio & KorvaTTS Voice Popover Button ----------
const BGM_CHOICES: { value: Video3DBgm; label: string }[] = [
  { value: "ambient", label: "Êm dịu" },
  { value: "upbeat", label: "Sôi động" },
  { value: "custom", label: "MP3 riêng" },
  { value: "none", label: "Tắt" },
];

const RATE_CHOICES: { value: string; label: string }[] = [
  { value: "-6%", label: "Chậm" },
  { value: "+0%", label: "Chuẩn" },
  { value: "+10%", label: "Nhanh" },
];

export function AudioVoicePopoverButton({
  voices,
  voice,
  voiceRate,
  bgm,
  previewingVoiceId,
  uploadingAudio,
  onVoiceChange,
  onRateChange,
  onBgmChange,
  onPreviewVoice,
  onUploadAudio,
  placement = "top-start",
}: {
  voices: Video3DVoiceOption[];
  voice: string;
  voiceRate: string;
  bgm: Video3DBgm;
  previewingVoiceId: string | null;
  uploadingAudio: boolean;
  onVoiceChange: (voiceId: string) => void;
  onRateChange: (rate: string) => void;
  onBgmChange: (bgm: Video3DBgm) => void;
  onPreviewVoice: (voiceId: string) => void;
  onUploadAudio: (files: FileList | null) => void;
  placement?: PopPlacement;
}) {
  const pop = usePopover();
  const fileRef = useRef<HTMLInputElement>(null);
  const voiceObj = voices.find((v) => v.id === voice);
  const shortVoice = voice === "none" ? "Tắt giọng" : (voiceObj?.label.split(" · ")[0] ?? "KorvaTTS");
  const shortBgm = BGM_CHOICES.find((b) => b.value === bgm)?.label ?? "Êm dịu";

  return (
    <>
      <button
        ref={pop.anchor}
        type="button"
        className={cx(s.capsule, pop.open && s.capsuleOpen)}
        aria-haspopup="dialog"
        aria-expanded={pop.open}
        aria-label={`Âm thanh và giọng đọc: ${shortVoice} · ${shortBgm}`}
        onClick={pop.toggle}
      >
        <Mic size={13} aria-hidden="true" />
        <span className={s.capsuleValue}>
          {shortVoice} · {shortBgm}
        </span>
        <ChevronDown size={13} className={s.chevron} aria-hidden="true" />
      </button>

      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement={placement} width={348}>
        <div className={s.popStack}>
          <div className={s.popGroup}>
            <div className={s.groupHeader}>
              <span className={s.groupLabel}>Giọng đọc KorvaTTS ($0)</span>
              <div className={s.miniRates}>
                {RATE_CHOICES.map((r) => (
                  <button
                    key={r.value}
                    type="button"
                    className={cx(s.miniChip, voiceRate === r.value && s.cardOn)}
                    onClick={() => onRateChange(r.value)}
                  >
                    {r.label}
                  </button>
                ))}
              </div>
            </div>
            <div className={s.voiceList}>
              {voices.map((v) => {
                const selected = voice === v.id;
                const [name, desc] = v.label.split(" · ");
                const isPreviewing = previewingVoiceId === v.id;
                return (
                  <div key={v.id} className={cx(s.voiceItem, selected && s.cardOn)}>
                    <button type="button" className={s.voiceSelectBtn} onClick={() => onVoiceChange(v.id)}>
                      <span className={s.voiceText}>
                        <strong>{name}</strong>
                        <small>{desc || (v.id === "none" ? "Chỉ nhạc nền & SFX" : "Giọng tiếng Việt")}</small>
                      </span>
                      {selected && <Check size={14} className={s.cardCheck} aria-hidden="true" />}
                    </button>
                    {v.id !== "none" && (
                      <button
                        type="button"
                        className={s.playBtn}
                        aria-label={`Nghe thử ${name}`}
                        title={`Nghe thử ${name}`}
                        disabled={Boolean(previewingVoiceId)}
                        onClick={() => onPreviewVoice(v.id)}
                      >
                        {isPreviewing ? <Spinner size={12} /> : <Play size={11} aria-hidden="true" />}
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          <div className={s.popDivider} />

          <div className={s.popGroup}>
            <div className={s.groupHeader}>
              <span className={s.groupLabel}>
                <Music2 size={12} aria-hidden="true" /> Nhạc nền (BGM)
              </span>
              <button
                type="button"
                className={s.linkBtn}
                disabled={uploadingAudio}
                onClick={() => fileRef.current?.click()}
              >
                <Upload size={11} aria-hidden="true" />
                {uploadingAudio ? "Đang tải…" : "Tải MP3"}
              </button>
            </div>
            <div className={s.bgmRow}>
              {BGM_CHOICES.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  className={cx(s.bgmPill, bgm === opt.value && s.cardOn)}
                  onClick={() => onBgmChange(opt.value)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
          <input
            ref={fileRef}
            type="file"
            accept="audio/*"
            hidden
            onChange={(e) => {
              onUploadAudio(e.target.files);
              e.target.value = "";
            }}
          />
        </div>
      </Popover>
    </>
  );
}

// ---------- 6. Camera Motion & Transition Popover Button ----------
const CAMERA_CHOICES: { value: Video3DCameraMotion; label: string; desc: string }[] = [
  { value: "push", label: "Push-in", desc: "Zoom mượt vào tâm chủ thể" },
  { value: "orbit", label: "Orbit", desc: "Lướt ngang & nghiêng nhẹ" },
  { value: "handheld", label: "Handheld", desc: "Rung thở tự nhiên kiểu POV" },
  { value: "parallax", label: "Parallax", desc: "Khung nổi trên nền mờ sâu" },
];

const TRANSITION_CHOICES: { value: Video3DTransition; label: string }[] = [
  { value: "fade", label: "Fade" },
  { value: "zoom", label: "Zoom" },
  { value: "slide", label: "Slide" },
  { value: "cut", label: "Cut" },
];

export function CameraMotionPopoverButton({
  cameraMotion,
  transition,
  onChange,
  placement = "bottom-end",
}: {
  cameraMotion: Video3DCameraMotion;
  transition: Video3DTransition;
  onChange: (patch: { cameraMotion?: Video3DCameraMotion; transition?: Video3DTransition }) => void;
  placement?: PopPlacement;
}) {
  const pop = usePopover();
  const cLabel = CAMERA_CHOICES.find((c) => c.value === cameraMotion)?.label ?? "Push-in";
  const tLabel = TRANSITION_CHOICES.find((t) => t.value === transition)?.label ?? "Fade";

  return (
    <>
      <button
        ref={pop.anchor}
        type="button"
        className={cx(s.capsule, s.capsuleFull, pop.open && s.capsuleOpen)}
        aria-haspopup="dialog"
        aria-expanded={pop.open}
        aria-label={`Chuyển động camera: ${cLabel} · ${tLabel}`}
        onClick={pop.toggle}
      >
        <Camera size={13} aria-hidden="true" />
        <span className={s.capsuleValue}>
          {cLabel} · {tLabel}
        </span>
        <ChevronDown size={13} className={s.chevron} aria-hidden="true" />
      </button>

      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement={placement} width={296}>
        <div className={s.popStack}>
          <div className={s.popGroup}>
            <div className={s.groupLabel}>Chuyển động camera</div>
            <div className={s.listStack}>
              {CAMERA_CHOICES.map((opt) => {
                const selected = cameraMotion === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    className={cx(s.listRow, selected && s.cardOn)}
                    onClick={() => onChange({ cameraMotion: opt.value })}
                  >
                    <div className={s.listCopy}>
                      <strong>{opt.label}</strong>
                      <small>{opt.desc}</small>
                    </div>
                    {selected && <Check size={14} className={s.cardCheck} aria-hidden="true" />}
                  </button>
                );
              })}
            </div>
          </div>

          <div className={s.popDivider} />

          <div className={s.popGroup}>
            <div className={s.groupLabel}>Chuyển cảnh</div>
            <div className={s.bgmRow}>
              {TRANSITION_CHOICES.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  className={cx(s.bgmPill, transition === opt.value && s.cardOn)}
                  onClick={() => onChange({ transition: opt.value })}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      </Popover>
    </>
  );
}

// ---------- 7. Video Advanced Popover Button ----------
const DURATION_PRESETS = [15, 20, 30, 45, 60];

export function VideoAdvancedPopoverButton({
  duration,
  fps,
  hud,
  captions,
  folder,
  onDurationDraft,
  onSave,
  placement = "top-end",
}: {
  duration: number;
  fps: number;
  hud: boolean;
  captions: boolean;
  folder: string | null;
  onDurationDraft: (val: number) => void;
  onSave: (patch: { duration?: number; fps?: number; hud?: boolean; captions?: boolean; folder?: string | null }) => void;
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
        aria-label={`Thiết lập xuất video: ${fps} fps · ${Math.round(duration)}s`}
        onClick={pop.toggle}
      >
        <SlidersHorizontal size={13} aria-hidden="true" />
        <span className={s.capsuleValue}>
          {fps} fps · {Math.round(duration)}s
        </span>
        <ChevronDown size={13} className={s.chevron} aria-hidden="true" />
      </button>

      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement={placement} title="Thiết lập xuất MP4" width={296}>
        <div className={s.popStack}>
          <div className={s.popGroup}>
            <div className={s.groupHeader}>
              <span className={s.groupLabel}>Thời lượng mục tiêu</span>
              <span className={s.pxMeta}>{Math.round(duration)}s</span>
            </div>
            <div className={s.durRow}>
              {DURATION_PRESETS.map((sec) => (
                <button
                  key={sec}
                  type="button"
                  className={cx(s.miniChip, Math.round(duration) === sec && s.cardOn)}
                  onClick={() => onSave({ duration: sec })}
                >
                  {sec}s
                </button>
              ))}
            </div>
            <input
              type="number"
              min={4}
              max={120}
              aria-label="Thời lượng tùy chỉnh (giây)"
              className={cx(inputClass, s.compactInput)}
              value={duration}
              onChange={(e) => onDurationDraft(Number(e.target.value))}
              onBlur={() => onSave({ duration: Math.max(4, Math.min(120, duration || 20)) })}
            />
          </div>

          <div className={s.popDivider} />

          <div className={s.popGroup}>
            <div className={s.groupLabel}>Khung hình (FPS)</div>
            <div className={s.pillRow}>
              {[24, 30].map((val) => (
                <button
                  key={val}
                  type="button"
                  className={cx(s.choiceTile, fps === val && s.cardOn)}
                  onClick={() => onSave({ fps: val })}
                >
                  <strong>{val} fps</strong>
                  <small>{val === 30 ? "Mượt chuẩn" : "Nháp nhẹ"}</small>
                </button>
              ))}
            </div>
          </div>

          <div className={s.popDivider} />

          <div className={s.switchRow}>
            <div>
              <strong className={s.switchTitle}>Nhãn phân cảnh (HUD)</strong>
              <small className={s.switchHint}>Hiện góc trên bên trái video</small>
            </div>
            <Switch checked={hud} onChange={(next) => onSave({ hud: next })} label="Hiện nhãn phân cảnh (HUD)" />
          </div>

          <div className={s.switchRow}>
            <div>
              <strong className={s.switchTitle}>Chèn cứng phụ đề (.srt)</strong>
              <small className={s.switchHint}>Ghi phụ đề trực tiếp vào MP4</small>
            </div>
            <Switch checked={captions} onChange={(next) => onSave({ captions: next })} label="Chèn cứng phụ đề (.srt)" />
          </div>

          <div className={s.popDivider} />

          <div className={s.fieldBlock}>
            <span className={s.groupLabel}>Thư mục lưu</span>
            <FolderPicker value={folder} onChange={(next) => onSave({ folder: next })} prefix="Lưu vào" />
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
