// Commercial Form Mode ("Chạy nhanh") for any saved workflow graph: clean 2-column inputs + campaign outputs.
import { useRef, useState } from "react";
import {
  Camera,
  Clapperboard,
  Copy,
  Crop,
  Download,
  FileText,
  Film,
  ImagePlus,
  MessageSquareText,
  Package,
  Play,
  RotateCw,
  Sparkles,
  Type,
  Upload,
  UserRound,
  X,
} from "lucide-react";
import type {
  BannerPosition,
  BannerTheme,
  NodeState,
  OutputImage,
  SocialCopyPlatform,
  SocialCopyResult,
  SocialCopyTone,
  VideoAspect,
} from "../lib/api";
import { uploadImages } from "../components/composer/ImageStrip";
import { FolderPicker } from "../components/folders/FolderPicker";
import { Button, ProgressRing, Segmented, cx, inputClass, textareaClass, toast } from "../components/ui";
import { rememberAsset, useAsset } from "./assets";
import { MAX_KOL_ASSETS, MAX_PRODUCT_ASSETS, nodeTitle, topoOrder, type FlowNode } from "./graph";
import s from "./flow.module.css";

interface FormViewProps {
  nodes: FlowNode[];
  edges: { id: string; source: string; target: string; sourceHandle?: string | null; targetHandle?: string | null }[];
  states: Record<string, NodeState> | null;
  folder: string | null;
  onFolderChange: (folder: string | null) => void;
  onUpdateNode: (id: string, patch: Record<string, unknown>, key?: string) => void;
  onRun: () => void;
  onRerunFromNode: (nodeId: string) => void;
  onOpenLightbox: (items: OutputImage[], index: number) => void;
  active: boolean;
  starting: boolean;
  hasPreviousRun: boolean;
  progress: number;
  progressText: string;
}

const ALL_RATIOS: VideoAspect[] = ["9:16", "3:4", "4:5", "1:1", "4:3", "16:9"];

function SingleAssetPicker({ assetId, onPick, onClear }: { assetId: string | null; onPick: (id: string) => void; onClear: () => void }) {
  const asset = useAsset(assetId);
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);

  async function handleFiles(files: FileList | null) {
    if (!files?.length) return;
    setBusy(true);
    try {
      const [first] = await uploadImages(files);
      if (first) {
        rememberAsset(first);
        onPick(first.id);
      } else {
        toast("Chỉ hỗ trợ tệp hình ảnh", { tone: "error" });
      }
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={s.formThumbGrid}>
      {asset && (
        <div className={s.formThumbItem}>
          <img src={asset.thumb} alt={asset.name} />
          <button type="button" className={s.formThumbRemove} aria-label="Xóa ảnh" onClick={onClear}>
            <X size={11} />
          </button>
        </div>
      )}
      <Button size="sm" icon={<Upload size={14} />} loading={busy} onClick={() => inputRef.current?.click()}>
        {asset ? "Đổi ảnh" : "Chọn ảnh"}
      </Button>
      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        hidden
        onChange={(e) => {
          void handleFiles(e.target.files);
          e.target.value = "";
        }}
      />
    </div>
  );
}

function MultiAssetThumb({ assetId, onRemove }: { assetId: string; onRemove: () => void }) {
  const asset = useAsset(assetId);
  return (
    <div className={s.formThumbItem}>
      {asset && <img src={asset.thumb} alt={asset.name} />}
      <button type="button" className={s.formThumbRemove} aria-label="Xóa ảnh" onClick={onRemove}>
        <X size={11} />
      </button>
    </div>
  );
}

