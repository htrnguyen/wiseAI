// Settings for the selected node: the same prompt box, options and folder picker as Create.
import { useRef, useState } from "react";
import type { Edge } from "@xyflow/react";
import {
  Brush,
  Camera,
  Clapperboard,
  Copy,
  Crop,
  FileText,
  Film,
  GripVertical,
  Image as ImageIcon,
  ImagePlus,
  MessageSquareText,
  Package,
  RotateCw,
  Scissors,
  Sparkles,
  Trash2,
  Type,
  UserRound,
  X,
} from "lucide-react";
import type {
  Asset,
  BannerPosition,
  BannerTheme,
  GenerateSettings,
  NodeState,
  RemoveBackgroundNodeData,
  SocialCopyPlatform,
  SocialCopyResult,
  SocialCopyTone,
  VideoAspect,
  VideoMode,
} from "../lib/api";
import { isMac, shortcut } from "../lib/keys";
import { ImproveButton, PromptBox } from "../components/composer/PromptBox";
import { OptionsBar } from "../components/composer/OptionsBar";
import { MarkArea } from "../components/composer/MarkArea";
import { uploadImages } from "../components/composer/ImageStrip";
import { FolderPicker } from "../components/folders/FolderPicker";
import { Button, IconButton, Segmented, Spinner, Switch, cx, inputClass, textareaClass, toast } from "../components/ui";
import { rememberAsset, useAsset } from "./assets";
import {
  DEFAULT_PROMPT_FORMAT,
  MAX_KOL_ASSETS,
  MAX_PRODUCT_ASSETS,
  inheritedRefIds,
  nodeTitle,
  sourceAssetCount,
  type BannerOverlayFlowNode,
  type ExtractFrameFlowNode,
  type FlowNode,
  type GenerateFlowNode,
  type ImageFlowNode,
  type KolFlowNode,
  type ProductFlowNode,
  type PromptPlanFlowNode,
  type ResizeCropFlowNode,
  type SocialCopyFlowNode,
  type StitchVideoFlowNode,
  type VideoFlowNode,
} from "./graph";
import s from "./flow.module.css";

interface Props {
  node: FlowNode;
  nodes: FlowNode[];
  edges: Edge[];
  /** The workflow's own save folder (null = the app's default folder). */
  workflowFolder: string | null;
  states: Record<string, NodeState> | null;
  onChange: (id: string, patch: Record<string, unknown>, key?: string) => void;
  onClose: () => void;
  onDelete: (id: string) => void;
  onDuplicate: () => void;
  /** A mask made on an image node: add it as a new image wired to the same targets. */
  onMask: (imageNodeId: string, mask: Asset) => void;
  onPromptPlanCountChange?: (id: string, count: number) => void;
  onRerunFromNode?: (id: string) => void;
  canRerunFromNode?: boolean;
  onRun: () => void;
}

const ALL_RATIOS: VideoAspect[] = ["9:16", "3:4", "4:5", "1:1", "4:3", "16:9"];

