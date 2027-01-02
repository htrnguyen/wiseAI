import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  BookmarkPlus,
  Brush,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Clapperboard,
  Columns2,
  Copy,
  CornerUpLeft,
  Crop,
  Download,
  FileText,
  Flame,
  Gem,
  History,
  Image as ImageIcon,
  ImageMinus,
  ImagePlus,
  Maximize2,
  MessageSquareText,
  MessagesSquare,
  Monitor,
  Mountain,
  Package,
  Palette,
  Pencil,
  Plus,
  RotateCcw,
  RotateCw,
  Smartphone,
  Smile,
  Sparkles,
  Square,
  Sun,
  Tag,
  Trash2,
  Type,
  Wand2,
  X,
} from "lucide-react";
import {
  api,
  defaultSettings,
  type Aspect,
  type Asset,
  type GenerateSettings,
  type OutputImage,
  type RunDetail,
  type RunSummary,
  type SocialCopyLength,
  type SocialPlatform,
  type VideoAspect,
} from "../lib/api";
import { useLive } from "../lib/events";
import { timeAgo } from "../lib/format";
import { sendToVideo, takeHandoff, useHandoff } from "../lib/handoff";
import { isMod } from "../lib/keys";
import { load, save } from "../lib/prefs";
import { ImageStrip, MAX_IMAGES, useImageDrop } from "../components/composer/ImageStrip";
import { MarkArea } from "../components/composer/MarkArea";
import { PromptBox } from "../components/composer/PromptBox";
import { Lightbox, type LightboxItem } from "../components/media/Lightbox";
import { IPhoneSimulator, type SocialMediaItem } from "../components/preview/IPhoneSimulator";
import { PromptHubModal } from "../components/studio/PromptHubModal";
import { FacebookIcon, InstagramIcon, ThreadsIcon } from "../components/ui/BrandIcons";
import {
  AspectPopoverButton,
  CountPopoverButton,
  CreateAdvancedPopoverButton,
  IMAGE_ASPECT_META,
  QualitySizePopoverButton,
} from "../components/studio/StudioControls";
import {
  downloadFile,
  generateData,
  isActive,
  outputAsset,
  primeRun,
  runInputs,
  useRunDetails,
  useTrash,
  workNodeId,
} from "../components/media/RunResults";
import { Button, Chip, IconButton, Popover, Segmented, Spinner, cx, inputClass, textareaClass, toast, usePopover } from "../components/ui";
import s from "./create.module.css";

type CanvasView = "canvas" | "iphone" | "web";
type MobileTab = "chat" | "preview";

interface CreatePrefs {
  settings: GenerateSettings;
  folder: string | null;
  platform: SocialPlatform;
  canvasView: CanvasView;
  simulateCrop: boolean;
}

interface ChatThread {
  id: string;
  runs: RunSummary[];
  updatedAt: number;
  title: string;
  cover: string | null;
  outputCount: number;
}

interface EditTarget {
  threadId: string;
  runId: string;
  output: OutputImage;
  version: number;
}

const DEFAULT_PREFS: CreatePrefs = {
  settings: defaultSettings,
  folder: null,
  platform: "facebook",
  canvasView: "canvas",
  simulateCrop: true,
};

const NEW_THREAD_ID = "__new__";

function loadPrefs(): CreatePrefs {
  const p = load<Partial<CreatePrefs> & { viewMode?: string }>("create", DEFAULT_PREFS);
  const saved = p.settings as (Partial<GenerateSettings> & { advanced?: { negative?: string } }) | undefined;
  const settings: GenerateSettings = {
    ...defaultSettings,
    ...saved,
    transparent: false,
    avoid: saved?.avoid ?? saved?.advanced?.negative ?? "",
  };
  settings.count = Math.min(4, Math.max(1, Math.round(settings.count) || 1));
  const rawView = p.canvasView ?? p.viewMode;
  const canvasView: CanvasView = rawView === "iphone" || rawView === "web" ? rawView : "canvas";
  return {
    settings,
    folder: typeof p.folder === "string" ? p.folder : null,
    platform: p.platform === "instagram" || p.platform === "threads" ? p.platform : "facebook",
    canvasView,
    simulateCrop: p.simulateCrop !== false,
  };
}

const EXAMPLES: { icon: typeof Type; label: string; prompt: string; apply: (v: GenerateSettings) => GenerateSettings }[] = [
  {
    icon: Package,
    label: "Ảnh sản phẩm",
    prompt: "Chụp sản phẩm mỹ phẩm tối giản trên mặt đá kem, ánh nắng xiên mềm qua rèm cửa, bố cục editorial",
    apply: (v) => ({ ...v, transparent: false, aspect: "4:5" }),
  },
  {
    icon: Type,
    label: "Chữ trong ảnh",
    prompt: 'Biển bảng quán cà phê gỗ có dòng chữ "Fresh Coffee · Open Late", ánh nắng sớm ấm, ảnh chụp thật',
    apply: (v) => ({ ...v, transparent: false }),
  },
  {
    icon: Mountain,
    label: "Phong cảnh 2K",
    prompt: "Vịnh sương mù lúc bình minh với căn nhà gỗ đỏ ven mặt nước, ảnh phong cảnh điện ảnh 2K",
    apply: (v) => ({ ...v, transparent: false, size: "2k", aspect: "16:9" }),
  },
];

const QUICK_EDITS: { label: string; text: string; icon: typeof Wand2 }[] = [
  { label: "Sửa chi tiết", text: "Sửa lại chi tiết bị lỗi cho tự nhiên và sắc nét hơn, giữ nguyên bố cục và phong cách cũ", icon: Wand2 },
  { label: "Sửa chữ", text: "Sửa lỗi chính tả và căn chỉnh lại chữ trong ảnh cho rõ nét, giữ nguyên toàn bộ cảnh", icon: Type },
  { label: "Ánh sáng", text: "Điều chỉnh ánh sáng tự nhiên, mềm và có chiều sâu hơn, giữ nguyên chủ thể", icon: Sun },
  { label: "Thay nền", text: "Giữ nguyên chủ thể chính, thay nền phía sau thành ", icon: ImageMinus },
  { label: "Chỉnh màu", text: "Cân chỉnh lại tông màu hài hòa, tự nhiên và sang trọng hơn, giữ nguyên bố cục", icon: Palette },
];

const CAPTION_TONES: { value: string; icon: typeof Smile }[] = [
  { value: "Tự nhiên", icon: Smile },
  { value: "Bán hàng", icon: Tag },
  { value: "Sang trọng", icon: Gem },
  { value: "Kể chuyện", icon: BookOpen },
  { value: "Bắt trend", icon: Flame },
];

const VIDEO_ASPECTS = new Set<string>(["9:16", "3:4", "4:5", "1:1", "4:3", "16:9"]);
const RESULT_LIMIT = 60;
const errorToast = (e: unknown) => toast((e as Error).message, { tone: "error" });

function toVideoAspect(aspect: Aspect): VideoAspect {
  if (VIDEO_ASPECTS.has(aspect)) return aspect as VideoAspect;
  if (aspect === "2:3") return "3:4";
  if (aspect === "3:2") return "4:3";
  return "9:16";
}

function isLongPrompt(text: string): boolean {
  return text.length > 220 || text.split("\n").length > 4;
}

function runOutputsFor(run: RunSummary, detail: RunDetail | undefined): OutputImage[] {
  const node = detail?.nodes[workNodeId(detail)];
  return node?.outputs?.length ? node.outputs : run.outputs;
}