function MultiAssetPicker({
  assetIds,
  maxCount,
  onChange,
}: {
  assetIds: string[];
  maxCount: number;
  onChange: (ids: string[]) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);

  async function handleFiles(files: FileList | null) {
    if (!files?.length) return;
    setBusy(true);
    try {
      const uploaded = await uploadImages(files);
      if (!uploaded.length) {
        toast("Chỉ hỗ trợ tệp hình ảnh", { tone: "error" });
        return;
      }
      for (const a of uploaded) rememberAsset(a);
      const next = [...assetIds, ...uploaded.map((a) => a.id)].slice(0, maxCount);
      onChange(next);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={s.formThumbGrid}>
      {assetIds.map((aid) => (
        <MultiAssetThumb key={aid} assetId={aid} onRemove={() => onChange(assetIds.filter((id) => id !== aid))} />
      ))}
      {assetIds.length < maxCount && (
        <Button size="sm" icon={<Upload size={14} />} loading={busy} onClick={() => inputRef.current?.click()}>
          Tải ảnh ({assetIds.length}/{maxCount})
        </Button>
      )}
      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        multiple
        hidden
        onChange={(e) => {
          void handleFiles(e.target.files);
          e.target.value = "";
        }}
      />
    </div>
  );
}

function nodeIcon(type: FlowNode["type"]) {
  switch (type) {
    case "kol":
      return <UserRound size={15} />;
    case "product":
      return <Package size={15} />;
    case "image":
      return <ImagePlus size={15} />;
    case "promptPlan":
      return <MessageSquareText size={15} />;
    case "generate":
      return <Sparkles size={15} />;
    case "video":
      return <Clapperboard size={15} />;
    case "extractFrame":
      return <Camera size={15} />;
    case "stitchVideo":
      return <Film size={15} />;
    case "bannerOverlay":
      return <Type size={15} />;
    case "resizeCrop":
      return <Crop size={15} />;
    case "socialCopy":
      return <FileText size={15} />;
    default:
      return <Sparkles size={15} />;
  }
}

export function WorkflowFormView({
  nodes,
  edges,
  states,
  folder,
  onFolderChange,
  onUpdateNode,
  onRun,
  onRerunFromNode,
  onOpenLightbox,
  active,
  starting,
  hasPreviousRun,
  progress,
  progressText,
}: FormViewProps) {
  const orderedIds = topoOrder({
    nodes: nodes.map((n) => ({ id: n.id, type: n.type, position: n.position, data: n.data })),
    edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target })),
  });
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const orderedNodes = orderedIds.map((id) => byId.get(id)).filter((n): n is FlowNode => Boolean(n && n.type !== "note"));

  const editableNodes = orderedNodes.filter((n) => {
    if (n.type === "kol" || n.type === "product" || n.type === "image") return true;
    if (n.type === "promptPlan" || n.type === "bannerOverlay" || n.type === "resizeCrop" || n.type === "socialCopy") return true;
    if (n.type === "video") return true;
    if (n.type === "generate") {
      const hasPlanEdge = edges.some((e) => e.target === n.id && byId.get(e.source)?.type === "promptPlan");
      return !hasPlanEdge;
    }
    return false;
  });

  const mediaOutputs: { node: FlowNode; output: OutputImage }[] = [];
  const copyOutputs: { node: FlowNode; data: SocialCopyResult }[] = [];
  for (const n of orderedNodes) {
    const st = states?.[n.id];
    if (!st) continue;
    if (n.type === "socialCopy" && st.result) {
      try {
        copyOutputs.push({ node: n, data: JSON.parse(st.result) as SocialCopyResult });
      } catch {
        /* ignore malformed copy */
      }
      continue;
    }
    if (n.type === "kol" || n.type === "product" || n.type === "image" || n.type === "promptPlan") continue;
    for (const out of st.outputs ?? []) {
      mediaOutputs.push({ node: n, output: out });
    }
  }
  const allOutputItems = mediaOutputs.map((m) => m.output);

  return (
    <div className={s.formLayout}>
      {/* Left: Simple input form */}
      <section className={s.formInputsCol} aria-label="Thông tin đầu vào">
        <div className={s.formInputsScroll}>
          {editableNodes.length === 0 ? (
            <p className={s.muted}>Quy trình này chưa có bước nhập liệu nào. Hãy chuyển sang tab Sơ đồ để thêm bước.</p>
          ) : (
            editableNodes.map((n) => (
              <div key={n.id} className={s.formCard}>
                <div className={s.formCardHead}>
                  <span className={s.formCardTitle}>
                    <span className={cx(s.nodeIcon, s[`icon_${n.type}`])}>{nodeIcon(n.type)}</span>
                    {nodeTitle(n, nodes)}
                  </span>
                  {hasPreviousRun && !active && n.type !== "kol" && n.type !== "product" && n.type !== "image" && (
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={<RotateCw size={13} />}
                      onClick={() => onRerunFromNode(n.id)}
                      title="Chạy lại từ bước này trở đi"
                    >
                      Chạy lại
                    </Button>
                  )}
                </div>

                {n.type === "kol" && (
                  <>
                    <MultiAssetPicker
                      assetIds={n.data.assets ?? []}
                      maxCount={MAX_KOL_ASSETS}
                      onChange={(assets) => onUpdateNode(n.id, { assets })}
                    />
                    <input
                      className={inputClass}
                      type="text"
                      placeholder="Ghi chú đặc điểm KOL (tùy chọn)…"
                      value={n.data.notes ?? ""}
                      onChange={(e) => onUpdateNode(n.id, { notes: e.target.value }, `notes:${n.id}`)}
                    />
                  </>
                )}

                {n.type === "product" && (
                  <>
                    <MultiAssetPicker
                      assetIds={n.data.assets ?? []}
                      maxCount={MAX_PRODUCT_ASSETS}
                      onChange={(assets) => onUpdateNode(n.id, { assets })}
                    />
                    <input
                      className={inputClass}
                      type="text"
                      placeholder="Tên sản phẩm / chi tiết cần giữ nguyên (tùy chọn)…"
                      value={n.data.notes ?? ""}
                      onChange={(e) => onUpdateNode(n.id, { notes: e.target.value }, `notes:${n.id}`)}
                    />
                  </>
                )}

                {n.type === "image" && (
                  <SingleAssetPicker
                    assetId={n.data.asset ?? null}
                    onPick={(asset) => onUpdateNode(n.id, { asset })}
                    onClear={() => onUpdateNode(n.id, { asset: null })}
                  />
                )}

                {n.type === "promptPlan" && (
                  <textarea
                    className={textareaClass}
                    rows={4}
                    placeholder="Nhập mô tả chính cho cả bộ ảnh / video…"
                    value={n.data.prompt ?? ""}
                    onChange={(e) => onUpdateNode(n.id, { prompt: e.target.value }, `prompt:${n.id}`)}
                  />
                )}

                {n.type === "generate" && (
                  <textarea
                    className={textareaClass}
                    rows={3}
                    placeholder="Mô tả ảnh cần tạo…"
                    value={n.data.prompt ?? ""}
                    onChange={(e) => onUpdateNode(n.id, { prompt: e.target.value }, `prompt:${n.id}`)}
                  />
                )}

                {n.type === "video" && (
                  <textarea
                    className={textareaClass}
                    rows={3}
                    placeholder="Mô tả chuyển động cho cảnh video…"
                    value={n.data.prompt ?? ""}
                    onChange={(e) => onUpdateNode(n.id, { prompt: e.target.value }, `prompt:${n.id}`)}
                  />
                )}

                {n.type === "bannerOverlay" && (
                  <>
                    <input
                      className={inputClass}
                      type="text"
                      placeholder="Tiêu đề chính"
                      value={n.data.headline ?? ""}
                      onChange={(e) => onUpdateNode(n.id, { headline: e.target.value }, `hl:${n.id}`)}
                    />
                    <input
                      className={inputClass}
                      type="text"
                      placeholder="Mô tả phụ"
                      value={n.data.subtext ?? ""}
                      onChange={(e) => onUpdateNode(n.id, { subtext: e.target.value }, `sub:${n.id}`)}
                    />
                    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                      <input
                        className={inputClass}
                        type="text"
                        placeholder="Nhãn nổi bật (VD: -30%)"
                        value={n.data.badge ?? ""}
                        onChange={(e) => onUpdateNode(n.id, { badge: e.target.value }, `badge:${n.id}`)}
                      />
                      <input
                        className={inputClass}
                        type="text"
                        placeholder="CTA (VD: MUA NGAY)"
                        value={n.data.cta ?? ""}
                        onChange={(e) => onUpdateNode(n.id, { cta: e.target.value }, `cta:${n.id}`)}
                      />
                    </div>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      <Segmented<BannerPosition>
                        label="Vị trí chữ"
                        value={n.data.position ?? "bottom"}
                        onChange={(position) => onUpdateNode(n.id, { position })}
                        options={[
                          { value: "bottom", label: "Dưới" },
                          { value: "center", label: "Giữa" },
                          { value: "top", label: "Trên" },
                        ]}
                      />
                      <Segmented<BannerTheme>
                        label="Phong cách"
                        value={n.data.theme ?? "dark"}
                        onChange={(theme) => onUpdateNode(n.id, { theme })}
                        options={[
                          { value: "dark", label: "Tối" },
                          { value: "light", label: "Sáng" },
                          { value: "promo", label: "Sale" },
                          { value: "luxury", label: "Sang" },
                        ]}
                      />
                    </div>
                  </>
                )}

                {n.type === "resizeCrop" && (
                  <div className={s.ratioChipGrid}>
                    {ALL_RATIOS.map((r) => {
                      const ratios = n.data.ratios ?? ["1:1"];
                      const on = ratios.includes(r);
                      return (
                        <button
                          key={r}
                          type="button"
                          className={cx(s.ratioToggleBtn, on && s.ratioToggleBtnOn)}
                          onClick={() => {
                            if (on && ratios.length === 1) return;
                            const next = on ? ratios.filter((x) => x !== r) : [...ratios, r].slice(0, 6);
                            onUpdateNode(n.id, { ratios: next });
                          }}
                        >
                          {r}
                        </button>
                      );
                    })}
                  </div>
                )}

                {n.type === "socialCopy" && (
                  <>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      <Segmented<SocialCopyPlatform>
                        label="Nền tảng"
                        value={n.data.platform ?? "tiktok"}
                        onChange={(platform) => onUpdateNode(n.id, { platform })}
                        options={[
                          { value: "tiktok", label: "TikTok" },
                          { value: "facebook", label: "FB" },
                          { value: "instagram", label: "IG" },
                          { value: "shopee", label: "Shopee" },
                        ]}
                      />
                      <Segmented<SocialCopyTone>
                        label="Giọng văn"
                        value={n.data.tone ?? "sales"}
                        onChange={(tone) => onUpdateNode(n.id, { tone })}
                        options={[
                          { value: "sales", label: "Bán hàng" },
                          { value: "luxury", label: "Sang" },
                          { value: "story", label: "Kể chuyện" },
                        ]}
                      />
                    </div>
                    <textarea
                      className={textareaClass}
                      rows={2}
                      placeholder="Ưu đãi hoặc điểm nhấn muốn đưa vào bài đăng…"
                      value={n.data.brief ?? ""}
                      onChange={(e) => onUpdateNode(n.id, { brief: e.target.value }, `brief:${n.id}`)}
                    />
                  </>
                )}
              </div>
            ))
          )}
        </div>

        <div className={s.formFooter}>
          <FolderPicker prefix="Lưu vào" value={folder} onChange={onFolderChange} />
          <Button variant="primary" icon={<Play size={15} fill="currentColor" />} loading={starting || active} onClick={onRun}>
            Chạy quy trình
          </Button>
        </div>
      </section>

      {/* Right: Campaign Outputs */}
      <section className={s.formOutputsCol} aria-label="Kết quả chiến dịch">
        {active && (
          <div className={s.formCard} style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
            <ProgressRing size={22} stroke={2.5} value={progress || undefined} />
            <span style={{ fontSize: 13.5, fontWeight: 560 }}>{progressText || "Đang xử lý chiến dịch…"}</span>
          </div>
        )}

        {mediaOutputs.length === 0 && copyOutputs.length === 0 ? (
          <div className={s.formCard} style={{ alignItems: "center", textAlign: "center", padding: "40px 24px" }}>
            <Sparkles size={22} aria-hidden="true" />
            <strong style={{ fontSize: 15 }}>Sẵn sàng chạy chiến dịch</strong>
            <span className={s.muted} style={{ maxWidth: 380 }}>
              Điền ảnh và mô tả ở cột bên trái rồi bấm <strong>Chạy quy trình</strong>. Toàn bộ ảnh, banner, video ghép và caption sẽ hiện ngay tại đây.
            </span>
          </div>
        ) : (
          <>
            {mediaOutputs.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                <div className={s.sectionLabel}>Ảnh & Video đầu ra ({mediaOutputs.length})</div>
                <div className={s.formOutputGrid}>
                  {mediaOutputs.map(({ node, output }, idx) => (
                    <article key={`${node.id}-${output.id}`} className={s.formOutputCard}>
                      <button
                        type="button"
                        className={s.formOutputMediaBtn}
                        onClick={() => onOpenLightbox(allOutputItems, idx)}
                        aria-label={`Xem ${output.name}`}
                      >
                        {output.kind === "video" ? (
                          <video src={output.url} muted playsInline preload="metadata" className={s.formOutputMedia} />
                        ) : (
                          <img src={output.thumb} alt={output.name} className={s.formOutputMedia} />
                        )}
                      </button>
                      <div className={s.formOutputMeta}>
                        <span style={{ fontSize: 12.5, fontWeight: 560, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          {nodeTitle(node, nodes)}
                        </span>
                        <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
                          {!active && (
                            <Button
                              size="sm"
                              variant="ghost"
                              icon={<RotateCw size={13} />}
                              title="Chạy lại từ bước này"
                              onClick={() => onRerunFromNode(node.id)}
                            />
                          )}
                          <a href={output.url} download={output.name} title="Tải về" style={{ color: "var(--text-2)", display: "grid", placeItems: "center", width: 28, height: 28 }}>
                            <Download size={14} />
                          </a>
                        </div>
                      </div>
                    </article>
                  ))}
                </div>
              </div>
            )}

            {copyOutputs.map(({ node, data }) => {
              const full = [
                data.hooks?.length ? `Hook:\n${data.hooks.map((h, i) => `${i + 1}. ${h}`).join("\n")}` : "",
                data.caption,
                data.cta,
                (data.hashtags ?? []).join(" "),
              ]
                .filter(Boolean)
                .join("\n\n");
              return (
                <div key={node.id} className={s.formCopyCard}>
                  <div className={s.formCardHead}>
                    <span className={s.formCardTitle}>
                      <span className={cx(s.nodeIcon, s.icon_socialCopy)}>
                        <FileText size={15} />
                      </span>
                      {nodeTitle(node, nodes)} · {String(data.platform || "").toUpperCase()}
                    </span>
                    <Button
                      size="sm"
                      icon={<Copy size={13} />}
                      onClick={() => navigator.clipboard?.writeText(full).then(() => toast("Đã sao chép caption"))}
                    >
                      Sao chép
                    </Button>
                  </div>
                  {data.hooks?.length > 0 && (
                    <div className={s.copyHooks}>
                      {data.hooks.map((h, i) => (
                        <div key={i} className={s.copyHookLine}>
                          <strong>Hook {i + 1}:</strong> {h}
                        </div>
                      ))}
                    </div>
                  )}
                  <p className={s.planResultText}>{data.caption}</p>
                  {data.cta && (
                    <p className={s.planResultText}>
                      <strong>CTA:</strong> {data.cta}
                    </p>
                  )}
                  {data.hashtags?.length > 0 && <p className={s.muted}>{data.hashtags.join(" ")}</p>}
                </div>
              );
            })}
          </>
        )}
      </section>
    </div>
  );
}