export function NodePanel(props: Props) {
  const { node, nodes, onClose, onDelete, onDuplicate, onRerunFromNode, canRerunFromNode } = props;
  const isSource = node.type === "image" || node.type === "kol" || node.type === "product" || node.type === "note";
  const icon =
    node.type === "image" ? (
      <ImageIcon size={17} />
    ) : node.type === "kol" ? (
      <UserRound size={17} />
    ) : node.type === "product" ? (
      <Package size={17} />
    ) : node.type === "generate" ? (
      <Sparkles size={17} />
    ) : node.type === "promptPlan" ? (
      <MessageSquareText size={17} />
    ) : node.type === "video" ? (
      <Clapperboard size={17} />
    ) : node.type === "extractFrame" ? (
      <Camera size={17} />
    ) : node.type === "stitchVideo" ? (
      <Film size={17} />
    ) : node.type === "bannerOverlay" ? (
      <Type size={17} />
    ) : node.type === "resizeCrop" ? (
      <Crop size={17} />
    ) : node.type === "socialCopy" ? (
      <FileText size={17} />
    ) : (
      <Scissors size={17} />
    );
  return (
    <aside className={s.panel} aria-label="Cấu hình bước">
      <div className={s.panelHeader}>
        {icon}
        <div className={s.panelTitle}>{nodeTitle(node, nodes)}</div>
        <IconButton label="Đóng (Esc)" onClick={onClose}>
          <X size={18} />
        </IconButton>
      </div>
      <div className={s.panelBody}>
        {node.type === "generate" && <GenerateSettingsPanel {...props} node={node} />}
        {node.type === "promptPlan" && <PromptPlanSettingsPanel {...props} node={node} />}
        {node.type === "video" && <VideoSettingsPanel {...props} node={node} />}
        {node.type === "extractFrame" && <ExtractFrameSettingsPanel {...props} node={node} />}
        {node.type === "stitchVideo" && <StitchVideoSettingsPanel {...props} node={node} />}
        {node.type === "bannerOverlay" && <BannerOverlaySettingsPanel {...props} node={node} />}
        {node.type === "resizeCrop" && <ResizeCropSettingsPanel {...props} node={node} />}
        {node.type === "socialCopy" && <SocialCopySettingsPanel {...props} node={node} />}
        {node.type === "kol" && <MultiRefSettingsPanel node={node} maxCount={MAX_KOL_ASSETS} roleLabel="KOL" onChange={props.onChange} />}
        {node.type === "product" && <MultiRefSettingsPanel node={node} maxCount={MAX_PRODUCT_ASSETS} roleLabel="Sản phẩm" onChange={props.onChange} />}
        {node.type === "image" && <ImageSettingsPanel {...props} node={node} />}
        {node.type === "removeBackground" && (
          <>
            <p className={s.muted}>Tách chủ thể ra khỏi nền và lưu thành PNG trong suốt. Nối 1 ảnh vào bước này.</p>
            <div className={s.section}>
              <Segmented
                label="Chất lượng"
                value={(node.data as RemoveBackgroundNodeData).quality ?? "standard"}
                onChange={(quality) => props.onChange(node.id, { quality })}
                options={[
                  { value: "fast", label: "Nhanh" },
                  { value: "standard", label: "Chuẩn" },
                  { value: "best", label: "Cao" },
                ]}
              />
            </div>
            <FolderSection {...props} />
          </>
        )}
      </div>
      <div className={s.panelFooter}>
        {!isSource && canRerunFromNode && onRerunFromNode && (
          <Button
            size="sm"
            variant="primary"
            icon={<RotateCw size={14} />}
            title="Chạy lại từ bước này trở đi và giữ nguyên kết quả các bước trước"
            onClick={() => onRerunFromNode(node.id)}
          >
            Chạy từ đây
          </Button>
        )}
        <Button size="sm" icon={<Copy size={15} />} onClick={onDuplicate} title={`Nhân bản (${shortcut("D")})`}>
          Nhân bản
        </Button>
        <span className={s.grow} />
        <Button size="sm" variant="ghost" icon={<Trash2 size={15} />} onClick={() => onDelete(node.id)} title={`Xóa (${isMac ? "⌫" : "Del"})`}>
          Xóa
        </Button>
      </div>
    </aside>
  );
}

// ---------- AI Video (Google Flow API) ----------
function VideoSettingsPanel({ node, onChange, workflowFolder }: Props & { node: VideoFlowNode }) {
  const data = node.data;
  return (
    <>
      <p className={s.muted}>Tạo video AI qua cổng API Video đã cấu hình và lưu MP4 vào thư mục đầu ra.</p>
      <div className={s.section}>
        <label className={s.label}>Mô tả chuyển động</label>
        <textarea
          className={textareaClass}
          rows={4}
          placeholder="Mô tả chủ thể, chuyển động, ánh sáng và góc máy…"
          value={data.prompt ?? ""}
          onChange={(e) => onChange(node.id, { prompt: e.target.value }, "prompt")}
        />
      </div>
      <div className={s.section}>
        <Segmented<VideoMode>
          label="Chế độ"
          value={data.mode ?? "frames"}
          onChange={(mode) => onChange(node.id, { mode })}
          options={[
            { value: "text", label: "Văn bản" },
            { value: "frames", label: "Ảnh đầu–cuối" },
            { value: "ingredients", label: "Tham chiếu" },
          ]}
        />
      </div>
      <div className={s.section}>
        <Segmented<VideoAspect>
          label="Tỷ lệ"
          value={data.aspect ?? "9:16"}
          onChange={(aspect) => onChange(node.id, { aspect })}
          options={ALL_RATIOS.map((r) => ({ value: r, label: r }))}
        />
      </div>
      <div className={s.section}>
        <Segmented<string>
          label="Thời lượng"
          value={String(data.duration ?? 8)}
          onChange={(duration) => onChange(node.id, { duration: Number(duration) })}
          options={[
            { value: "5", label: "5s" },
            { value: "8", label: "8s" },
            { value: "10", label: "10s" },
          ]}
        />
      </div>
      <div className={s.section}>
        <label className={s.label}>Đổi model riêng (tùy chọn)</label>
        <input
          className={inputClass}
          type="text"
          placeholder="Mặc định từ API Video"
          value={data.model ?? ""}
          onChange={(e) => onChange(node.id, { model: e.target.value }, "model")}
        />
      </div>
      <div className={s.section}>
        <label className={s.label}>Thư mục lưu</label>
        <FolderPicker value={data.folder ?? workflowFolder} onChange={(folder) => onChange(node.id, { folder })} />
      </div>
    </>
  );
}