export function Create() {
  const navigate = useNavigate();
  const initial = useMemo(loadPrefs, []);
  const threadPop = usePopover();

  const [prompt, setPrompt] = useState("");
  const [caption, setCaption] = useState("");
  const [captionTone, setCaptionTone] = useState("Tự nhiên");
  const [captionLength, setCaptionLength] = useState<SocialCopyLength>("medium");
  const [captionGoal, setCaptionGoal] = useState("");
  const [captionVariants, setCaptionVariants] = useState<string[]>([]);
  const [activeVariantIdx, setActiveVariantIdx] = useState(0);
  const [captionOpen, setCaptionOpen] = useState(false);
  const [captionBusy, setCaptionBusy] = useState(false);
  const [copiedCaption, setCopiedCaption] = useState(false);
  const [promptHubOpen, setPromptHubOpen] = useState(false);
  const [smartEdit, setSmartEdit] = useState(false);
  const [images, setImages] = useState<Asset[]>([]);
  const [settings, setSettings] = useState<GenerateSettings>(initial.settings);
  const [editCustomAspect, setEditCustomAspect] = useState<Aspect | null>(null);
  const [folder, setFolder] = useState<string | null>(initial.folder);
  const [platform, setPlatform] = useState<SocialPlatform>(initial.platform);
  const [canvasView, setCanvasView] = useState<CanvasView>(initial.canvasView);
  const [simulateCrop, setSimulateCrop] = useState(initial.simulateCrop);
  const [mobileTab, setMobileTab] = useState<MobileTab>("chat");
  const [compareMode, setCompareMode] = useState(false);

  const [improving, setImproving] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [slideIdx, setSlideIdx] = useState(0);
  const [openPath, setOpenPath] = useState<string | null>(null);

  const [pinnedEdit, setPinnedEdit] = useState<EditTarget | null>(null);
  const [dismissedEditThreadId, setDismissedEditThreadId] = useState<string | null>(null);
  const [markedEdit, setMarkedEdit] = useState<{ sourceAssetId: string; asset: Asset } | null>(null);
  const [markingAsset, setMarkingAsset] = useState<Asset | null>(null);
  const [expandedPrompts, setExpandedPrompts] = useState<Record<string, boolean>>({});

  const fileInput = useRef<HTMLInputElement>(null);
  const chatStreamRef = useRef<HTMLDivElement>(null);
  const composerWrapRef = useRef<HTMLDivElement>(null);
  const enhanceAbort = useRef<AbortController | null>(null);
  const copyAbort = useRef<AbortController | null>(null);
  const submittedRunIdsRef = useRef<Set<string>>(new Set());
  const toastedFailIdsRef = useRef<Set<string>>(new Set());
  const loadedCaptionThreadRef = useRef<string | null>(null);
  const captionSaveTimerRef = useRef<number | null>(null);
  const imagesRef = useRef(images);
  imagesRef.current = images;

  useEffect(() => {
    save("create", { settings, folder, platform, canvasView, simulateCrop });
  }, [settings, folder, platform, canvasView, simulateCrop]);

  useEffect(
    () => () => {
      enhanceAbort.current?.abort();
      copyAbort.current?.abort();
    },
    [],
  );

  const runsMap = useLive((st) => st.runs);
  const runs = useMemo(
    () =>
      Object.values(runsMap)
        .filter((r) => r.kind === "create")
        .sort((a, b) => b.createdAt - a.createdAt)
        .slice(0, RESULT_LIMIT),
    [runsMap],
  );
  const details = useRunDetails(runs);
  const { trashed, trash } = useTrash();

  // Group create runs into conversational threads (oldest->newest inside each thread).
  const threads = useMemo<ChatThread[]>(() => {
    const map = new Map<string, RunSummary[]>();
    for (const r of runs) {
      const tid = r.threadId || r.id;
      const list = map.get(tid);
      if (list) list.push(r);
      else map.set(tid, [r]);
    }
    const grouped: ChatThread[] = [];
    for (const [id, list] of map.entries()) {
      const ordered = [...list].sort((a, b) => a.createdAt - b.createdAt);
      const first = ordered[0];
      const latest = ordered[ordered.length - 1];
      let cover: string | null = null;
      let outputCount = 0;
      for (let i = ordered.length - 1; i >= 0; i--) {
        const outs = runOutputsFor(ordered[i], details[ordered[i].id]).filter((o) => !trashed.has(o.path));
        outputCount += outs.length;
        if (!cover && outs.length) cover = outs[outs.length - 1].thumb;
      }
      grouped.push({
        id,
        runs: ordered,
        updatedAt: Math.max(...ordered.map((x) => x.finishedAt ?? x.startedAt ?? x.createdAt)),
        title: (first.userMessage || first.name || latest.name).split("\n")[0].slice(0, 80) || "Phiên tạo ảnh",
        cover,
        outputCount,
      });
    }
    return grouped.sort((a, b) => b.updatedAt - a.updatedAt);
  }, [runs, details, trashed]);

  const currentThread = useMemo(() => {
    if (activeThreadId === NEW_THREAD_ID) return null;
    if (activeThreadId) return threads.find((t) => t.id === activeThreadId) ?? threads[0] ?? null;
    return threads[0] ?? null;
  }, [activeThreadId, threads]);

  // All finished outputs inside the current thread in chronological order (#1, #2, #3...).
  const threadEntries = useMemo(() => {
    if (!currentThread) return [];
    let version = 0;
    return currentThread.runs.flatMap((r) => {
      const d = details[r.id];
      const inputs = runInputs(d);
      const outputs = runOutputsFor(r, d).filter((o) => !trashed.has(o.path));
      return outputs.map((o) => {
        version += 1;
        return {
          version,
          runId: r.id,
          run: r,
          output: o,
          compareUrl: r.editFromAssetId && inputs.length >= 1 ? inputs[0].url : inputs.length === 1 ? inputs[0].url : null,
          item: {
            url: o.url,
            path: o.path,
            name: o.name,
            compareUrl: inputs.length >= 1 ? inputs[0].url : null,
          } as LightboxItem,
        };
      });
    });
  }, [currentThread, details, trashed]);

  const openIndex = openPath ? threadEntries.findIndex((e) => e.item.path === openPath) : -1;

  const selectedRunOutputs = useMemo(() => {
    if (!threadEntries.length) return [];
    if (selectedRunId) {
      const picked = threadEntries.filter((e) => e.runId === selectedRunId);
      if (picked.length) return picked;
    }
    const lastRunId = threadEntries[threadEntries.length - 1].runId;
    return threadEntries.filter((e) => e.runId === lastRunId);
  }, [selectedRunId, threadEntries]);

  useEffect(() => {
    setSlideIdx((prev) => (selectedRunOutputs.length ? Math.min(prev, selectedRunOutputs.length - 1) : 0));
  }, [selectedRunOutputs.length]);

  const activeEntry = selectedRunOutputs[slideIdx] ?? selectedRunOutputs[0] ?? null;
  const primaryOutput = activeEntry?.output ?? null;
  const activeRunDetail = activeEntry ? details[activeEntry.runId] : undefined;
  const activeCompareUrl = activeEntry?.compareUrl ?? null;

  useEffect(() => {
    if (!activeCompareUrl && compareMode) setCompareMode(false);
  }, [activeCompareUrl, compareMode]);

  // Auto-lock the current thread's selected (or latest) image for conversational editing.
  const activeEditTarget = useMemo<EditTarget | null>(() => {
    if (!currentThread || dismissedEditThreadId === currentThread.id) return null;
    if (pinnedEdit && pinnedEdit.threadId === currentThread.id) {
      const stillExists = threadEntries.find((e) => e.output.id === pinnedEdit.output.id);
      if (stillExists) return pinnedEdit;
    }
    if (activeEntry) {
      return {
        threadId: currentThread.id,
        runId: activeEntry.runId,
        output: activeEntry.output,
        version: activeEntry.version,
      };
    }
    return null;
  }, [currentThread, dismissedEditThreadId, pinnedEdit, activeEntry, threadEntries]);

  const activeMarked = useMemo(
    () => (activeEditTarget && markedEdit?.sourceAssetId === activeEditTarget.output.id ? markedEdit.asset : null),
    [activeEditTarget, markedEdit],
  );

  // Toast once when a run submitted in this tab fails asynchronously.
  useEffect(() => {
    for (const r of runs) {
      if (r.status === "failed" && submittedRunIdsRef.current.has(r.id) && !toastedFailIdsRef.current.has(r.id)) {
        toastedFailIdsRef.current.add(r.id);
        toast(r.error || "Tạo ảnh thất bại", { tone: "error" });
      }
    }
  }, [runs]);

  // Load saved social caption for the active thread from SQLite.
  useEffect(() => {
    const tid = currentThread?.id ?? null;
    if (!tid) {
      loadedCaptionThreadRef.current = null;
      return;
    }
    let cancelled = false;
    api
      .getThreadCaption(tid)
      .then((rec) => {
        if (cancelled) return;
        loadedCaptionThreadRef.current = tid;
        setCaption(rec.caption || "");
        setCaptionTone(rec.tone || "Tự nhiên");
        setCaptionLength(rec.length || "medium");
        setCaptionGoal(rec.goal || "");
        setCaptionVariants(rec.variants || []);
        setActiveVariantIdx(0);
        if (rec.platform) setPlatform(rec.platform);
      })
      .catch(() => {
        if (!cancelled) loadedCaptionThreadRef.current = tid;
      });
    return () => {
      cancelled = true;
    };
  }, [currentThread?.id]);

  // Debounced persist caption edits back to SQLite per thread.
  useEffect(() => {
    const tid = currentThread?.id ?? null;
    if (!tid || loadedCaptionThreadRef.current !== tid) return;
    if (captionSaveTimerRef.current !== null) window.clearTimeout(captionSaveTimerRef.current);
    captionSaveTimerRef.current = window.setTimeout(() => {
      void api
        .saveThreadCaption(tid, {
          platform,
          tone: captionTone,
          length: captionLength,
          goal: captionGoal,
          caption,
          variants: captionVariants,
        })
        .catch(() => undefined);
    }, 500);
    return () => {
      if (captionSaveTimerRef.current !== null) window.clearTimeout(captionSaveTimerRef.current);
    };
  }, [currentThread?.id, platform, captionTone, captionLength, captionGoal, caption, captionVariants]);

  // Scroll chat stream smoothly to the latest turn when switching thread or submitting.
  useEffect(() => {
    const el = chatStreamRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior: "auto" });
  }, [currentThread?.id, currentThread?.runs.length]);

  const matchFirstImage = useCallback(
    () => setSettings((st) => (st.aspect === "auto" ? st : { ...st, aspect: "auto" })),
    [],
  );

  const changeImages = useCallback((next: Asset[]) => {
    setImages(next);
  }, []);

  const handoffSeq = useHandoff((st) => st.seq);
  useEffect(() => {
    const handed = takeHandoff();
    if (handed.images.length) {
      setActiveThreadId(NEW_THREAD_ID);
      setPinnedEdit(null);
      setMarkedEdit(null);
      if (!imagesRef.current.length) matchFirstImage();
      changeImages(handed.images.slice(0, MAX_IMAGES));
    }
    if (handed.prompt) setPrompt(handed.prompt);
  }, [handoffSeq, matchFirstImage, changeImages]);

  const addImages = useCallback(
    (assets: Asset[]) => {
      if (!assets.length) return;
      if (!imagesRef.current.length && !activeEditTarget) matchFirstImage();
      const next = [...imagesRef.current, ...assets];
      if (next.length > MAX_IMAGES) toast(`Tối đa ${MAX_IMAGES} ảnh — các ảnh dư đã được bỏ qua`);
      changeImages(next.slice(0, MAX_IMAGES));
      setMobileTab("chat");
    },
    [activeEditTarget, matchFirstImage, changeImages],
  );
  const drop = useImageDrop(addImages);

  const focusComposer = useCallback(() => {
    const textarea = composerWrapRef.current?.querySelector("textarea");
    textarea?.focus();
  }, []);

  const hasImages = images.length > 0;
  const hasAnyRef = hasImages || Boolean(activeEditTarget);
  const effectiveAspect: Aspect = activeEditTarget ? editCustomAspect ?? "auto" : settings.aspect;
  const canGenerate = prompt.trim().length > 0 && !improving;
  const activeRun = currentThread?.runs.find((r) => isActive(r.status)) ?? runs.find((r) => isActive(r.status)) ?? null;

  const previewItems: SocialMediaItem[] = useMemo(() => {
    if (selectedRunOutputs.length) {
      return selectedRunOutputs.map((e) => ({ url: e.output.url, alt: e.output.name }));
    }
    return images.map((img) => ({ url: img.url, alt: img.name, width: img.width, height: img.height }));
  }, [selectedRunOutputs, images]);

  const previewAspect: Aspect = useMemo(() => {
    if (selectedRunOutputs.length) {
      const d = details[selectedRunOutputs[0].runId];
      const g = generateData(d);
      if (g?.aspect) return g.aspect;
    }
    return settings.aspect;
  }, [selectedRunOutputs, details, settings.aspect]);

  const activeCanvasItem = previewItems[slideIdx] ?? previewItems[0] ?? null;

  const startNewThread = useCallback(() => {
    setActiveThreadId(NEW_THREAD_ID);
    setSelectedRunId(null);
    setSlideIdx(0);
    setPinnedEdit(null);
    setMarkedEdit(null);
    setEditCustomAspect(null);
    setDismissedEditThreadId(null);
    setCompareMode(false);
    setImages([]);
    setPrompt("");
    setMobileTab("chat");
    threadPop.close();
    window.setTimeout(focusComposer, 40);
  }, [focusComposer, threadPop]);

  const selectThread = useCallback(
    (threadId: string) => {
      setActiveThreadId(threadId);
      setSelectedRunId(null);
      setSlideIdx(0);
      setPinnedEdit(null);
      setMarkedEdit(null);
      setEditCustomAspect(null);
      setDismissedEditThreadId(null);
      setCompareMode(false);
      threadPop.close();
    },
    [threadPop],
  );

  const lockEditTarget = useCallback(
    (entry: { runId: string; output: OutputImage; version: number }) => {
      if (!currentThread) return;
      setSelectedRunId(entry.runId);
      const runOutputs = threadEntries.filter((x) => x.runId === entry.runId);
      const idx = runOutputs.findIndex((x) => x.output.id === entry.output.id);
      if (idx >= 0) setSlideIdx(idx);
      setPinnedEdit({ threadId: currentThread.id, runId: entry.runId, output: entry.output, version: entry.version });
      setDismissedEditThreadId(null);
      setEditCustomAspect(null);
      setMobileTab("chat");
      window.setTimeout(focusComposer, 40);
    },
    [currentThread, threadEntries, focusComposer],
  );

  const openMarkEditor = useCallback(async (output: OutputImage) => {
    try {
      const asset = await outputAsset(output);
      setMarkingAsset(asset);
    } catch (e) {
      errorToast(e);
    }
  }, []);

  const generate = async () => {
    if (!canGenerate || submitting) return;
    setSubmitting(true);
    try {
      const isEditing = Boolean(activeEditTarget && currentThread);
      const res = await api.create({
        ...settings,
        aspect: isEditing ? editCustomAspect ?? "auto" : settings.aspect,
        transparent: false,
        prompt: prompt.trim(),
        images: images.map((i) => i.id),
        folder,
        threadId: isEditing ? currentThread!.id : currentThread?.id ?? undefined,
        parentRunId: isEditing ? activeEditTarget!.runId : undefined,
        editFromAssetId: isEditing ? activeMarked?.id ?? activeEditTarget!.output.id : undefined,
        smartEdit: isEditing ? smartEdit : false,
      });
      submittedRunIdsRef.current.add(res.runId);
      if (res.threadId) setActiveThreadId(res.threadId);
      setSelectedRunId(res.runId);
      setSlideIdx(0);
      setPrompt("");
      setImages([]);
      setMarkedEdit(null);
      setPinnedEdit(null);
      setEditCustomAspect(null);
      setDismissedEditThreadId(null);
      setCompareMode(false);
      await primeRun(res.runId);
      toast(isEditing ? "Đang sửa ảnh theo yêu cầu…" : "Đã gửi lệnh tạo ảnh");
    } catch (e) {
      errorToast(e);
    } finally {
      setSubmitting(false);
    }
  };
  const generateRef = useRef(generate);
  generateRef.current = generate;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Enter" || !isMod(e) || e.defaultPrevented) return;
      if (document.querySelector('[aria-modal="true"]')) return;
      e.preventDefault();
      void generateRef.current();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  async function improvePrompt() {
    if (improving) {
      enhanceAbort.current?.abort();
      return;
    }
    if (!prompt.trim()) return;
    const prev = prompt;
    enhanceAbort.current = new AbortController();
    setImproving(true);
    try {
      const refIds = [
        ...(activeMarked ? [activeMarked.id] : activeEditTarget ? [activeEditTarget.output.id] : []),
        ...images.map((i) => i.id),
      ].slice(0, MAX_IMAGES);
      const r = await api.enhance(prompt, refIds, enhanceAbort.current.signal);
      setPrompt(r.prompt);
      toast("Đã tối ưu prompt", { action: { label: "Hoàn tác", onClick: () => setPrompt(prev) } });
    } catch (e) {
      if ((e as Error).name !== "AbortError") errorToast(e);
    } finally {
      setImproving(false);
    }
  }

  async function optimizeCaption(variantCount = 3) {
    if (captionBusy) {
      copyAbort.current?.abort();
      return;
    }
    const brief = prompt.trim() || caption.trim() || currentThread?.title || "";
    if (!brief) {
      toast("Nhập mô tả ảnh hoặc caption nháp trước", { tone: "error" });
      return;
    }
    copyAbort.current = new AbortController();
    setCaptionBusy(true);
    try {
      const refIds = primaryOutput ? [primaryOutput.id] : images.map((i) => i.id);
      const res = await api.socialCopy(
        {
          prompt: brief,
          caption,
          platform,
          tone: captionTone,
          length: captionLength,
          goal: captionGoal,
          variants: variantCount,
          images: refIds,
        },
        copyAbort.current.signal,
      );
      const list = res.variants?.length ? res.variants : [res.caption];
      setCaptionVariants(list);
      setActiveVariantIdx(0);
      setCaption(list[0] || res.caption);
      toast(`Đã tạo ${list.length} phương án caption (${platform === "facebook" ? "Facebook" : platform === "instagram" ? "Instagram" : "Threads"})`);
    } catch (e) {
      if ((e as Error).name !== "AbortError") errorToast(e);
    } finally {
      setCaptionBusy(false);
    }
  }

  async function savePromptToHub(text: string) {
    const clean = text.trim();
    if (!clean) return;
    try {
      await api.prompts.create({
        title: clean.split("\n")[0].slice(0, 64),
        prompt: clean,
        aspect: settings.aspect,
        category: "custom",
        favorite: true,
      });
      toast("Đã lưu vào Prompt Hub");
    } catch (e) {
      errorToast(e);
    }
  }

  async function copyCaptionText() {
    if (!caption.trim()) return;
    try {
      await navigator.clipboard.writeText(caption);
      setCopiedCaption(true);
      toast("Đã sao chép caption");
      window.setTimeout(() => setCopiedCaption(false), 1600);
    } catch {
      toast("Không thể sao chép caption", { tone: "error" });
    }
  }

  async function retryFailedRun(runId: string) {
    try {
      toastedFailIdsRef.current.delete(runId);
      const res = await api.retryRun(runId, true);
      submittedRunIdsRef.current.add(res.runId);
      setSelectedRunId(res.runId);
      await primeRun(res.runId);
      toast("Đang thử tạo lại ảnh");
    } catch (e) {
      errorToast(e);
    }
  }

  async function reuseRunPrompt(detail: RunDetail | undefined, fallbackText?: string | null) {
    const g = generateData(detail);
    const fullPrompt = g?.prompt ?? fallbackText ?? "";
    if (fullPrompt) setPrompt(fullPrompt);
    if (g) {
      setSettings({
        aspect: g.aspect ?? defaultSettings.aspect,
        size: g.size ?? defaultSettings.size,
        quality: g.quality ?? defaultSettings.quality,
        count: g.count ?? defaultSettings.count,
        transparent: false,
        avoid: g.avoid ?? g.advanced?.negative ?? "",
      });
    }
    setMobileTab("chat");
    window.setTimeout(focusComposer, 40);
    toast("Đã nạp lại prompt vào ô nhập");
  }

  async function cancel(runId: string) {
    try {
      await api.cancelRun(runId);
      toast("Đã hủy lệnh");
    } catch (e) {
      errorToast(e);
    }
  }

  async function handleSendToVideo(specific?: OutputImage) {
    try {
      const assetsToSend = specific
        ? [await outputAsset(specific)]
        : selectedRunOutputs.length
          ? await Promise.all(selectedRunOutputs.slice(0, 6).map((e) => outputAsset(e.output)))
          : images;
      if (!assetsToSend.length) {
        navigate("/video");
        return;
      }
      sendToVideo(assetsToSend, prompt.trim() || caption.trim() || currentThread?.title || null, toVideoAspect(previewAspect));
      navigate("/video");
    } catch (e) {
      errorToast(e);
    }
  }

  async function trashFromLightbox(index: number) {
    const entry = threadEntries[index];
    const next = threadEntries[index + 1] ?? threadEntries[index - 1];
    if (entry && (await trash(entry.output.path))) setOpenPath(next && next !== entry ? next.item.path : null);
  }

  const connected = useLive((st) => st.connected);
  const provider = useLive((st) => st.provider);
  const setProviderModalOpen = useLive((st) => st.setProviderModalOpen);
  const needsSetup = connected && provider !== null && !provider.configured;
  const showSocialControls = canvasView === "iphone" || canvasView === "web";

  const missingRefHint = (run: RunSummary): string | null => {
    const errLow = (run.error || "").toLowerCase();
    const detail = details[run.id];
    const hasNoInputs = detail ? runInputs(detail).length === 0 : false;
    const promptLow = (generateData(detail)?.prompt || run.userMessage || "").toLowerCase();
    if (
      errLow.includes("upload") ||
      errLow.includes("reference image") ||
      errLow.includes("footwear") ||
      (hasNoInputs && (promptLow.includes("uploaded") || promptLow.includes("ảnh mẫu") || promptLow.includes("ảnh tham chiếu")))
    ) {
      return "Prompt nhắc đến ảnh mẫu nhưng chưa đính kèm ảnh. Bấm + Ảnh bên dưới rồi thử lại.";
    }
    return null;
  };

  return (
    <div className={s.page} {...drop.handlers}>
      {/* Compact single-row mobile switcher (<1024px) */}
      <div className={s.mobileBar}>
        <Segmented<MobileTab>
          label="Khu vực làm việc"
          value={mobileTab}
          onChange={setMobileTab}
          options={[
            { value: "chat", label: "Chat" },
            { value: "preview", label: primaryOutput ? "Xem trước" : "Khung ảnh" },
          ]}
        />
        <div className={s.mobileBarActions}>
          <IconButton label="Mở Prompt Hub" small onClick={() => setPromptHubOpen(true)}>
            <BookOpen size={15} aria-hidden="true" />
          </IconButton>
          <IconButton label="Tạo phiên mới" small onClick={startNewThread}>
            <Plus size={15} aria-hidden="true" />
          </IconButton>
          <IconButton label="Tạo video từ ảnh" small onClick={() => void handleSendToVideo()}>
            <Clapperboard size={15} aria-hidden="true" />
          </IconButton>
        </div>
      </div>

      {/* Left Pane: AI Image Chatbot Thread & Pinned Composer */}
      <section className={cx(s.chatPane, mobileTab !== "chat" && s.paneHiddenMobile)} aria-label="Cuộc trò chuyện tạo ảnh">
        <header className={s.chatHeader}>
          <button
            ref={threadPop.anchor}
            type="button"
            className={cx(s.threadBtn, threadPop.open && s.threadBtnOpen)}
            aria-haspopup="dialog"
            aria-expanded={threadPop.open}
            onClick={threadPop.toggle}
          >
            <MessagesSquare size={13} aria-hidden="true" />
            <span className={s.threadTitle}>{currentThread ? currentThread.title : "Phiên mới"}</span>
            {currentThread && <span className={s.threadMeta}>{currentThread.runs.length} lượt</span>}
            <ChevronDown size={13} className={s.threadChevron} aria-hidden="true" />
          </button>

          <Popover anchor={threadPop.anchor} open={threadPop.open} onClose={threadPop.close} placement="bottom-start" title="Phiên tạo ảnh" width={316}>
            <div className={s.threadList}>
              <button type="button" className={s.threadItemNew} onClick={startNewThread}>
                <Plus size={14} aria-hidden="true" />
                <span>Tạo phiên mới</span>
              </button>
              {threads.length === 0 ? (
                <div className={s.threadEmpty}>Chưa có lịch sử nào.</div>
              ) : (
                threads.map((t) => {
                  const isCurrent = currentThread?.id === t.id;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      className={cx(s.threadItem, isCurrent && s.threadItemActive)}
                      onClick={() => selectThread(t.id)}
                    >
                      <div className={s.threadThumb}>
                        {t.cover ? <img src={t.cover} alt="" /> : <ImagePlus size={14} aria-hidden="true" />}
                      </div>
                      <div className={s.threadItemBody}>
                        <strong>{t.title}</strong>
                        <small>
                          {t.runs.length} lượt · {t.outputCount} ảnh · {timeAgo(t.updatedAt)}
                        </small>
                      </div>
                      {isCurrent && <Check size={14} className={s.threadCheck} aria-hidden="true" />}
                    </button>
                  );
                })
              )}
              <button
                type="button"
                className={s.threadHistoryLink}
                onClick={() => {
                  threadPop.close();
                  navigate("/activity");
                }}
              >
                <History size={13} aria-hidden="true" />
                <span>Lịch sử</span>
                <ArrowRight size={12} aria-hidden="true" />
              </button>
            </div>
          </Popover>

          <div className={s.chatHeadActions}>
            <Button
              size="sm"
              variant="ghost"
              className={s.hubBtn}
              icon={<BookOpen size={14} aria-hidden="true" />}
              onClick={() => setPromptHubOpen(true)}
            >
              Mẫu
            </Button>
            <Button size="sm" variant="ghost" className={s.newThreadBtn} icon={<Plus size={14} aria-hidden="true" />} onClick={startNewThread}>
              Mới
            </Button>
          </div>
        </header>

        {/* Scrollable Chat Messages */}
        <div ref={chatStreamRef} className={s.chatStream} role="log" aria-live="polite">
          {needsSetup && (
            <div className={s.setupBanner}>
              <span>Chưa cấu hình API tạo ảnh.</span>
              <Button size="sm" variant="primary" onClick={() => setProviderModalOpen(true)}>
                Cấu hình API…
              </Button>
            </div>
          )}

          {!currentThread ? (
            <div className={s.chatEmpty}>
              <h1 className={s.chatEmptyTitle}>Bạn muốn tạo ảnh gì?</h1>
              <p className={s.chatEmptySub}>Tạo ảnh mới hoặc chat tiếp để sửa từng chi tiết trên ảnh đã tạo.</p>
              <div className={s.starterList}>
                {EXAMPLES.map((ex) => (
                  <button
                    key={ex.label}
                    type="button"
                    className={s.starterCard}
                    onClick={() => {
                      setPrompt(ex.prompt);
                      setSettings((st) => ex.apply(st));
                      window.setTimeout(focusComposer, 20);
                    }}
                  >
                    <ex.icon size={15} className={s.starterIcon} aria-hidden="true" />
                    <div className={s.starterText}>
                      <strong>{ex.label}</strong>
                      <span>{ex.prompt}</span>
                    </div>
                  </button>
                ))}
              </div>
              <Button
                size="sm"
                variant="secondary"
                icon={<BookOpen size={14} aria-hidden="true" />}
                onClick={() => setPromptHubOpen(true)}
              >
                Khám phá kho mẫu
              </Button>
            </div>
          ) : (
            currentThread.runs.map((run) => {
              const detail = details[run.id];
              const inputs = runInputs(detail);
              const fullText = generateData(detail)?.prompt || run.userMessage || run.name;
              const isExpanded = Boolean(expandedPrompts[run.id]);
              const long = isLongPrompt(fullText);
              const entriesInRun = threadEntries.filter((e) => e.runId === run.id);
              const hint = run.status === "failed" ? missingRefHint(run) : null;
              const isEditTurn = Boolean(run.editFromAssetId);

              return (
                <article key={run.id} className={s.turn}>
                  {/* User Message Bubble */}
                  <div className={s.msgUser}>
                    {(isEditTurn || inputs.length > 0) && (
                      <div className={s.msgMetaRow}>
                        {isEditTurn && (
                          <span className={s.editTag}>
                            <CornerUpLeft size={11} aria-hidden="true" /> Sửa ảnh
                          </span>
                        )}
                        {inputs.slice(0, 4).map((inp, idx) => (
                          <img key={`${inp.id}-${idx}`} src={inp.thumb} alt={inp.name} className={s.msgInputThumb} />
                        ))}
                      </div>
                    )}
                    <p className={cx(s.msgText, long && !isExpanded && s.msgTextClamped)}>{fullText}</p>
                    <div className={s.msgFooterRow}>
                      {long ? (
                        <button
                          type="button"
                          className={s.expandBtn}
                          onClick={() => setExpandedPrompts((prev) => ({ ...prev, [run.id]: !prev[run.id] }))}
                        >
                          {isExpanded ? <ChevronUp size={12} aria-hidden="true" /> : <ChevronDown size={12} aria-hidden="true" />}
                          {isExpanded ? "Thu gọn" : "Xem thêm"}
                        </button>
                      ) : (
                        <span />
                      )}
                      <button
                        type="button"
                        className={s.saveTplBtn}
                        aria-label="Lưu prompt vào Prompt Hub"
                        onClick={() => void savePromptToHub(fullText)}
                      >
                        <BookmarkPlus size={11} aria-hidden="true" /> Lưu mẫu
                      </button>
                    </div>
                  </div>

                  {/* Studio Reply */}
                  <div className={s.msgReply}>
                    {isActive(run.status) && (
                      <div className={s.replyPending} role="status">
                        <Spinner size={14} />
                        <span>{run.status === "queued" ? "Đang xếp hàng…" : `Đang vẽ ${Math.round(Math.max(4, run.progress * 100))}%`}</span>
                        <button type="button" className={s.replyCancel} onClick={() => void cancel(run.id)}>
                          <Square size={10} aria-hidden="true" /> Hủy
                        </button>
                      </div>
                    )}

                    {run.status === "failed" && (
                      <div className={s.replyError} role="alert">
                        <div className={s.replyErrorHead}>
                          <AlertCircle size={14} className={s.errorIcon} aria-hidden="true" />
                          <strong>Tạo ảnh lỗi</strong>
                        </div>
                        <p className={s.replyErrorText}>{run.error || "API tạo ảnh gặp lỗi. Mở Nhật ký để xem chi tiết."}</p>
                        {hint && <p className={s.replyErrorHint}>{hint}</p>}
                        <div className={s.replyErrorActions}>
                          <Button size="sm" variant="secondary" icon={<RotateCcw size={12} aria-hidden="true" />} onClick={() => void retryFailedRun(run.id)}>
                            Thử lại
                          </Button>
                          <Button size="sm" variant="ghost" icon={<Pencil size={12} aria-hidden="true" />} onClick={() => void reuseRunPrompt(detail, run.userMessage || run.name)}>
                            Sửa prompt
                          </Button>
                          <Button size="sm" variant="ghost" icon={<FileText size={12} aria-hidden="true" />} onClick={() => navigate(`/runs/${run.id}`)}>
                            Nhật ký
                          </Button>
                        </div>
                      </div>
                    )}

                    {entriesInRun.length > 0 && (
                      <div className={cx(s.replyGrid, entriesInRun.length > 1 && s.replyGridMulti)}>
                        {entriesInRun.map((entry) => {
                          const isSelected = activeEntry?.output.id === entry.output.id;
                          const isLocked = activeEditTarget?.output.id === entry.output.id;
                          return (
                            <div key={entry.output.id} className={cx(s.replyCard, isSelected && s.replyCardActive)}>
                              <button
                                type="button"
                                className={s.replyImgBtn}
                                aria-label={`Xem Ảnh #${entry.version}`}
                                onClick={() => {
                                  setSelectedRunId(entry.runId);
                                  const idxInRun = entriesInRun.findIndex((x) => x.output.id === entry.output.id);
                                  setSlideIdx(Math.max(0, idxInRun));
                                  setMobileTab("preview");
                                }}
                              >
                                <img src={entry.output.thumb} alt={entry.output.name} loading="lazy" />
                                <span className={s.versionBadge}>#{entry.version}</span>
                              </button>
                              <div className={s.replyCardFoot}>
                                <button
                                  type="button"
                                  className={cx(s.cardAction, isLocked && s.cardActionOn)}
                                  onClick={() => lockEditTarget(entry)}
                                >
                                  {isLocked ? <Check size={12} aria-hidden="true" /> : <Pencil size={12} aria-hidden="true" />}
                                  <span>{isLocked ? "Đang sửa" : "Sửa tiếp"}</span>
                                </button>
                                <button
                                  type="button"
                                  className={s.cardIconAction}
                                  aria-label={`Khoanh vùng lỗi Ảnh #${entry.version}`}
                                  title="Khoanh lỗi trên ảnh"
                                  onClick={() => {
                                    lockEditTarget(entry);
                                    void openMarkEditor(entry.output);
                                  }}
                                >
                                  <Brush size={12} aria-hidden="true" />
                                </button>
                                <button
                                  type="button"
                                  className={s.cardIconAction}
                                  aria-label={`Tải Ảnh #${entry.version}`}
                                  title="Tải xuống"
                                  onClick={() => downloadFile(entry.output.url, entry.output.name)}
                                >
                                  <Download size={12} aria-hidden="true" />
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {run.status === "canceled" && <div className={s.replyMuted}>Đã hủy lượt này.</div>}
                  </div>
                </article>
              );
            })
          )}
        </div>

        {/* Pinned Bottom Chatbot Composer */}
        <div ref={composerWrapRef} className={s.chatComposer} role="region" aria-label="Ô nhập lệnh tạo hoặc sửa ảnh">
          {activeEditTarget && currentThread && (
            <div className={s.editTargetBar}>
              <img src={activeMarked?.thumb || activeEditTarget.output.thumb} alt="" className={s.editTargetThumb} />
              <div className={s.editTargetText}>
                <strong>Đang sửa Ảnh #{activeEditTarget.version}</strong>
                {activeMarked && <span className={s.markedBadge}>Đã khoanh lỗi</span>}
              </div>
              <button
                type="button"
                className={cx(s.markBtn, smartEdit && s.markBtnOn)}
                aria-pressed={smartEdit}
                title="Dùng AI phân tích vùng giữ nguyên & vùng cần sửa trước khi vẽ (pe_i2i)"
                onClick={() => setSmartEdit((v) => !v)}
              >
                <Sparkles size={12} aria-hidden="true" />
                <span>AI</span>
              </button>
              <button
                type="button"
                className={s.markBtn}
                aria-label="Khoanh vùng cần sửa"
                title="Khoanh vùng cần sửa"
                onClick={() => void openMarkEditor(activeEditTarget.output)}
              >
                <Brush size={13} aria-hidden="true" />
                <span>Khoanh</span>
              </button>
              <IconButton
                label="Bỏ chọn ảnh đang sửa"
                small
                onClick={() => {
                  setPinnedEdit(null);
                  setMarkedEdit(null);
                  setEditCustomAspect(null);
                  setDismissedEditThreadId(currentThread.id);
                }}
              >
                <X size={13} aria-hidden="true" />
              </IconButton>
            </div>
          )}

          {activeEditTarget && !prompt.trim() && (
            <div className={s.quickEditRow} aria-label="Gợi ý sửa nhanh">
              {QUICK_EDITS.map((item) => (
                <button
                  key={item.label}
                  type="button"
                  className={s.quickChip}
                  onClick={() => {
                    setPrompt(item.text);
                    window.setTimeout(focusComposer, 20);
                  }}
                >
                  <item.icon size={11} aria-hidden="true" />
                  <span>{item.label}</span>
                </button>
              ))}
            </div>
          )}

          {(hasImages || drop.busy) && (
            <div className={s.dockRefs}>
              <ImageStrip assets={images} onChange={changeImages} uploading={drop.busy} onAddFiles={(files) => drop.accept(files)} />
            </div>
          )}

          <div className={s.composerInputBox}>
            <PromptBox
              value={prompt}
              onChange={setPrompt}
              placeholder={
                activeEditTarget
                  ? "Mô tả điều cần sửa trên ảnh này… (Enter để gửi)"
                  : hasImages
                    ? "Mô tả ảnh cần tạo từ ảnh tham chiếu… (Enter để gửi)"
                    : "Mô tả hình ảnh muốn tạo… (Enter để gửi)"
              }
              onSubmit={generate}
              submitOnEnter
              readOnly={improving}
              minHeight={42}
            />
          </div>

          <div className={s.dockBar}>
            <div className={s.dockTools}>
              <button
                type="button"
                className={s.toolIconBtn}
                aria-label="Thêm ảnh tham chiếu"
                title="Thêm ảnh tham chiếu"
                onClick={() => fileInput.current?.click()}
              >
                <ImagePlus size={14} aria-hidden="true" />
              </button>
              <AspectPopoverButton<Aspect>
                value={effectiveAspect}
                options={IMAGE_ASPECT_META}
                allowAuto
                hasImages={hasAnyRef}
                placement="top-start"
                onChange={(aspect) => {
                  if (activeEditTarget) setEditCustomAspect(aspect);
                  else setSettings((st) => ({ ...st, aspect }));
                }}
              />
              <QualitySizePopoverButton
                size={settings.size}
                quality={settings.quality}
                compact
                placement="top-start"
                onSizeChange={(size) => setSettings((st) => ({ ...st, size }))}
                onQualityChange={(quality) => setSettings((st) => ({ ...st, quality }))}
              />
              <CountPopoverButton
                value={settings.count}
                placement="top-start"
                onChange={(count) => setSettings((st) => ({ ...st, count }))}
              />
              <CreateAdvancedPopoverButton
                avoid={settings.avoid}
                folder={folder}
                placement="top-end"
                onAvoidChange={(avoid) => setSettings((st) => ({ ...st, avoid }))}
                onFolderChange={setFolder}
              />
              <button
                type="button"
                className={cx(s.toolIconBtn, improving && s.toolIconBusy)}
                disabled={!prompt.trim() && !improving}
                aria-label={improving ? "Dừng tối ưu prompt" : "Tối ưu prompt bằng AI"}
                title={improving ? "Dừng tối ưu" : "Tối ưu prompt bằng AI"}
                onClick={() => void improvePrompt()}
              >
                {improving ? <Spinner size={13} /> : <Sparkles size={14} aria-hidden="true" />}
              </button>
            </div>

            <Button
              variant="primary"
              size="sm"
              className={s.generateBtn}
              icon={activeEditTarget ? <Wand2 size={13} aria-hidden="true" /> : <Sparkles size={13} aria-hidden="true" />}
              onClick={() => void generate()}
              loading={submitting}
              disabled={!canGenerate}
            >
              {activeEditTarget ? "Sửa" : "Tạo"}
            </Button>
          </div>
        </div>
      </section>

      {/* Right Pane: Expansive Preview Stage */}
      <section className={cx(s.stagePane, mobileTab !== "preview" && s.paneHiddenMobile)} aria-label="Xem trước tác phẩm">
        <header className={s.stageHeader}>
          <div className={s.topLeft}>
            <Segmented<CanvasView>
              label="Chế độ xem"
              value={canvasView}
              onChange={setCanvasView}
              options={[
                { value: "canvas", label: "Ảnh", icon: <ImageIcon size={13} aria-hidden="true" /> },
                { value: "iphone", label: "iPhone", icon: <Smartphone size={13} aria-hidden="true" /> },
                { value: "web", label: "Web", icon: <Monitor size={13} aria-hidden="true" /> },
              ]}
            />
            {showSocialControls && (
              <>
                <Segmented<SocialPlatform>
                  label="Nền tảng"
                  value={platform}
                  onChange={setPlatform}
                  options={[
                    { value: "facebook", label: "FB", title: "Facebook", icon: <FacebookIcon size={13} /> },
                    { value: "instagram", label: "IG", title: "Instagram", icon: <InstagramIcon size={13} /> },
                    { value: "threads", label: "Threads", title: "Threads", icon: <ThreadsIcon size={13} /> },
                  ]}
                />
                <Chip
                  selected={simulateCrop}
                  aria-pressed={simulateCrop}
                  icon={<Crop size={13} aria-hidden="true" />}
                  onClick={() => setSimulateCrop((v) => !v)}
                  title="Mô phỏng cắt bảng tin FB 4:5 · IG/Threads 3:4"
                >
                  Cắt Feed
                </Chip>
              </>
            )}
          </div>

          <div className={s.topRight}>
            {canvasView === "canvas" && activeCompareUrl && primaryOutput && (
              <Button
                size="sm"
                variant={compareMode ? "secondary" : "ghost"}
                icon={<Columns2 size={14} aria-hidden="true" />}
                onClick={() => setCompareMode((v) => !v)}
              >
                So sánh
              </Button>
            )}
            {primaryOutput && (
              <>
                <IconButton label="Phóng to ảnh" small onClick={() => setOpenPath(primaryOutput.path)}>
                  <Maximize2 size={15} aria-hidden="true" />
                </IconButton>
                <IconButton label="Tải xuống ảnh" small onClick={() => downloadFile(primaryOutput.url, primaryOutput.name)}>
                  <Download size={15} aria-hidden="true" />
                </IconButton>
              </>
            )}
            <Button
              size="sm"
              variant={captionOpen ? "secondary" : "ghost"}
              icon={<MessageSquareText size={14} aria-hidden="true" />}
              title="Caption mạng xã hội"
              onClick={() => setCaptionOpen((v) => !v)}
            >
              Caption
            </Button>
            <Button
              size="sm"
              variant="secondary"
              icon={<Clapperboard size={14} aria-hidden="true" />}
              title="Gửi sang Video Studio"
              onClick={() => void handleSendToVideo()}
            >
              Video
            </Button>
          </div>
        </header>

        <div className={s.stageArea}>
          {activeRun && (
            <div className={s.livePill} role="status" aria-live="polite">
              <Spinner size={12} />
              <span>{activeRun.status === "queued" ? "Đang xếp hàng…" : `Đang tạo ${Math.round(Math.max(4, activeRun.progress * 100))}%`}</span>
            </div>
          )}

          <div className={cx(s.stageCanvas, captionOpen && s.stageWithDrawer)}>
            {canvasView === "canvas" ? (
              activeCanvasItem ? (
                compareMode && activeCompareUrl && primaryOutput ? (
                  <div className={s.compareGrid}>
                    <figure className={s.compareCard}>
                      <figcaption className={s.compareLabel}>Trước</figcaption>
                      <img src={activeCompareUrl} alt="Ảnh trước khi sửa" className={s.compareImg} />
                    </figure>
                    <figure className={s.compareCard}>
                      <figcaption className={s.compareLabel}>Sau #{activeEntry?.version}</figcaption>
                      <img
                        src={primaryOutput.url}
                        alt={primaryOutput.name}
                        className={s.compareImg}
                        onClick={() => setOpenPath(primaryOutput.path)}
                      />
                    </figure>
                  </div>
                ) : (
                  <div className={s.artworkFrame}>
                    <img
                      src={activeCanvasItem.url}
                      alt={activeCanvasItem.alt || "Tác phẩm"}
                      className={s.artworkImg}
                      onClick={() => primaryOutput && setOpenPath(primaryOutput.path)}
                    />
                    {selectedRunOutputs.length > 1 && (
                      <>
                        <button
                          type="button"
                          className={cx(s.carouselNav, s.carouselPrev)}
                          aria-label="Ảnh trước"
                          onClick={() => setSlideIdx((i) => (i - 1 + selectedRunOutputs.length) % selectedRunOutputs.length)}
                        >
                          <ChevronLeft size={18} aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          className={cx(s.carouselNav, s.carouselNext)}
                          aria-label="Ảnh tiếp theo"
                          onClick={() => setSlideIdx((i) => (i + 1) % selectedRunOutputs.length)}
                        >
                          <ChevronRight size={18} aria-hidden="true" />
                        </button>
                      </>
                    )}
                    {primaryOutput && activeEntry && (
                      <div className={s.artworkActions}>
                        <button type="button" className={s.artPill} onClick={() => lockEditTarget(activeEntry)}>
                          <Pencil size={13} aria-hidden="true" /> Sửa
                        </button>
                        <button
                          type="button"
                          className={s.artPill}
                          onClick={() => {
                            lockEditTarget(activeEntry);
                            void openMarkEditor(primaryOutput);
                          }}
                        >
                          <Brush size={13} aria-hidden="true" /> Khoanh
                        </button>
                        <button type="button" className={s.artPill} onClick={() => void handleSendToVideo(primaryOutput)}>
                          <Clapperboard size={13} aria-hidden="true" /> Video
                        </button>
                        <button type="button" className={s.artPill} aria-label="Xóa ảnh" title="Xóa ảnh" onClick={() => void trash(primaryOutput.path)}>
                          <Trash2 size={13} aria-hidden="true" />
                        </button>
                      </div>
                    )}
                  </div>
                )
              ) : (
                <div className={s.emptyStage}>
                  <ImagePlus size={28} className={s.emptyStageIcon} aria-hidden="true" />
                  <strong>Khung xem trước trống</strong>
                  <p>Gửi yêu cầu ở khung chat bên trái hoặc kéo thả ảnh sản phẩm vào đây.</p>
                </div>
              )
            ) : (
              <IPhoneSimulator
                mode="social"
                platform={platform}
                viewMode={canvasView}
                aspect={previewAspect}
                simulateFeedCrop={simulateCrop}
                images={previewItems}
                caption={caption || currentThread?.title || prompt}
                emptyText="Thêm ảnh tham chiếu hoặc bấm Tạo để xem trước trên bảng tin."
                onOpenLightbox={(idx) => {
                  const target = selectedRunOutputs[idx];
                  if (target) setOpenPath(target.output.path);
                }}
              />
            )}
          </div>

          {/* Collapsible Right Social Caption Studio Pro Drawer */}
          {captionOpen && (
            <aside className={s.captionDrawer} aria-label="Caption bài đăng mạng xã hội">
              <div className={s.drawerHead}>
                <strong className={s.drawerTitleRow}>
                  <MessageSquareText size={14} aria-hidden="true" />
                  <span>Caption</span>
                </strong>
                <div className={s.drawerHeadActions}>
                  <IconButton
                    label="Xem trước trên iPhone"
                    small
                    title="Xem live trên iPhone Simulator"
                    onClick={() => setCanvasView("iphone")}
                  >
                    <Smartphone size={14} aria-hidden="true" />
                  </IconButton>
                  <IconButton label="Sao chép caption" small disabled={!caption.trim()} onClick={() => void copyCaptionText()}>
                    {copiedCaption ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
                  </IconButton>
                  <IconButton label="Đóng bảng caption" small onClick={() => setCaptionOpen(false)}>
                    <X size={15} aria-hidden="true" />
                  </IconButton>
                </div>
              </div>

              <Segmented<SocialPlatform>
                label="Nền tảng viết caption"
                value={platform}
                onChange={setPlatform}
                options={[
                  { value: "facebook", label: "FB", title: "Facebook", icon: <FacebookIcon size={13} /> },
                  { value: "instagram", label: "IG", title: "Instagram", icon: <InstagramIcon size={13} /> },
                  { value: "threads", label: "Threads", title: "Threads", icon: <ThreadsIcon size={13} /> },
                ]}
              />

              <div className={s.drawerGroup}>
                <span className={s.drawerLabel}>Giọng điệu</span>
                <div className={s.toneRow}>
                  {CAPTION_TONES.map((t) => (
                    <button
                      key={t.value}
                      type="button"
                      className={cx(s.tonePill, captionTone === t.value && s.tonePillOn)}
                      onClick={() => setCaptionTone(t.value)}
                    >
                      <t.icon size={11} aria-hidden="true" />
                      <span>{t.value}</span>
                    </button>
                  ))}
                </div>
              </div>

              <div className={s.drawerGroup}>
                <span className={s.drawerLabel}>Độ dài</span>
                <Segmented<SocialCopyLength>
                  label="Độ dài caption"
                  value={captionLength}
                  onChange={setCaptionLength}
                  options={[
                    { value: "short", label: "Ngắn" },
                    { value: "medium", label: "Vừa" },
                    { value: "long", label: "Dài" },
                  ]}
                />
              </div>

              <label className={s.drawerGroup}>
                <span className={s.drawerLabel}>Góc nhấn / Ưu đãi / CTA (tùy chọn)</span>
                <input
                  className={cx(inputClass, s.drawerInput)}
                  placeholder="Vd: Giảm 20% hôm nay, inbox tư vấn…"
                  value={captionGoal}
                  onChange={(e) => setCaptionGoal(e.target.value)}
                />
              </label>

              {captionVariants.length > 1 && (
                <div className={s.variantRow} role="group" aria-label="Chọn phương án caption">
                  {captionVariants.map((text, idx) => (
                    <button
                      key={`${idx}-${text.slice(0, 12)}`}
                      type="button"
                      title={`Phương án ${String.fromCharCode(65 + idx)}`}
                      className={cx(s.variantBtn, activeVariantIdx === idx && s.variantBtnOn)}
                      onClick={() => {
                        setActiveVariantIdx(idx);
                        setCaption(text);
                      }}
                    >
                      {String.fromCharCode(65 + idx)}
                    </button>
                  ))}
                </div>
              )}

              <textarea
                className={cx(textareaClass, s.drawerArea)}
                rows={6}
                aria-label="Nội dung caption bài đăng"
                placeholder="Viết hoặc bấm 3 mẫu để AI viết caption phù hợp nền tảng…"
                value={caption}
                onChange={(e) => {
                  const val = e.target.value;
                  setCaption(val);
                  if (captionVariants.length) {
                    setCaptionVariants((prev) => prev.map((v, i) => (i === activeVariantIdx ? val : v)));
                  }
                }}
              />

              <div className={s.drawerFooterRow}>
                <Button
                  size="sm"
                  variant="primary"
                  loading={captionBusy}
                  icon={<Sparkles size={13} aria-hidden="true" />}
                  onClick={() => void optimizeCaption(3)}
                >
                  {captionBusy ? "Đang viết…" : "3 mẫu"}
                </Button>
                <Button size="sm" variant="secondary" icon={<RotateCw size={13} aria-hidden="true" />} disabled={captionBusy} onClick={() => void optimizeCaption(1)}>
                  Viết lại
                </Button>
              </div>
            </aside>
          )}
        </div>
      </section>

      <input
        ref={fileInput}
        type="file"
        accept="image/*"
        multiple
        hidden
        onChange={(e) => {
          if (e.target.files?.length) void drop.accept(e.target.files);
          e.target.value = "";
        }}
      />

      {drop.dragging && (
        <div className={s.dropOverlay}>
          <div className={s.dropMessage}>
            <ImagePlus size={24} aria-hidden="true" />
            <strong>Thả ảnh vào đây để thêm</strong>
            <span>Tối đa {MAX_IMAGES} ảnh tham chiếu theo thứ tự</span>
          </div>
        </div>
      )}

      <PromptHubModal
        open={promptHubOpen}
        onClose={() => setPromptHubOpen(false)}
        attachedImages={images}
        onApplyPrompt={(nextPrompt, nextAspect) => {
          setPrompt(nextPrompt);
          if (nextAspect) {
            if (activeEditTarget) setEditCustomAspect(nextAspect);
            else setSettings((st) => ({ ...st, aspect: nextAspect }));
          }
          setMobileTab("chat");
          window.setTimeout(focusComposer, 40);
        }}
        onSendToVideo={(nextPrompt, nextAspect) => {
          sendToVideo(images, nextPrompt, nextAspect ? toVideoAspect(nextAspect) : undefined);
          navigate("/video");
        }}
      />

      <MarkArea
        asset={markingAsset}
        onClose={() => setMarkingAsset(null)}
        onDone={(result) => {
          if (activeEditTarget) {
            setMarkedEdit({ sourceAssetId: activeEditTarget.output.id, asset: result });
            toast("Đã lưu vùng khoanh lỗi — mô tả điều cần sửa rồi gửi");
          }
          setMarkingAsset(null);
          window.setTimeout(focusComposer, 40);
        }}
      />

      <Lightbox
        items={threadEntries.map((e) => e.item)}
        index={openIndex >= 0 ? openIndex : null}
        onIndex={(i) => setOpenPath(i === null ? null : threadEntries[i]?.item.path ?? null)}
        actions={(item) => {
          const index = threadEntries.findIndex((e) => e.item.path === item.path);
          const entry = threadEntries[index];
          if (!entry) return null;
          return (
            <>
              <Button
                icon={<Pencil size={15} aria-hidden="true" />}
                onClick={() => {
                  setOpenPath(null);
                  lockEditTarget(entry);
                }}
              >
                Sửa ảnh này
              </Button>
              <Button
                icon={<Brush size={15} aria-hidden="true" />}
                onClick={() => {
                  setOpenPath(null);
                  lockEditTarget(entry);
                  void openMarkEditor(entry.output);
                }}
              >
                Khoanh lỗi
              </Button>
              <Button
                icon={<Clapperboard size={15} aria-hidden="true" />}
                onClick={() => {
                  setOpenPath(null);
                  void handleSendToVideo(entry.output);
                }}
              >
                Tạo video
              </Button>
              {activeRunDetail && entry.runId === activeRunDetail.id && (
                <Button
                  icon={<Copy size={15} aria-hidden="true" />}
                  onClick={() => {
                    setOpenPath(null);
                    void reuseRunPrompt(activeRunDetail, entry.run.userMessage);
                  }}
                >
                  Dùng lại prompt
                </Button>
              )}
              <Button icon={<Trash2 size={15} aria-hidden="true" />} onClick={() => void trashFromLightbox(index)}>
                Xóa
              </Button>
            </>
          );
        }}
      />
    </div>
  );
}
