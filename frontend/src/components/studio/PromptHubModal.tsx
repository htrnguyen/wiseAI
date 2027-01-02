import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  BadgePercent,
  BookmarkPlus,
  CalendarClock,
  Camera,
  Check,
  Clapperboard,
  Clock,
  Coffee,
  Copy,
  Database,
  Droplets,
  ExternalLink,
  Film,
  Flame,
  Heart,
  Image as ImageIcon,
  Layers,
  LayoutGrid,
  Megaphone,
  Mountain,
  Music2,
  Newspaper,
  Package,
  PackageOpen,
  Play,
  Plug,
  Plus,
  RefreshCw,
  ScrollText,
  Search,
  Share2,
  Shirt,
  ShoppingBag,
  Sparkles,
  Star,
  Trash2,
  Type,
  User,
  Video,
  Wand2,
  Wrench,
  X,
  Box,
} from "lucide-react";
import {
  api,
  type Aspect,
  type Asset,
  type McpToolInfo,
  type PromptCollectionCount,
  type PromptSource,
  type PromptSourceKind,
  type PromptSyncSettings,
  type PromptTemplate,
  type PromptTopicCount,
} from "../../lib/api";
import { usePromptsVersion } from "../../lib/events";
import { Button, Field, IconButton, Modal, Segmented, Spinner, Switch, cx, inputClass, textareaClass, toast } from "../ui";
import s from "./PromptHubModal.module.css";

type HubTab = "templates" | "sources";
type MediaFilter = "all" | "image" | "video";

const TOPIC_LABELS: Record<string, string> = {
  "selfie-vlog-video": "Selfie Vlog",
  "fashion-closeup-video": "Thời trang",
  "boyfriend-pov-video": "POV",
  "80s-90s-retro-video": "Retro",
  "transitions-outfit-change": "Biến hình",
  "cinematic-story-drama": "Điện ảnh",
  "dance-choreography": "Vũ đạo",
  "ancient-chinese-aesthetics": "Cổ trang",
  "documentary-landscapes": "Cảnh quan",
};

const TOPIC_ICONS: Record<string, typeof Video> = {
  "selfie-vlog-video": Video,
  "fashion-closeup-video": Shirt,
  "boyfriend-pov-video": Heart,
  "80s-90s-retro-video": Camera,
  "transitions-outfit-change": Sparkles,
  "cinematic-story-drama": Film,
  "dance-choreography": Music2,
  "ancient-chinese-aesthetics": ScrollText,
  "documentary-landscapes": Mountain,
};

const TOPIC_ORDER = [
  "selfie-vlog-video",
  "fashion-closeup-video",
  "boyfriend-pov-video",
  "transitions-outfit-change",
  "80s-90s-retro-video",
  "cinematic-story-drama",
  "dance-choreography",
  "ancient-chinese-aesthetics",
  "documentary-landscapes",
];

const COLLECTION_ICONS: Record<string, typeof ShoppingBag> = {
  affiliate: ShoppingBag,
  sales: BadgePercent,
  content: Flame,
  review: PackageOpen,
  beauty: Droplets,
  fashion: Shirt,
  lifestyle: Coffee,
};

const COLLECTION_SHORT_LABELS: Record<string, string> = {
  affiliate: "Affiliate & KOC",
  sales: "Bán hàng & Ads",
  content: "Làm Content",
  review: "Review & Unboxing",
  beauty: "Mỹ phẩm",
  fashion: "Thời trang",
  lifestyle: "Gia dụng & F&B",
};

const CATEGORY_LABELS: Record<string, string> = {
  affiliate: "Affiliate & KOC",
  sales: "Bán hàng & Ads",
  content: "Làm Content",
  review: "Review & Unboxing",
  product: "Sản phẩm",
  poster: "Poster",
  editorial: "Editorial",
  vlog: "Selfie / Vlog",
  social: "Social",
  typography: "Chữ",
  "3d": "3D",
  custom: "Của tôi",
  general: "Chung",
};

const CATEGORY_PILLS: { value: string; label: string; icon: typeof Package }[] = [
  { value: "product", label: "Sản phẩm", icon: Package },
  { value: "poster", label: "Poster", icon: Megaphone },
  { value: "editorial", label: "Editorial", icon: Newspaper },
  { value: "social", label: "Social", icon: Share2 },
  { value: "typography", label: "Chữ", icon: Type },
  { value: "3d", label: "3D", icon: Box },
];

const SAVE_CATEGORY_OPTIONS: { value: string; label: string }[] = [
  { value: "affiliate", label: "Affiliate & KOC" },
  { value: "sales", label: "Bán hàng & Ads" },
  { value: "content", label: "Làm Content" },
  { value: "review", label: "Review & Unboxing" },
  { value: "custom", label: "Của tôi" },
  { value: "product", label: "Sản phẩm" },
  { value: "poster", label: "Poster" },
  { value: "editorial", label: "Editorial" },
  { value: "social", label: "Social" },
  { value: "vlog", label: "Selfie / Vlog" },
  { value: "typography", label: "Chữ" },
  { value: "3d", label: "3D" },
];

const SOURCE_KIND_LABELS: Record<PromptSourceKind, string> = {
  builtin: "Sẵn có",
  github_json: "GitHub JSON/JSONL",
  huggingface: "Hugging Face Dataset",
  custom_json: "Raw JSON URL",
  civitai: "Civitai API",
  prompthub_public: "PromptHub.xin Public Gallery API",
  mcp: "MCP Server HTTP",
};

const ASPECT_CSS: Record<string, string> = {
  "9:16": "9 / 16",
  "4:5": "4 / 5",
  "3:4": "3 / 4",
  "2:3": "2 / 3",
  "1:1": "1 / 1",
  "4:3": "4 / 3",
  "3:2": "3 / 2",
  "16:9": "16 / 9",
};

interface Props {
  open: boolean;
  onClose: () => void;
  attachedImages: Asset[];
  defaultMediaType?: MediaFilter;
  onApplyPrompt: (prompt: string, aspect?: Aspect) => void;
  onSendToVideo?: (prompt: string, aspect?: Aspect) => void;
}