// ---------- Extract Frame ----------
function ExtractFrameSettingsPanel({ node, onChange, ...rest }: Props & { node: ExtractFrameFlowNode }) {
  return (
    <>
      <p className={s.muted}>Trích 1 ảnh PNG sắc nét bằng FFmpeg từ video đầu vào để nối tiếp sang cảnh quay kế tiếp.</p>
      <div className={s.section}>
        <div className={s.sectionLabel}>Khung hình cần lấy</div>
        <Segmented<"first" | "last">
          label="Vị trí khung hình"
          value={node.data.position ?? "last"}
          onChange={(position) => onChange(node.id, { position })}
          options={[
            { value: "last", label: "Khung cuối" },
            { value: "first", label: "Khung đầu" },
          ]}
        />
      </div>
      <FolderSection node={node} onChange={onChange} {...rest} />
    </>
  );
}

// ---------- Stitch Video ----------
function StitchVideoSettingsPanel({ node, nodes, onChange, ...rest }: Props & { node: StitchVideoFlowNode }) {
  const data = node.data;
  const move = (idx: number, delta: -1 | 1) => {
    const next = [...(data.inputs ?? [])];
    const target = idx + delta;
    if (target < 0 || target >= next.length) return;
    [next[idx], next[target]] = [next[target], next[idx]];
    onChange(node.id, { inputs: next });
  };
  return (
    <>
      <p className={s.muted}>Tự chuẩn hóa độ phân giải, âm thanh và ghép nhiều video MP4 thành 1 video hoàn chỉnh bằng FFmpeg.</p>
      <div className={s.section}>
        <div className={s.sectionLabel}>Tỷ lệ video xuất</div>
        <Segmented<VideoAspect>
          label="Tỷ lệ xuất"
          value={data.ratio ?? "9:16"}
          onChange={(ratio) => onChange(node.id, { ratio })}
          options={ALL_RATIOS.map((r) => ({ value: r, label: r }))}
        />
      </div>
      <div className={s.section}>
        <div className={s.sectionLabel}>Tốc độ khung hình</div>
        <Segmented<string>
          label="FPS"
          value={String(data.fps ?? 30)}
          onChange={(v) => onChange(node.id, { fps: Number(v) === 24 ? 24 : 30 })}
          options={[
            { value: "24", label: "24 fps" },
            { value: "30", label: "30 fps" },
          ]}
        />
      </div>
      {data.inputs?.length > 0 && (
        <div className={s.section}>
          <div className={s.sectionLabel}>Thứ tự cảnh ghép ({data.inputs.length})</div>
          <div className={s.inputs}>
            {data.inputs.map((sid, idx) => {
              const src = nodes.find((n) => n.id === sid);
              if (!src) return null;
              return (
                <div key={sid} className={s.inputRow}>
                  <span className={s.chip}>{idx + 1}</span>
                  <div className={s.inputText}>
                    <div className={s.inputName}>{nodeTitle(src, nodes)}</div>
                  </div>
                  <div style={{ display: "flex", gap: 4 }}>
                    <Button size="sm" variant="ghost" disabled={idx === 0} onClick={() => move(idx, -1)}>
                      ↑
                    </Button>
                    <Button size="sm" variant="ghost" disabled={idx === data.inputs.length - 1} onClick={() => move(idx, 1)}>
                      ↓
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
      <FolderSection node={node} nodes={nodes} onChange={onChange} {...rest} />
    </>
  );
}

// ---------- Banner Overlay ----------
function BannerOverlaySettingsPanel({ node, onChange, ...rest }: Props & { node: BannerOverlayFlowNode }) {
  const data = node.data;
  return (
    <>
      <p className={s.muted}>
        Chèn tiêu đề tiếng Việt, nhãn khuyến mãi, nút kêu gọi và logo lên ảnh (không tốn thêm API). Nối ảnh thứ 2 làm logo PNG tùy chọn.
      </p>
      <div className={s.section}>
        <label className={s.label}>Tiêu đề chính</label>
        <input
          className={inputClass}
          type="text"
          placeholder="VD: Ưu đãi ra mắt hôm nay"
          value={data.headline ?? ""}
          onChange={(e) => onChange(node.id, { headline: e.target.value }, "headline")}
        />
      </div>
      <div className={s.section}>
        <label className={s.label}>Mô tả phụ</label>
        <input
          className={inputClass}
          type="text"
          placeholder="VD: Chính hãng · Giao nhanh toàn quốc"
          value={data.subtext ?? ""}
          onChange={(e) => onChange(node.id, { subtext: e.target.value }, "subtext")}
        />
      </div>
      <div className={s.section}>
        <label className={s.label}>Nhãn nổi bật</label>
        <input
          className={inputClass}
          type="text"
          placeholder="VD: GIẢM 30% · 299K"
          value={data.badge ?? ""}
          onChange={(e) => onChange(node.id, { badge: e.target.value }, "badge")}
        />
      </div>
      <div className={s.section}>
        <label className={s.label}>Nút kêu gọi (CTA)</label>
        <input
          className={inputClass}
          type="text"
          placeholder="VD: MUA NGAY"
          value={data.cta ?? ""}
          onChange={(e) => onChange(node.id, { cta: e.target.value }, "cta")}
        />
      </div>
      <div className={s.section}>
        <label className={s.label}>Thương hiệu / Watermark</label>
        <input
          className={inputClass}
          type="text"
          placeholder="VD: @wiseai.vn"
          value={data.brand ?? ""}
          onChange={(e) => onChange(node.id, { brand: e.target.value }, "brand")}
        />
      </div>
      <div className={s.section}>
        <div className={s.sectionLabel}>Vị trí đặt chữ</div>
        <Segmented<BannerPosition>
          label="Vị trí chữ"
          value={data.position ?? "bottom"}
          onChange={(position) => onChange(node.id, { position })}
          options={[
            { value: "bottom", label: "Dưới" },
            { value: "center", label: "Giữa" },
            { value: "top", label: "Trên" },
          ]}
        />
      </div>
      <div className={s.section}>
        <div className={s.sectionLabel}>Phong cách màu</div>
        <Segmented<BannerTheme>
          label="Phong cách"
          value={data.theme ?? "dark"}
          onChange={(theme) => onChange(node.id, { theme })}
          options={[
            { value: "dark", label: "Tối" },
            { value: "light", label: "Sáng" },
            { value: "promo", label: "Sale" },
            { value: "luxury", label: "Sang" },
          ]}
        />
      </div>
      <FolderSection node={node} onChange={onChange} {...rest} />
    </>
  );
}

// ---------- Resize / Smart Crop ----------
function ResizeCropSettingsPanel({ node, onChange, ...rest }: Props & { node: ResizeCropFlowNode }) {
  const ratios = Array.isArray(node.data.ratios) ? node.data.ratios : ["1:1"];
  const toggleRatio = (ratio: VideoAspect) => {
    const exists = ratios.includes(ratio);
    if (exists && ratios.length === 1) return;
    const next = exists ? ratios.filter((r) => r !== ratio) : [...ratios, ratio].slice(0, 6);
    onChange(node.id, { ratios: next });
  };
  return (
    <>
      <p className={s.muted}>Xuất đồng loạt 1 ảnh sang tối đa 6 kích thước chuẩn mạng xã hội và sàn TMĐT bằng Pillow.</p>
      <div className={s.section}>
        <div className={s.sectionLabel}>Chọn tỷ lệ cần xuất ({ratios.length})</div>
        <div className={s.ratioChipGrid}>
          {ALL_RATIOS.map((r) => {
            const active = ratios.includes(r);
            return (
              <button
                key={r}
                type="button"
                className={cx(s.ratioToggleBtn, active && s.ratioToggleBtnOn)}
                onClick={() => toggleRatio(r)}
              >
                {r}
              </button>
            );
          })}
        </div>
      </div>
      <div className={s.section}>
        <div className={s.sectionLabel}>Kiểu căn khung</div>
        <Segmented<"cover" | "contain">
          label="Kiểu cắt"
          value={node.data.fit ?? "cover"}
          onChange={(fit) => onChange(node.id, { fit })}
          options={[
            { value: "cover", label: "Cắt đầy khung" },
            { value: "contain", label: "Giữ nguyên + nền mờ" },
          ]}
        />
      </div>
      <FolderSection node={node} onChange={onChange} {...rest} />
    </>
  );
}

// ---------- Social Copy ----------
function SocialCopySettingsPanel({ node, states, onChange }: Props & { node: SocialCopyFlowNode }) {
  const data = node.data;
  let parsed: SocialCopyResult | null = null;
  const rawResult = states?.[node.id]?.result;
  if (rawResult) {
    try {
      parsed = JSON.parse(rawResult) as SocialCopyResult;
    } catch {
      parsed = null;
    }
  }
  const fullText = parsed
    ? [
        parsed.hooks?.length ? `Hook gợi ý:\n${parsed.hooks.map((h, i) => `${i + 1}. ${h}`).join("\n")}` : "",
        parsed.caption,
        parsed.cta,
        (parsed.hashtags ?? []).join(" "),
      ]
        .filter(Boolean)
        .join("\n\n")
    : "";
  return (
    <>
      <p className={s.muted}>Dùng LLM đọc ảnh/ghi chú sản phẩm để viết hook mở đầu, caption, CTA và hashtag sẵn sàng đăng.</p>
      <div className={s.section}>
        <div className={s.sectionLabel}>Nền tảng</div>
        <Segmented<SocialCopyPlatform>
          label="Nền tảng"
          value={data.platform ?? "tiktok"}
          onChange={(platform) => onChange(node.id, { platform })}
          options={[
            { value: "tiktok", label: "TikTok" },
            { value: "facebook", label: "FB" },
            { value: "instagram", label: "IG" },
            { value: "threads", label: "Threads" },
            { value: "shopee", label: "Shopee" },
          ]}
        />
      </div>
      <div className={s.section}>
        <div className={s.sectionLabel}>Giọng văn</div>
        <Segmented<SocialCopyTone>
          label="Giọng văn"
          value={data.tone ?? "sales"}
          onChange={(tone) => onChange(node.id, { tone })}
          options={[
            { value: "sales", label: "Bán hàng" },
            { value: "luxury", label: "Sang" },
            { value: "story", label: "Kể chuyện" },
            { value: "casual", label: "Trẻ" },
          ]}
        />
      </div>
      <div className={s.section}>
        <label className={s.label}>Ghi chú / ưu đãi cần nhấn mạnh</label>
        <textarea
          className={textareaClass}
          rows={4}
          placeholder="VD: Freeship đơn từ 199k, phù hợp da nhạy cảm, nhấn mạnh công dụng sau 7 ngày…"
          value={data.brief ?? ""}
          onChange={(e) => onChange(node.id, { brief: e.target.value }, "brief")}
        />
      </div>
      {parsed && (
        <div className={s.section}>
          <div className={s.sectionLabel}>
            Kết quả gần nhất
            <Button size="sm" variant="ghost" icon={<Copy size={13} />} onClick={() => navigator.clipboard?.writeText(fullText).then(() => toast("Đã sao chép toàn bộ"))}>
              Chép hết
            </Button>
          </div>
          <div className={s.planResultItem}>
            {parsed.hooks?.length > 0 && (
              <div className={s.copyHooks}>
                {parsed.hooks.map((h, i) => (
                  <div key={i} className={s.copyHookLine}>
                    <strong>Hook {i + 1}:</strong> {h}
                  </div>
                ))}
              </div>
            )}
            <p className={s.planResultText}>{parsed.caption}</p>
            {parsed.cta && <p className={s.planResultText}><strong>CTA:</strong> {parsed.cta}</p>}
            {parsed.hashtags?.length > 0 && <p className={s.muted}>{parsed.hashtags.join(" ")}</p>}
          </div>
        </div>
      )}
    </>
  );
}

// ---------- Generate ----------
function GenerateSettingsPanel({ node, nodes, edges, states, onChange, onRun, ...rest }: Props & { node: GenerateFlowNode }) {
  const data = node.data;
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const inheritedIds = inheritedRefIds(node.id, nodes, edges);
  const effectiveIds = Array.from(new Set([...inheritedIds, ...data.inputs]));
  const imageAssets = effectiveIds
    .map((i) => byId.get(i))
    .filter((n): n is ImageFlowNode => n?.type === "image" && !!n.data.asset)
    .map((n) => n.data.asset as string);
  const settings: GenerateSettings = {
    aspect: data.aspect,
    size: data.size,
    quality: data.quality,
    count: data.count,
    transparent: data.transparent,
    avoid: data.avoid ?? data.advanced?.negative ?? "",
  };
  const set = (patch: Record<string, unknown>, key?: string) => onChange(node.id, patch, key);

  return (
    <>
      <div className={s.section}>
        <div className={s.promptCard}>
          <PromptBox
            value={data.prompt}
            onChange={(prompt) => set({ prompt }, `prompt:${node.id}`)}
            placeholder={
              data.inputs.length
                ? "Describe what to do — e.g. put image 2 on the table in image 1"
                : "Describe the image to create…"
            }
            onSubmit={onRun}
            minHeight={88}
          />
          <div className={s.promptTools}>
            <ImproveButton
              prompt={data.prompt}
              images={imageAssets}
              onChange={(prompt) => set({ prompt })}
            />
          </div>
        </div>
      </div>

      {inheritedIds.length > 0 && (
        <div className={s.section}>
          <div className={s.sectionLabel}>
            Tự nhận từ bước Prompt
            <span className={s.sectionHint}>Auto-forwarded</span>
          </div>
          <div className={s.inputs}>
            {inheritedIds.map((sourceId) => {
              const source = byId.get(sourceId);
              if (!source) return null;
              const c = sourceAssetCount(source);
              return (
                <div key={sourceId} className={cx(s.inputRow, s.inputRowStatic)}>
                  <InputThumb source={source} state={states?.[source.id]} />
                  <div className={s.inputText}>
                    <div className={s.inputName}>{nodeTitle(source, nodes)}</div>
                    <div className={s.inputSource}>{c === 0 ? "Empty (optional)" : c === 1 ? "1 photo" : `${c} photos`}</div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      <div className={s.section}>
        <div className={s.sectionLabel}>
          {inheritedIds.length > 0 ? "Additional input images" : "Input images"}
          <span className={s.sectionHint}>{data.inputs.length ? "Drag to reorder" : ""}</span>
        </div>
        {data.inputs.length ? (
          <InputList node={node} nodes={nodes} states={states} onReorder={(inputs) => set({ inputs }, "reorder")} />
        ) : (
          <p className={s.muted}>
            {inheritedIds.length > 0
              ? "Không cần thêm ảnh — ảnh KOL và Sản phẩm nối vào bước Prompt sẽ tự truyền sang."
              : "Connect images into this node to edit or combine them — or leave it empty to create from the prompt alone."}
          </p>
        )}
        {data.inputs.length > 0 && <p className={s.sectionHint}>Write "image 1", "image 2" in the prompt to refer to them.</p>}
      </div>

      <div className={s.section}>
        <div className={s.sectionLabel}>Options</div>
        <OptionsBar
          value={settings}
          hasImages={effectiveIds.length > 0}
          onChange={(v) =>
            set({ aspect: v.aspect, size: v.size, quality: v.quality, count: v.count, transparent: v.transparent, avoid: v.avoid }, `options:${node.id}`)
          }
        />
      </div>

      <div className={s.switchRow}>
        <div>
          <div className={s.switchText}>Auto-improve</div>
          <div className={s.switchHint}>Improve the prompt with the input images when this step starts.</div>
        </div>
        <Switch checked={data.autoImprove} onChange={(autoImprove) => set({ autoImprove })} label="Auto-improve" />
      </div>

      <FolderSection node={node} nodes={nodes} edges={edges} states={states} onChange={onChange} onRun={onRun} {...rest} />
    </>
  );
}

function InputList({
  node,
  nodes,
  states,
  onReorder,
}: {
  node: GenerateFlowNode;
  nodes: FlowNode[];
  states: Record<string, NodeState> | null;
  onReorder: (inputs: string[]) => void;
}) {
  const [dragIndex, setDragIndex] = useState<number | null>(null);
  const [overIndex, setOverIndex] = useState<number | null>(null);
  const inputs = node.data.inputs;

  function drop(to: number) {
    if (dragIndex === null || dragIndex === to) return;
    const next = [...inputs];
    const [moved] = next.splice(dragIndex, 1);
    next.splice(to, 0, moved);
    onReorder(next);
  }

  return (
    <div className={s.inputs}>
      {inputs.map((sourceId, i) => {
        const source = nodes.find((n) => n.id === sourceId);
        if (!source) return null;
        return (
          <div
            key={sourceId}
            className={cx(s.inputRow, dragIndex === i && s.dragging, overIndex === i && dragIndex !== i && s.over)}
            draggable
            onDragStart={(e) => {
              setDragIndex(i);
              e.dataTransfer.effectAllowed = "move";
              e.dataTransfer.setData("text/plain", sourceId);
            }}
            onDragEnter={() => setOverIndex(i)}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              drop(i);
              setDragIndex(null);
              setOverIndex(null);
            }}
            onDragEnd={() => {
              setDragIndex(null);
              setOverIndex(null);
            }}
          >
            <InputThumb source={source} state={states?.[source.id]} />
            <div className={s.inputText}>
              <div className={s.inputName}>image {i + 1}</div>
              <div className={s.inputSource}>{nodeTitle(source, nodes)}</div>
            </div>
            <GripVertical size={16} className={s.grip} />
          </div>
        );
      })}
    </div>
  );
}

function InputThumb({ source, state }: { source: FlowNode; state?: NodeState }) {
  const assetId =
    source.type === "image"
      ? source.data.asset
      : source.type === "kol" || source.type === "product"
        ? (source.data.assets?.[0] ?? null)
        : null;
  const asset = useAsset(assetId);
  const src = asset?.thumb ?? state?.outputs?.[0]?.thumb;
  return (
    <div className={cx(s.inputThumb, "checker")}>
      {src ? (
        <img src={src} alt="" />
      ) : source.type === "kol" ? (
        <UserRound size={16} />
      ) : source.type === "product" ? (
        <Package size={16} />
      ) : source.type === "generate" ? (
        <Sparkles size={16} />
      ) : source.type === "removeBackground" ? (
        <Scissors size={16} />
      ) : (
        <ImageIcon size={16} />
      )}
    </div>
  );
}

function MultiRefThumb({ assetId, onRemove }: { assetId: string; onRemove: () => void }) {
  const asset = useAsset(assetId);
  return (
    <div className={s.multiRefTile}>
      {asset ? <img src={asset.thumb} alt={asset.name} style={{ width: "100%", height: "100%", objectFit: "cover" }} /> : <Spinner size={14} />}
      <button type="button" className={s.multiRefRemove} aria-label="Remove photo" onClick={onRemove} style={{ opacity: 1 }}>
        <X size={11} />
      </button>
    </div>
  );
}

function MultiRefSettingsPanel({
  node,
  maxCount,
  roleLabel,
  onChange,
}: {
  node: KolFlowNode | ProductFlowNode;
  maxCount: number;
  roleLabel: string;
  onChange: Props["onChange"];
}) {
  const fileInput = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const assets = (node.data.assets ?? []).filter(Boolean);
  const notes = node.data.notes ?? "";

  async function addFiles(files: FileList) {
    const remaining = maxCount - assets.length;
    if (remaining <= 0) {
      toast(`${roleLabel} accepts up to ${maxCount} photos`, { tone: "error" });
      return;
    }
    setBusy(true);
    try {
      const uploaded = await uploadImages(files);
      if (!uploaded.length) {
        toast("No valid images selected", { tone: "error" });
        return;
      }
      uploaded.forEach(rememberAsset);
      const next = [...assets, ...uploaded.slice(0, remaining).map((a) => a.id)];
      if (uploaded.length > remaining) toast(`Kept first ${remaining} photo(s) (limit ${maxCount})`);
      onChange(node.id, { assets: next });
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className={s.section}>
        <div className={s.sectionLabel}>
          {roleLabel} photos ({assets.length}/{maxCount})
          {assets.length > 0 && (
            <button type="button" className={s.linkButton} onClick={() => onChange(node.id, { assets: [] })}>
              Clear all
            </button>
          )}
        </div>
        {assets.length ? (
          <div className={s.multiRefGrid}>
            {assets.map((aid, idx) => (
              <MultiRefThumb key={`${aid}-${idx}`} assetId={aid} onRemove={() => onChange(node.id, { assets: assets.filter((_, i) => i !== idx) })} />
            ))}
          </div>
        ) : (
          <p className={s.muted}>
            {node.type === "kol"
              ? "Optional. Upload 1–3 photos to lock face, hairstyle, skin tone, and identity across every output."
              : "Optional. Upload 1–5 product angles/labels to lock exact packaging, silhouette, and brand text."}
          </p>
        )}
        <div className={s.buttonRow}>
          <Button size="sm" icon={<ImagePlus size={15} />} loading={busy} disabled={assets.length >= maxCount} onClick={() => fileInput.current?.click()}>
            Add photos
          </Button>
        </div>
        <input
          ref={fileInput}
          type="file"
          accept="image/*"
          multiple
          hidden
          onChange={(e) => {
            if (e.target.files?.length) void addFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      <div className={s.section}>
        <div className={s.sectionLabel}>{node.type === "kol" ? "Identity notes" : "Product notes"}</div>
        <textarea
          className={textareaClass}
          rows={4}
          value={notes}
          onChange={(e) => onChange(node.id, { notes: e.target.value }, `notes:${node.id}`)}
          placeholder={
            node.type === "kol"
              ? "Optional details: e.g. keep beauty mark under right eye, calm editorial expression…"
              : "Optional details: e.g. frosted glass serum bottle with silver cap, keep front label crisp…"
          }
        />
      </div>
    </>
  );
}

// ---------- LLM Prompt ----------
function parsePlannedPrompts(raw: string | null | undefined): string[] {
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw) as { prompts?: unknown };
    return Array.isArray(parsed.prompts) ? parsed.prompts.map((item) => String(item)) : [];
  } catch {
    return [];
  }
}

function PromptPlanSettingsPanel({ node, nodes, states, onChange, onPromptPlanCountChange, onRun }: Props & { node: PromptPlanFlowNode }) {
  const data = node.data;
  const set = (patch: Record<string, unknown>, key?: string) => onChange(node.id, patch, key);
  const count = Math.max(1, Math.min(6, Number(data.count) || 5));
  const planned = parsePlannedPrompts(states?.[node.id]?.result);

  return (
    <>
      <div className={s.section}>
        <div className={s.sectionLabel}>
          Product / concept brief
          {data.prompt.trim() && (
            <button type="button" className={s.linkButton} onClick={() => set({ prompt: "" })}>
              Clear
            </button>
          )}
        </div>
        <div className={s.promptCard}>
          <PromptBox
            value={data.prompt}
            onChange={(prompt) => set({ prompt }, `prompt:${node.id}`)}
            placeholder="Describe the product, target mood, or campaign idea. Connect a KOL or product photo for visual context…"
            onSubmit={onRun}
            minHeight={100}
          />
        </div>
      </div>

      <div className={s.section}>
        <div className={s.sectionLabel}>
          Number of prompts
          <span className={s.sectionHint}>Outputs Prompt 1–{count}</span>
        </div>
        <Segmented
          label="Prompt count"
          value={String(count)}
          onChange={(v) => (onPromptPlanCountChange ? onPromptPlanCountChange(node.id, Number(v)) : set({ count: Number(v) }))}
          options={["1", "2", "3", "4", "5", "6"].map((n) => ({ value: n, label: n }))}
        />
      </div>

      <div className={s.section}>
        <div className={s.sectionLabel}>
          Style &amp; format instructions
          {data.styleFormat !== DEFAULT_PROMPT_FORMAT ? (
            <button type="button" className={s.linkButton} onClick={() => set({ styleFormat: DEFAULT_PROMPT_FORMAT })}>
              Reset default
            </button>
          ) : (
            <span className={s.sectionHint}>Customizable</span>
          )}
        </div>
        <textarea
          className={textareaClass}
          rows={7}
          value={data.styleFormat}
          onChange={(e) => set({ styleFormat: e.target.value }, `format:${node.id}`)}
          placeholder="Tell the LLM how to vary angles, lighting, and shot formats…"
        />
      </div>

      <div className={s.section}>
        <div className={s.sectionLabel}>
          Reference images
          <span className={s.sectionHint}>{data.inputs.length ? "Sent to LLM as context" : ""}</span>
        </div>
        {data.inputs.length ? (
          <div className={s.inputs}>
            {data.inputs.map((sourceId) => {
              const source = nodes.find((n) => n.id === sourceId);
              if (!source) return null;
              return (
                <div key={sourceId} className={s.inputRow}>
                  <InputThumb source={source} state={states?.[source.id]} />
                  <div className={s.inputText}>
                    <div className={s.inputName}>{nodeTitle(source, nodes)}</div>
                    <div className={s.inputSource}>
                      {(() => {
                        const c = sourceAssetCount(source);
                        return c === 0 ? "Empty (optional)" : c === 1 ? "1 photo" : `${c} photos`;
                      })()}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <p className={s.muted}>Connect a KOL or product photo into this node so the LLM can tailor prompts to it.</p>
        )}
      </div>

      {planned.length > 0 && (
        <div className={s.section}>
          <div className={s.sectionLabel}>Last generated prompts ({planned.length})</div>
          <div className={s.planResultList}>
            {planned.map((text, idx) => (
              <div key={idx} className={s.planResultItem}>
                <div className={s.planResultHead}>
                  <span>Prompt {idx + 1}</span>
                  <IconButton
                    label={`Copy Prompt ${idx + 1}`}
                    small
                    onClick={() => navigator.clipboard.writeText(text).then(() => toast(`Copied Prompt ${idx + 1}`))}
                  >
                    <Copy size={13} />
                  </IconButton>
                </div>
                <p className={s.planResultText}>{text}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  );
}

// ---------- Image ----------
function ImageSettingsPanel({ node, onChange, onMask }: Props & { node: ImageFlowNode }) {
  const asset = useAsset(node.data.asset);
  const fileInput = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [marking, setMarking] = useState(false);

  async function replace(files: FileList) {
    setBusy(true);
    try {
      const [first] = await uploadImages(files);
      if (!first) {
        toast("That file isn't an image", { tone: "error" });
        return;
      }
      rememberAsset(first);
      onChange(node.id, { asset: first.id });
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className={cx(s.bigImage, "checker")}>
        {asset ? <img src={asset.thumb} alt={asset.name} /> : <span className={s.muted}>No image yet</span>}
      </div>
      {asset && (
        <p className={s.muted}>
          {asset.name} · {asset.width}×{asset.height}
          {asset.hasAlpha ? " · transparent" : ""}
        </p>
      )}
      <div className={s.buttonRow}>
        <Button size="sm" icon={<ImagePlus size={15} />} loading={busy} onClick={() => fileInput.current?.click()}>
          {asset ? "Replace image" : "Choose image"}
        </Button>
        {asset && (
          <Button size="sm" icon={<Brush size={15} />} onClick={() => setMarking(true)}>
            Mark area
          </Button>
        )}
        {asset && (
          <Button size="sm" variant="ghost" icon={<X size={15} />} onClick={() => onChange(node.id, { asset: null })}>
            Clear
          </Button>
        )}
      </div>
      <p className={s.sectionHint}>Mark area circles or paints the part to change; the model reads the marks.</p>
      <input
        ref={fileInput}
        type="file"
        accept="image/*"
        hidden
        onChange={(e) => {
          if (e.target.files?.length) void replace(e.target.files);
          e.target.value = "";
        }}
      />
      <MarkArea
        asset={marking ? asset : null}
        onClose={() => setMarking(false)}
        onDone={(result, asMask) => {
          setMarking(false);
          rememberAsset(result);
          if (asMask) onMask(node.id, result);
          else {
            onChange(node.id, { asset: result.id });
            toast("Marks added — describe the change for the marked area in the Generate prompt");
          }
        }}
      />
    </>
  );
}

// ---------- Save folder ----------
function FolderSection({ node, workflowFolder, onChange }: Props) {
  if (node.type === "image" || node.type === "kol" || node.type === "product" || node.type === "note" || node.type === "promptPlan" || node.type === "socialCopy") return null;
  const own = node.data.folder;
  return (
    <div className={s.section}>
      <div className={s.sectionLabel}>
        Lưu vào
        <span className={s.sectionHint}>{own ? "Chỉ bước này" : "Theo quy trình"}</span>
      </div>
      <div className={s.folderRow}>
        <FolderPicker value={own ?? workflowFolder} onChange={(path) => onChange(node.id, { folder: path === workflowFolder ? null : path })} />
        {own && (
          <button type="button" className={s.linkButton} onClick={() => onChange(node.id, { folder: null })}>
            Dùng thư mục chung
          </button>
        )}
      </div>
    </div>
  );
}