function viTimeAgo(ts: number): string {
  const diff = Math.max(0, Math.floor(Date.now() / 1000 - ts));
  if (diff < 45) return "vừa xong";
  if (diff < 3600) return `${Math.floor(diff / 60)} phút trước`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} giờ trước`;
  return `${Math.floor(diff / 86400)} ngày trước`;
}

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function supportsHoverPreview(): boolean {
  return (
    typeof window !== "undefined" &&
    window.matchMedia("(hover: hover) and (pointer: fine)").matches &&
    !prefersReducedMotion()
  );
}

export function PromptHubModal({
  open,
  onClose,
  attachedImages,
  defaultMediaType = "all",
  onApplyPrompt,
  onSendToVideo,
}: Props) {
  const promptsVersion = usePromptsVersion();
  const [tab, setTab] = useState<HubTab>("templates");
  const [items, setItems] = useState<PromptTemplate[]>([]);
  const [sources, setSources] = useState<PromptSource[]>([]);
  const [topics, setTopics] = useState<PromptTopicCount[]>([]);
  const [collections, setCollections] = useState<PromptCollectionCount[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [visualTotal, setVisualTotal] = useState(0);
  const [syncSettings, setSyncSettings] = useState<PromptSyncSettings>({
    autoSync: true,
    intervalHours: 24,
    lastAutoSyncAt: null,
    lastSummary: null,
  });
  const [loading, setLoading] = useState(false);

  const [query, setQuery] = useState("");
  const [mediaFilter, setMediaFilter] = useState<MediaFilter>(defaultMediaType);
  const [activePill, setActivePill] = useState<string>("all"); // "all" | "fav" | "col:<key>" | "topic:<slug>" | "cat:<cat>"
  const [sourceFilter, setSourceFilter] = useState("");
  const [onlyWithImage, setOnlyWithImage] = useState(false);

  const [brokenImages, setBrokenImages] = useState<Record<string, true>>({});
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [selected, setSelected] = useState<PromptTemplate | null>(null);

  // Detail inline remix
  const [detailRemixNote, setDetailRemixNote] = useState("");
  const [remixing, setRemixing] = useState(false);
  const [copiedPromptId, setCopiedPromptId] = useState<string | null>(null);

  // Quick save new template form
  const [newOpen, setNewOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newPrompt, setNewPrompt] = useState("");
  const [newCategory, setNewCategory] = useState("affiliate");
  const [newMediaType, setNewMediaType] = useState<"image" | "video">(defaultMediaType === "video" ? "video" : "image");
  const [newAspect, setNewAspect] = useState<Aspect>("auto");
  const [newPreviewUrl, setNewPreviewUrl] = useState("");
  const [savingNew, setSavingNew] = useState(false);

  // Sync / Source management
  const [syncingAll, setSyncingAll] = useState(false);
  const [savingSettings, setSavingSettings] = useState(false);
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [syncQueryById, setSyncQueryById] = useState<Record<string, string>>({});
  const [addSrcOpen, setAddSrcOpen] = useState(false);
  const [srcName, setSrcName] = useState("");
  const [srcKind, setSrcKind] = useState<Exclude<PromptSourceKind, "builtin">>("github_json");
  const [srcUrl, setSrcUrl] = useState("");
  const [srcToken, setSrcToken] = useState("");
  const [srcTool, setSrcTool] = useState("");
  const [probingTools, setProbingTools] = useState(false);
  const [probedTools, setProbedTools] = useState<McpToolInfo[]>([]);
  const [addingSrc, setAddingSrc] = useState(false);
  const [copiedMcp, setCopiedMcp] = useState(false);

  const localMcpUrl = useMemo(() => `${window.location.origin}/mcp`, []);
  const canHoverVideo = useMemo(() => (open ? supportsHoverPreview() : false), [open]);

  useEffect(() => {
    if (!open) return;
    setMediaFilter(defaultMediaType);
    setNewMediaType(defaultMediaType === "video" ? "video" : "image");
    setSelected(null);
  }, [open, defaultMediaType]);

  const orderedTopics = useMemo(() => {
    const bySlug = new Map(topics.map((t) => [t.slug, t]));
    const out: PromptTopicCount[] = [];
    for (const slug of TOPIC_ORDER) {
      const hit = bySlug.get(slug);
      if (hit) {
        out.push(hit);
        bySlug.delete(slug);
      }
    }
    for (const rest of bySlug.values()) out.push(rest);
    return out;
  }, [topics]);

  const loadSources = useCallback(async () => {
    try {
      const list = await api.prompts.sources();
      setSources(list);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }, []);

  const loadTemplates = useCallback(async () => {
    setLoading(true);
    try {
      const collection = activePill.startsWith("col:") ? activePill.slice(4) : undefined;
      const topic = activePill.startsWith("topic:") ? activePill.slice(6) : undefined;
      const category = activePill.startsWith("cat:") ? activePill.slice(4) : undefined;
      const res = await api.prompts.list({
        q: query.trim() || undefined,
        category,
        topic,
        collection,
        mediaType: mediaFilter === "all" ? undefined : mediaFilter,
        sourceId: sourceFilter || undefined,
        favorite: activePill === "fav",
        hasImage: onlyWithImage,
        limit: 240,
      });
      setItems(res.items);
      setTopics(res.topics);
      setCollections(res.collections ?? []);
      setTotalCount(res.total);
      setVisualTotal(res.visualTotal);
      if (res.sync) setSyncSettings(res.sync);
      setSelected((cur) => (cur ? res.items.find((x) => x.id === cur.id) ?? cur : null));
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setLoading(false);
    }
  }, [query, activePill, mediaFilter, sourceFilter, onlyWithImage]);

  useEffect(() => {
    if (!open) return;
    void loadSources();
  }, [open, loadSources, promptsVersion]);

  useEffect(() => {
    if (!open) return;
    const t = window.setTimeout(() => void loadTemplates(), 120);
    return () => window.clearTimeout(t);
  }, [open, loadTemplates, promptsVersion]);

  const visualItems = useMemo(
    () => items.filter((tpl) => Boolean(tpl.previewUrl) && !brokenImages[tpl.id]),
    [items, brokenImages],
  );
  const textItems = useMemo(
    () => items.filter((tpl) => !tpl.previewUrl || Boolean(brokenImages[tpl.id])),
    [items, brokenImages],
  );

  async function toggleFavorite(tpl: PromptTemplate) {
    try {
      const updated = await api.prompts.update(tpl.id, { favorite: !tpl.favorite });
      setItems((prev) => prev.map((x) => (x.id === tpl.id ? updated : x)));
      setSelected((cur) => (cur?.id === tpl.id ? updated : cur));
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function deleteTemplate(tpl: PromptTemplate) {
    try {
      await api.prompts.remove(tpl.id);
      setItems((prev) => prev.filter((x) => x.id !== tpl.id));
      if (selected?.id === tpl.id) setSelected(null);
      toast("Đã xóa mẫu prompt");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function copyPrompt(tpl: PromptTemplate) {
    try {
      await navigator.clipboard.writeText(tpl.prompt);
      setCopiedPromptId(tpl.id);
      toast("Đã sao chép raw prompt");
      window.setTimeout(() => setCopiedPromptId((cur) => (cur === tpl.id ? null : cur)), 1500);
    } catch {
      toast("Không thể sao chép", { tone: "error" });
    }
  }

  async function handleSaveNew() {
    if (!newTitle.trim() || !newPrompt.trim()) {
      toast("Nhập đủ tiêu đề và nội dung prompt", { tone: "error" });
      return;
    }
    setSavingNew(true);
    try {
      const created = await api.prompts.create({
        title: newTitle.trim(),
        prompt: newPrompt.trim(),
        category: newCategory,
        mediaType: newMediaType,
        aspect: newAspect,
        previewUrl: newPreviewUrl.trim(),
        favorite: true,
      });
      setItems((prev) => [created, ...prev]);
      setNewTitle("");
      setNewPrompt("");
      setNewPreviewUrl("");
      setNewOpen(false);
      toast("Đã lưu vào thư viện mẫu");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setSavingNew(false);
    }
  }

  async function handleRemix(tpl: PromptTemplate) {
    setRemixing(true);
    try {
      const res = await api.prompts.remix({
        templatePrompt: tpl.prompt,
        instruction: detailRemixNote.trim() || "Giữ bố cục mẫu, tối ưu cho ảnh sản phẩm sắc nét",
        aspect: tpl.aspect,
        images: attachedImages.map((img) => img.id),
      });
      onApplyPrompt(res.prompt, tpl.aspect !== "auto" ? tpl.aspect : undefined);
      setDetailRemixNote("");
      setSelected(null);
      onClose();
      toast("Đã remix prompt theo ảnh của bạn");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setRemixing(false);
    }
  }

  async function handleSyncAll() {
    if (syncingAll) return;
    setSyncingAll(true);
    try {
      const res = await api.prompts.syncAll();
      setSources(res.sources);
      setBrokenImages({});
      await loadTemplates();
      if (res.errors.length > 0 && res.synced === 0) {
        toast(`Không thể cập nhật: ${res.errors[0].error}`, { tone: "error" });
      } else if (res.errors.length > 0) {
        toast(`Đã cập nhật ${res.imported} mẫu (${res.visualTotal} mẫu có ảnh · ${res.errors.length} nguồn lỗi)`);
      } else {
        toast(`Đã cập nhật ${res.imported} mẫu mới (${res.visualTotal} mẫu có ảnh)`);
      }
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setSyncingAll(false);
    }
  }

  async function handleUpdateSettings(patch: { autoSync?: boolean; intervalHours?: number }) {
    setSavingSettings(true);
    try {
      const updated = await api.prompts.updateSettings(patch);
      setSyncSettings(updated);
      toast(
        patch.autoSync !== undefined
          ? updated.autoSync
            ? `Đã bật tự cập nhật mỗi ${updated.intervalHours} giờ`
            : "Đã tắt tự động cập nhật"
          : `Đã đặt lịch cập nhật mỗi ${updated.intervalHours} giờ`,
      );
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setSavingSettings(false);
    }
  }

  async function handleSyncSource(src: PromptSource) {
    setSyncingId(src.id);
    try {
      const qVal = (syncQueryById[src.id] ?? src.defaultQuery ?? "").trim();
      const res = await api.prompts.syncSource(src.id, { query: qVal || undefined });
      await loadSources();
      setBrokenImages({});
      await loadTemplates();
      toast(`Đã đồng bộ ${res.imported} mẫu từ ${src.name}`);
    } catch (e) {
      await loadSources();
      toast((e as Error).message, { tone: "error" });
    } finally {
      setSyncingId(null);
    }
  }

  async function handleProbeMcpTools() {
    if (!srcUrl.trim()) {
      toast("Nhập URL MCP Server trước", { tone: "error" });
      return;
    }
    setProbingTools(true);
    try {
      const res = await api.prompts.mcpTools({ url: srcUrl.trim(), token: srcToken.trim() || undefined });
      setProbedTools(res.tools);
      if (res.tools.length && !srcTool) setSrcTool(res.tools[0].name);
      toast(`Tìm thấy ${res.tools.length} tool trên MCP Server`);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setProbingTools(false);
    }
  }

  async function handleAddSource() {
    if (!srcName.trim() || !srcUrl.trim()) {
      toast("Nhập tên nguồn và URL", { tone: "error" });
      return;
    }
    setAddingSrc(true);
    try {
      await api.prompts.addSource({
        name: srcName.trim(),
        kind: srcKind,
        url: srcUrl.trim(),
        token: srcToken.trim() || undefined,
        tool: srcTool.trim() || undefined,
      });
      await loadSources();
      setSrcName("");
      setSrcUrl("");
      setSrcToken("");
      setSrcTool("");
      setProbedTools([]);
      setAddSrcOpen(false);
      toast("Đã thêm nguồn prompt mới");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setAddingSrc(false);
    }
  }

  async function handleDeleteSource(src: PromptSource) {
    try {
      await api.prompts.removeSource(src.id);
      await loadSources();
      if (sourceFilter === src.id) setSourceFilter("");
      await loadTemplates();
      toast(`Đã xóa nguồn “${src.name}”`);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function copyMcpEndpoint() {
    try {
      await navigator.clipboard.writeText(localMcpUrl);
      setCopiedMcp(true);
      toast("Đã sao chép endpoint MCP");
      window.setTimeout(() => setCopiedMcp(false), 1600);
    } catch {
      toast("Không thể sao chép", { tone: "error" });
    }
  }

  function applyAndClose(tpl: PromptTemplate) {
    onApplyPrompt(tpl.prompt, tpl.aspect !== "auto" ? tpl.aspect : undefined);
    setSelected(null);
    onClose();
    toast("Đã nạp raw prompt vào ô nhập");
  }

  const lastSyncLabel = syncSettings.lastAutoSyncAt ? `Cập nhật ${viTimeAgo(syncSettings.lastAutoSyncAt)}` : "Chưa đồng bộ";

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={
        <span className={s.modalTitleRow}>
          <Sparkles size={16} aria-hidden="true" />
          <span>Kho mẫu</span>
        </span>
      }
      size="full"
      bodyClassName={s.modalBody}
    >
      <div className={s.shell}>
        {/* Header Toolbar */}
        <div className={s.topBar}>
          <div className={s.topLeft}>
            <Segmented<HubTab>
              label="Khu vực thư viện mẫu"
              value={tab}
              onChange={(next) => {
                setTab(next);
                if (next !== "templates") setSelected(null);
              }}
              options={[
                { value: "templates", label: `Gallery (${totalCount})`, icon: <LayoutGrid size={13} aria-hidden="true" /> },
                { value: "sources", label: `Nguồn (${sources.length})`, icon: <Database size={13} aria-hidden="true" /> },
              ]}
            />
            <span className={s.syncMetaChip} title="Thời gian đồng bộ gần nhất">
              <Clock size={12} aria-hidden="true" />
              {lastSyncLabel}
              {visualTotal > 0 ? ` · ${visualTotal} có ảnh` : ""}
            </span>
          </div>

          <div className={s.topRight}>
            <button
              type="button"
              className={cx(s.autoPill, syncSettings.autoSync && s.autoPillOn)}
              disabled={savingSettings}
              aria-pressed={syncSettings.autoSync}
              onClick={() => void handleUpdateSettings({ autoSync: !syncSettings.autoSync })}
              title={`Tự động cập nhật mỗi ${syncSettings.intervalHours} giờ`}
            >
              <span className={cx(s.autoDot, syncSettings.autoSync && s.autoDotOn)} aria-hidden="true" />
              <Clock size={12} aria-hidden="true" />
              {syncSettings.intervalHours}h
            </button>
            <Button
              size="sm"
              variant="secondary"
              loading={syncingAll}
              icon={!syncingAll ? <RefreshCw size={13} aria-hidden="true" /> : undefined}
              onClick={() => void handleSyncAll()}
            >
              {syncingAll ? "Đang cập nhật…" : "Cập nhật"}
            </Button>
            {tab === "templates" && !selected ? (
              <Button
                size="sm"
                variant="secondary"
                icon={newOpen ? <X size={13} aria-hidden="true" /> : <BookmarkPlus size={13} aria-hidden="true" />}
                onClick={() => setNewOpen((v) => !v)}
              >
                {newOpen ? "Đóng" : "Lưu"}
              </Button>
            ) : tab === "sources" ? (
              <Button
                size="sm"
                variant="secondary"
                icon={addSrcOpen ? <X size={13} aria-hidden="true" /> : <Plus size={13} aria-hidden="true" />}
                onClick={() => setAddSrcOpen((v) => !v)}
              >
                {addSrcOpen ? "Đóng" : "Thêm"}
              </Button>
            ) : null}
          </div>
        </div>

        {/* TEMPLATES TAB: SPLIT DETAIL VIEW */}
        {tab === "templates" && selected ? (
          <div className={s.detailView}>
            <div className={s.detailNav}>
              <Button size="sm" variant="ghost" icon={<ArrowLeft size={14} aria-hidden="true" />} onClick={() => setSelected(null)}>
                Thư viện
              </Button>
              <div className={s.detailNavRight}>
                <IconButton
                  label={selected.favorite ? "Bỏ yêu thích" : "Yêu thích"}
                  active={selected.favorite}
                  small
                  onClick={() => void toggleFavorite(selected)}
                >
                  <Star size={15} fill={selected.favorite ? "currentColor" : "none"} aria-hidden="true" />
                </IconButton>
                {selected.externalUrl && (
                  <a
                    href={selected.externalUrl}
                    target="_blank"
                    rel="noreferrer noopener"
                    className={s.extLink}
                  >
                    Nguồn <ExternalLink size={12} aria-hidden="true" />
                  </a>
                )}
                {selected.sourceId !== "builtin" && (
                  <IconButton label="Xóa mẫu" small onClick={() => void deleteTemplate(selected)}>
                    <Trash2 size={14} aria-hidden="true" />
                  </IconButton>
                )}
              </div>
            </div>

            <div className={s.detailSplit}>
              <div className={s.detailMediaStage}>
                {selected.mediaType === "video" && selected.mediaUrl ? (
                  <video
                    key={selected.id}
                    src={selected.mediaUrl}
                    poster={selected.previewUrl || undefined}
                    controls
                    autoPlay={!prefersReducedMotion()}
                    muted
                    loop
                    playsInline
                    className={s.detailMedia}
                  />
                ) : selected.previewUrl && !brokenImages[selected.id] ? (
                  <img
                    src={selected.previewUrl}
                    alt={selected.title}
                    referrerPolicy="no-referrer"
                    className={s.detailMedia}
                    onError={() => setBrokenImages((prev) => ({ ...prev, [selected.id]: true }))}
                  />
                ) : (
                  <div className={s.detailMediaFallback}>
                    <Sparkles size={24} aria-hidden="true" />
                    <span>Mẫu prompt văn bản</span>
                  </div>
                )}

                <div className={s.detailMetaStrip}>
                  <span className={s.metaBadge}>
                    {selected.mediaType === "video" ? <Film size={11} aria-hidden="true" /> : <ImageIcon size={11} aria-hidden="true" />}
                    {selected.mediaType === "video" ? "Video" : "Ảnh"}
                  </span>
                  {selected.modelHint && <span className={s.metaBadge}>{selected.modelHint}</span>}
                  <span className={s.metaBadge}>{selected.aspect === "auto" ? "Auto" : selected.aspect}</span>
                  {selected.topic && <span className={s.metaBadge}>{TOPIC_LABELS[selected.topic] ?? selected.topic}</span>}
                  <span className={s.metaBadge}>{selected.sourceName}</span>
                </div>
              </div>

              <div className={s.detailPanel}>
                <h2 className={s.detailTitle}>{selected.title}</h2>
                {selected.collections && selected.collections.length > 0 && (
                  <div className={s.tagRow}>
                    {selected.collections.map((key) => (
                      <span key={key} className={s.collectionBadge}>
                        {COLLECTION_SHORT_LABELS[key] ?? key}
                      </span>
                    ))}
                  </div>
                )}
                {selected.tags.length > 0 && (
                  <div className={s.tagRow}>
                    {selected.tags.map((tag) => (
                      <span key={tag} className={s.tagChip}>
                        {tag}
                      </span>
                    ))}
                  </div>
                )}

                <div className={s.promptBox}>
                  <div className={s.promptBoxHead}>
                    <span>Raw Prompt</span>
                    <button type="button" className={s.copyInlineBtn} onClick={() => void copyPrompt(selected)}>
                      {copiedPromptId === selected.id ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
                      {copiedPromptId === selected.id ? "Đã chép" : "Sao chép"}
                    </button>
                  </div>
                  <pre className={s.promptFull}>{selected.prompt}</pre>
                </div>

                {selected.negative && (
                  <div className={s.promptBox}>
                    <div className={s.promptBoxHead}>
                      <span>Negative Prompt</span>
                    </div>
                    <pre className={cx(s.promptFull, s.promptNeg)}>{selected.negative}</pre>
                  </div>
                )}

                <div className={s.detailCtas}>
                  <Button variant="primary" icon={<Check size={14} aria-hidden="true" />} onClick={() => applyAndClose(selected)}>
                    Dùng prompt
                  </Button>
                  {onSendToVideo && (
                    <Button
                      variant="secondary"
                      icon={<Clapperboard size={14} aria-hidden="true" />}
                      onClick={() => {
                        onSendToVideo(selected.prompt, selected.aspect !== "auto" ? selected.aspect : undefined);
                        setSelected(null);
                        onClose();
                      }}
                    >
                      Sang Video
                    </Button>
                  )}
                </div>

                <div className={s.remixCard}>
                  <div className={s.remixCardHead}>
                    <Wand2 size={14} aria-hidden="true" />
                    <strong>Remix theo sản phẩm của tôi</strong>
                    {attachedImages.length > 0 && <span className={s.refChip}>{attachedImages.length} ảnh đính kèm</span>}
                  </div>
                  <div className={s.remixRow}>
                    <input
                      className={cx(inputClass, s.flexInput)}
                      placeholder="Vd: đổi sang chai serum LUNA màu hổ phách, bối cảnh quán cà phê Sài Gòn…"
                      value={detailRemixNote}
                      onChange={(e) => setDetailRemixNote(e.target.value)}
                      onKeyDown={(e) => e.key === "Enter" && void handleRemix(selected)}
                    />
                    <Button
                      size="sm"
                      variant="primary"
                      loading={remixing}
                      icon={!remixing ? <Sparkles size={13} aria-hidden="true" /> : undefined}
                      onClick={() => void handleRemix(selected)}
                    >
                      Remix
                    </Button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        ) : null}

        {/* TEMPLATES TAB: VISUAL MASONRY GALLERY */}
        {tab === "templates" && !selected && (
          <div className={s.galleryShell}>
            {newOpen && (
              <div className={s.inlineCard}>
                <div className={s.formGrid}>
                  <Field label="Tiêu đề mẫu">
                    <input
                      className={inputClass}
                      placeholder="Vd: Selfie vlog review serum ban sáng"
                      value={newTitle}
                      onChange={(e) => setNewTitle(e.target.value)}
                    />
                  </Field>
                  <Field label="Danh mục">
                    <select className={inputClass} value={newCategory} onChange={(e) => setNewCategory(e.target.value)}>
                      {SAVE_CATEGORY_OPTIONS.map((c) => (
                        <option key={c.value} value={c.value}>
                          {c.label}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Loại">
                    <select
                      className={inputClass}
                      value={newMediaType}
                      onChange={(e) => setNewMediaType(e.target.value as "image" | "video")}
                    >
                      <option value="image">Ảnh</option>
                      <option value="video">Video</option>
                    </select>
                  </Field>
                  <Field label="Tỷ lệ gợi ý">
                    <select className={inputClass} value={newAspect} onChange={(e) => setNewAspect(e.target.value as Aspect)}>
                      {["auto", "9:16", "4:5", "3:4", "1:1", "4:3", "3:2", "2:3", "16:9"].map((a) => (
                        <option key={a} value={a}>
                          {a === "auto" ? "Tự động" : a}
                        </option>
                      ))}
                    </select>
                  </Field>
                </div>
                <div className={s.formGrid2}>
                  <Field label="URL ảnh preview (tuỳ chọn)">
                    <input
                      className={inputClass}
                      placeholder="https://…"
                      value={newPreviewUrl}
                      onChange={(e) => setNewPreviewUrl(e.target.value)}
                    />
                  </Field>
                  <div className={s.inlineSaveEnd}>
                    <Button size="sm" variant="primary" loading={savingNew} onClick={() => void handleSaveNew()}>
                      Lưu mẫu vào Gallery
                    </Button>
                  </div>
                </div>
                <Field label="Nội dung raw prompt">
                  <textarea
                    className={cx(textareaClass, s.area)}
                    rows={3}
                    placeholder="Dán prompt chất lượng cao vào đây…"
                    value={newPrompt}
                    onChange={(e) => setNewPrompt(e.target.value)}
                  />
                </Field>
              </div>
            )}

            <div className={s.filterBar}>
              <div className={s.searchWrap}>
                <Search size={14} className={s.searchIcon} aria-hidden="true" />
                <input
                  className={cx(inputClass, s.searchInput)}
                  placeholder="Tìm affiliate, review, bán hàng, tiktok shop, mỹ phẩm, 9:16…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </div>

              <Segmented<MediaFilter>
                label="Loại media"
                value={mediaFilter}
                onChange={setMediaFilter}
                options={[
                  { value: "all", label: "Tất cả", icon: <Layers size={12} aria-hidden="true" /> },
                  { value: "image", label: "Ảnh", icon: <ImageIcon size={12} aria-hidden="true" /> },
                  { value: "video", label: "Video", icon: <Film size={12} aria-hidden="true" /> },
                ]}
              />

              <button
                type="button"
                className={cx(s.toggleChip, onlyWithImage && s.toggleChipOn)}
                aria-pressed={onlyWithImage}
                onClick={() => setOnlyWithImage((v) => !v)}
              >
                <ImageIcon size={12} aria-hidden="true" />
                Có ảnh
              </button>

              <select
                className={cx(inputClass, s.sourceSelect)}
                aria-label="Lọc theo nguồn"
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
              >
                <option value="">Tất cả nguồn</option>
                <option value="user">Của tôi</option>
                {sources.map((src) => (
                  <option key={src.id} value={src.id}>
                    {src.name} ({src.itemCount})
                  </option>
                ))}
              </select>
            </div>

            {/* Primary Commercial Goal Strip (Affiliate / Bán hàng / Làm Content) */}
            <div className={s.goalStrip} role="tablist" aria-label="Nhóm mục tiêu">
              <button
                type="button"
                className={cx(s.topicPill, activePill === "all" && s.topicPillOn)}
                onClick={() => setActivePill("all")}
              >
                <Layers size={11} aria-hidden="true" />
                Tất cả
              </button>
              {collections.map((col) => {
                const key = `col:${col.key}`;
                const CIcon = COLLECTION_ICONS[col.key] ?? Sparkles;
                return (
                  <button
                    key={key}
                    type="button"
                    className={cx(s.topicPill, activePill === key && s.topicPillOn)}
                    onClick={() => setActivePill(key)}
                  >
                    <CIcon size={11} aria-hidden="true" />
                    {COLLECTION_SHORT_LABELS[col.key] ?? col.label}
                    {col.count > 0 && <span className={s.pillCount}>{col.count}</span>}
                  </button>
                );
              })}
              <button
                type="button"
                className={cx(s.topicPill, activePill === "fav" && s.topicPillOn)}
                onClick={() => setActivePill("fav")}
              >
                <Star size={11} aria-hidden="true" />
                Yêu thích
              </button>
              <button
                type="button"
                className={cx(s.topicPill, activePill === "cat:custom" && s.topicPillOn)}
                onClick={() => setActivePill("cat:custom")}
              >
                <User size={11} aria-hidden="true" />
                Của tôi
              </button>
            </div>

            {/* Secondary Compact Topic / Design Category Strip */}
            <div className={s.subTopicStrip} role="tablist" aria-label="Chủ đề và phong cách">
              <span className={s.subTopicLabel}>Chủ đề:</span>
              {orderedTopics.map((t) => {
                const key = `topic:${t.slug}`;
                const TIcon = TOPIC_ICONS[t.slug] ?? Sparkles;
                return (
                  <button
                    key={key}
                    type="button"
                    className={cx(s.subTopicPill, activePill === key && s.subTopicPillOn)}
                    onClick={() => setActivePill(key)}
                  >
                    <TIcon size={11} aria-hidden="true" />
                    {TOPIC_LABELS[t.slug] ?? t.slug}
                    <span className={s.pillCount}>{t.count}</span>
                  </button>
                );
              })}
              {orderedTopics.length > 0 && <span className={s.topicDivider} aria-hidden="true" />}
              {CATEGORY_PILLS.map((c) => {
                const key = `cat:${c.value}`;
                const CIcon = c.icon;
                return (
                  <button
                    key={key}
                    type="button"
                    className={cx(s.subTopicPill, activePill === key && s.subTopicPillOn)}
                    onClick={() => setActivePill(key)}
                  >
                    <CIcon size={11} aria-hidden="true" />
                    {c.label}
                  </button>
                );
              })}
            </div>

            <div className={s.galleryScroll}>
              {visualTotal === 0 && !loading && (
                <div className={s.visualEmptyBanner}>
                  <div>
                    <strong>Chưa tải ảnh mẫu từ MuseAIGen / GPT-Image-2 / Civitai</strong>
                    <p>Bấm một lần để tải toàn bộ gallery có ảnh &amp; video preview thật (miễn phí, tự cập nhật mỗi ngày).</p>
                  </div>
                  <Button
                    size="sm"
                    variant="primary"
                    loading={syncingAll}
                    icon={!syncingAll ? <RefreshCw size={13} aria-hidden="true" /> : undefined}
                    onClick={() => void handleSyncAll()}
                  >
                    Tải ảnh mẫu ngay
                  </Button>
                </div>
              )}

              {loading && items.length === 0 ? (
                <div className={s.centerBox}>
                  <Spinner size={22} />
                </div>
              ) : items.length === 0 ? (
                <div className={s.centerBox}>
                  <p>Không tìm thấy mẫu phù hợp. Thử đổi từ khóa hoặc bỏ lọc chủ đề.</p>
                </div>
              ) : (
                (() => {
                  const activeColKey = activePill.startsWith("col:") ? activePill.slice(4) : null;
                  const curatedFirst = Boolean(activeColKey) && !onlyWithImage && textItems.length > 0;
                  const activeColLabel = activeColKey ? (COLLECTION_SHORT_LABELS[activeColKey] ?? activeColKey) : "";

                  const textSectionEl = textItems.length > 0 && (
                    <div className={cx(s.textSection, curatedFirst && s.textSectionFirst)}>
                      {(visualItems.length > 0 || curatedFirst) && (
                        <div className={s.textSectionLabel}>
                          {curatedFirst
                            ? `Bộ mẫu chuyên dụng · ${activeColLabel} (${textItems.length})`
                            : `Mẫu prompt văn bản (${textItems.length})`}
                        </div>
                      )}
                      <div className={s.textGrid}>
                        {textItems.map((tpl) => {
                          const isVid = tpl.mediaType === "video";
                          const catLabel = CATEGORY_LABELS[tpl.category] ?? tpl.category;
                          return (
                            <article key={tpl.id} className={s.textCard}>
                              <div className={s.textCardHead}>
                                <button
                                  type="button"
                                  className={s.textCardTitleBtn}
                                  onClick={() => {
                                    setSelected(tpl);
                                    setDetailRemixNote("");
                                  }}
                                >
                                  <strong title={tpl.title}>{tpl.title}</strong>
                                  <small className={s.textCardMetaRow}>
                                    <span className={s.textMetaBadge}>
                                      {isVid ? <Film size={10} aria-hidden="true" /> : <ImageIcon size={10} aria-hidden="true" />}
                                      {isVid ? "Video" : "Ảnh"}
                                    </span>
                                    <span>
                                      {catLabel} · {tpl.aspect === "auto" ? "Auto" : tpl.aspect}
                                    </span>
                                  </small>
                                </button>
                                <button
                                  type="button"
                                  className={cx(s.starInline, tpl.favorite && s.starInlineOn)}
                                  aria-label={tpl.favorite ? "Bỏ yêu thích" : "Đánh dấu yêu thích"}
                                  onClick={() => void toggleFavorite(tpl)}
                                >
                                  <Star size={14} fill={tpl.favorite ? "currentColor" : "none"} aria-hidden="true" />
                                </button>
                              </div>
                              <p className={s.textPrompt}>{tpl.prompt}</p>
                              <div className={s.textActions}>
                                <Button size="sm" variant="primary" onClick={() => applyAndClose(tpl)}>
                                  Dùng ngay
                                </Button>
                                {isVid && onSendToVideo ? (
                                  <Button
                                    size="sm"
                                    variant="secondary"
                                    icon={<Clapperboard size={12} aria-hidden="true" />}
                                    onClick={() => {
                                      onSendToVideo(tpl.prompt, tpl.aspect !== "auto" ? tpl.aspect : undefined);
                                      setSelected(null);
                                      onClose();
                                    }}
                                  >
                                    Sang Video
                                  </Button>
                                ) : (
                                  <Button
                                    size="sm"
                                    variant="secondary"
                                    icon={<Wand2 size={12} aria-hidden="true" />}
                                    onClick={() => {
                                      setSelected(tpl);
                                      setDetailRemixNote("");
                                    }}
                                  >
                                    Remix
                                  </Button>
                                )}
                                <IconButton label="Sao chép raw prompt" small onClick={() => void copyPrompt(tpl)}>
                                  {copiedPromptId === tpl.id ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                                </IconButton>
                              </div>
                            </article>
                          );
                        })}
                      </div>
                    </div>
                  );

                  const visualSectionEl = visualItems.length > 0 && (
                    <div className={curatedFirst ? s.visualAfterCurated : undefined}>
                      {curatedFirst && (
                        <div className={s.textSectionLabel}>
                          Thư viện có ảnh / video minh họa ({visualItems.length})
                        </div>
                      )}
                      <div className={s.masonry}>
                        {visualItems.map((tpl) => {
                          const aspectStyle = ASPECT_CSS[tpl.aspect] ?? "4 / 5";
                          const isVideo = tpl.mediaType === "video" && Boolean(tpl.mediaUrl);
                          const isHovering = canHoverVideo && isVideo && hoveredId === tpl.id;
                          return (
                            <article
                              key={tpl.id}
                              className={s.visualCard}
                              onMouseEnter={() => isVideo && setHoveredId(tpl.id)}
                              onMouseLeave={() => setHoveredId((cur) => (cur === tpl.id ? null : cur))}
                            >
                              <div className={s.mediaBox} style={{ aspectRatio: aspectStyle }}>
                                <button
                                  type="button"
                                  className={s.cardHit}
                                  aria-label={`Xem mẫu ${tpl.title}`}
                                  onClick={() => {
                                    setSelected(tpl);
                                    setDetailRemixNote("");
                                  }}
                                >
                                  <img
                                    src={tpl.previewUrl}
                                    alt={tpl.title}
                                    loading="lazy"
                                    referrerPolicy="no-referrer"
                                    className={s.cardImg}
                                    onError={() => setBrokenImages((prev) => ({ ...prev, [tpl.id]: true }))}
                                  />
                                  {isHovering && (
                                    <video
                                      src={tpl.mediaUrl}
                                      poster={tpl.previewUrl}
                                      autoPlay
                                      muted
                                      loop
                                      playsInline
                                      className={s.cardVideo}
                                    />
                                  )}
                                </button>

                                <div className={s.topBadges}>
                                  <span className={s.badgeDark}>
                                    {isVideo && <Play size={10} fill="currentColor" aria-hidden="true" />}
                                    {tpl.modelHint || (isVideo ? "Video" : "Ảnh")}
                                  </span>
                                  {tpl.aspect !== "auto" && <span className={s.badgeDark}>{tpl.aspect}</span>}
                                </div>

                                <button
                                  type="button"
                                  className={cx(s.cardStar, tpl.favorite && s.cardStarOn)}
                                  aria-label={tpl.favorite ? "Bỏ yêu thích" : "Đánh dấu yêu thích"}
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    void toggleFavorite(tpl);
                                  }}
                                >
                                  <Star size={13} fill={tpl.favorite ? "currentColor" : "none"} aria-hidden="true" />
                                </button>

                                <div className={s.cardScrim}>
                                  <strong className={s.cardTitle}>{tpl.title}</strong>
                                  <div className={s.cardHoverRow}>
                                    <button
                                      type="button"
                                      className={s.scrimBtnPrimary}
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        applyAndClose(tpl);
                                      }}
                                    >
                                      Dùng ngay
                                    </button>
                                    <button
                                      type="button"
                                      className={s.scrimBtn}
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        setSelected(tpl);
                                        setDetailRemixNote("");
                                      }}
                                    >
                                      <Wand2 size={11} aria-hidden="true" />
                                      Remix
                                    </button>
                                  </div>
                                </div>
                              </div>
                            </article>
                          );
                        })}
                      </div>
                    </div>
                  );

                  return curatedFirst ? (
                    <>
                      {textSectionEl}
                      {visualSectionEl}
                    </>
                  ) : (
                    <>
                      {visualSectionEl}
                      {textSectionEl}
                    </>
                  );
                })()
              )}
            </div>
          </div>
        )}

        {/* SOURCES & SCHEDULE TAB */}
        {tab === "sources" && (
          <div className={s.sourcesWrap}>
            <div className={s.scheduleCard}>
              <div className={s.scheduleInfo}>
                <strong className={s.headIconRow}>
                  <CalendarClock size={15} aria-hidden="true" />
                  <span>Lịch tự động cập nhật</span>
                </strong>
                <small>
                  Tự kéo mẫu mới từ MuseAIGen, GPT-Image-2, AIGC-Hackers, Civitai &amp; PromptHub.xin.
                  {syncSettings.lastAutoSyncAt ? ` Lần cuối: ${viTimeAgo(syncSettings.lastAutoSyncAt)}.` : ""}
                </small>
              </div>
              <div className={s.scheduleControls}>
                <label className={s.switchPair}>
                  <span>Tự cập nhật</span>
                  <Switch
                    checked={syncSettings.autoSync}
                    onChange={(checked) => void handleUpdateSettings({ autoSync: checked })}
                    label="Tự động cập nhật hàng ngày"
                  />
                </label>
                <select
                  className={cx(inputClass, s.intervalSelect)}
                  aria-label="Tần suất tự cập nhật"
                  value={syncSettings.intervalHours}
                  onChange={(e) => void handleUpdateSettings({ intervalHours: Number(e.target.value) })}
                >
                  <option value={12}>Mỗi 12 giờ</option>
                  <option value={24}>Mỗi 24 giờ (Khuyên dùng)</option>
                  <option value={72}>Mỗi 3 ngày</option>
                </select>
                <Button
                  size="sm"
                  variant="primary"
                  loading={syncingAll}
                  icon={!syncingAll ? <RefreshCw size={13} aria-hidden="true" /> : undefined}
                  onClick={() => void handleSyncAll()}
                >
                  Đồng bộ tất cả
                </Button>
              </div>
            </div>

            <div className={s.mcpLocalBox}>
              <div className={s.mcpLocalText}>
                <strong className={s.headIconRow}>
                  <Plug size={15} aria-hidden="true" />
                  <span>Local MCP Server</span>
                </strong>
                <small>Kết nối Cursor, Claude Desktop hoặc n8n tới WiseAI.</small>
              </div>
              <div className={s.mcpEndpointRow}>
                <code>{localMcpUrl}</code>
                <Button size="sm" variant="secondary" icon={copiedMcp ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />} onClick={() => void copyMcpEndpoint()}>
                  {copiedMcp ? "Đã chép" : "Chép"}
                </Button>
              </div>
            </div>

            {addSrcOpen && (
              <div className={s.inlineCard}>
                <div className={s.formGrid}>
                  <Field label="Tên nguồn">
                    <input
                      className={inputClass}
                      placeholder="Vd: Bộ prompt riêng trên GitHub"
                      value={srcName}
                      onChange={(e) => setSrcName(e.target.value)}
                    />
                  </Field>
                  <Field label="Loại nguồn">
                    <select
                      className={inputClass}
                      value={srcKind}
                      onChange={(e) => setSrcKind(e.target.value as Exclude<PromptSourceKind, "builtin">)}
                    >
                      <option value="github_json">GitHub Raw JSON / JSONL</option>
                      <option value="huggingface">Hugging Face Dataset API</option>
                      <option value="custom_json">Custom JSON Endpoint</option>
                      <option value="civitai">Civitai Images API</option>
                      <option value="prompthub_public">PromptHub.xin Public Image Gallery</option>
                      <option value="mcp">MCP Server (Streamable HTTP)</option>
                    </select>
                  </Field>
                  <Field label="Bearer Token (tuỳ chọn)">
                    <input
                      className={inputClass}
                      type="password"
                      placeholder="Không lộ ra ngoài trình duyệt"
                      value={srcToken}
                      onChange={(e) => setSrcToken(e.target.value)}
                    />
                  </Field>
                </div>

                <Field label="URL nguồn">
                  <div className={s.remixRow}>
                    <input
                      className={cx(inputClass, s.flexInput)}
                      placeholder={
                        srcKind === "mcp"
                          ? "https://mcp.example.com/mcp"
                          : srcKind === "prompthub_public"
                            ? "https://prompthub.xin/api/prompts/public"
                            : "https://raw.githubusercontent.com/user/repo/main/data/prompts.json"
                      }
                      value={srcUrl}
                      onChange={(e) => setSrcUrl(e.target.value)}
                    />
                    {srcKind === "mcp" && (
                      <Button size="sm" variant="secondary" loading={probingTools} icon={<Wrench size={13} aria-hidden="true" />} onClick={() => void handleProbeMcpTools()}>
                        Quét tool
                      </Button>
                    )}
                  </div>
                </Field>

                {srcKind === "mcp" && (
                  <Field label="Tên MCP tool mặc định">
                    <input
                      className={inputClass}
                      placeholder="Vd: search_prompts"
                      value={srcTool}
                      onChange={(e) => setSrcTool(e.target.value)}
                    />
                    {probedTools.length > 0 && (
                      <div className={s.toolList}>
                        {probedTools.map((t) => (
                          <button
                            key={t.name}
                            type="button"
                            className={cx(s.topicPill, srcTool === t.name && s.topicPillOn)}
                            onClick={() => setSrcTool(t.name)}
                          >
                            {t.name}
                          </button>
                        ))}
                      </div>
                    )}
                  </Field>
                )}

                <div className={s.inlineActions}>
                  <Button size="sm" variant="primary" loading={addingSrc} icon={<BookmarkPlus size={13} aria-hidden="true" />} onClick={() => void handleAddSource()}>
                    Lưu nguồn
                  </Button>
                </div>
              </div>
            )}

            <div className={s.sourceList}>
              {sources.map((src) => (
                <div key={src.id} className={s.sourceRow}>
                  <div className={s.sourceMain}>
                    <div className={s.sourceHead}>
                      <strong>{src.name}</strong>
                      <span className={s.kindBadge}>{SOURCE_KIND_LABELS[src.kind]}</span>
                      <span className={s.countBadge}>{src.itemCount} mẫu</span>
                      {src.hasToken && <span className={s.kindBadge}>Có token</span>}
                    </div>
                    {src.url && <div className={s.sourceUrl}>{src.url}</div>}
                    <div className={s.syncMeta}>
                      {src.lastSyncedAt ? `Đồng bộ ${viTimeAgo(src.lastSyncedAt)}` : "Chưa đồng bộ"}
                    </div>
                    {src.lastError && <div className={s.sourceErr}>{src.lastError}</div>}
                  </div>
                  <div className={s.sourceActions}>
                    {(src.kind === "civitai" || src.kind === "mcp") && (
                      <input
                        className={cx(inputClass, s.syncQuery)}
                        placeholder={src.kind === "civitai" ? "Từ khóa Civitai…" : "Tham số query…"}
                        value={syncQueryById[src.id] ?? src.defaultQuery ?? ""}
                        onChange={(e) => setSyncQueryById((prev) => ({ ...prev, [src.id]: e.target.value }))}
                      />
                    )}
                    {src.kind !== "builtin" && (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={syncingId === src.id}
                        icon={syncingId !== src.id ? <RefreshCw size={13} aria-hidden="true" /> : undefined}
                        onClick={() => void handleSyncSource(src)}
                      >
                        Đồng bộ
                      </Button>
                    )}
                    {src.id !== "builtin" && (
                      <IconButton label="Xóa nguồn" small onClick={() => void handleDeleteSource(src)}>
                        <Trash2 size={14} aria-hidden="true" />
                      </IconButton>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
