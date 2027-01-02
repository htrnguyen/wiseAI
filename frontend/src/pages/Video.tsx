import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import { useParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  ArrowLeftRight,
  ArrowRight,
  ArrowUp,
  BookOpen,
  Camera,
  Check,
  ChevronDown,
  Clapperboard,
  Compass,
  Copy,
  Download,
  FastForward,
  Film,
  FolderKanban,
  Hand,
  ImagePlus,
  Layers,
  LayoutGrid,
  Maximize2,
  Minimize2,
  MoveHorizontal,
  Orbit,
  Pause,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Settings2,
  SkipBack,
  SkipForward,
  SlidersHorizontal,
  Smartphone,
  Sparkles,
  Square,
  Star,
  Trash2,
  Type,
  Upload,
  Video as VideoIcon,
  Wand2,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import {
  api,
  type Asset,
  type VideoAspect,
  type VideoCameraMotion,
  type VideoJob,
  type VideoMode,
  type VideoProject,
} from "../lib/api";
import { useLive, useVideoJobsLive } from "../lib/events";
import { takeVideoHandoff, useVideoHandoff } from "../lib/handoff";
import { uploadImages } from "../components/composer/ImageStrip";
import { FolderPicker } from "../components/folders/FolderPicker";
import { IPhoneSimulator, type ReelPlatform } from "../components/preview/IPhoneSimulator";
import { PromptHubModal } from "../components/studio/PromptHubModal";
import { AspectPopoverButton, VIDEO_ASPECT_META } from "../components/studio/StudioControls";
import {
  Button,
  Chip,
  IconButton,
  Modal,
  Popover,
  Segmented,
  Spinner,
  Switch,
  cx,
  inputClass,
  toast,
  usePopover,
} from "../components/ui";
import s from "./Video.module.css";

type StudioView = "clips" | "scenebuilder";
type StageMode = "cinema" | "iphone";

const DURATIONS = [5, 8, 10] as const;
const VIDEO_PROMPT_SOFT_LIMIT = 3800;

const MODE_LABEL: Record<VideoMode, string> = {
  text: "Văn bản",
  frames: "Ảnh đầu–cuối",
  ingredients: "Ảnh tham chiếu",
};

const PLATFORM_LABEL: Record<ReelPlatform, string> = {
  tiktok: "TikTok",
  reels: "Reels",
  shorts: "Shorts",
};

const CAMERA_OPTIONS: {
  value: VideoCameraMotion;
  label: string;
  icon: typeof VideoIcon;
}[] = [
  { value: "", label: "Tự động", icon: VideoIcon },
  { value: "static", label: "Giữ cố định", icon: Square },
  { value: "dolly_in", label: "Tiến lại gần", icon: ZoomIn },
  { value: "dolly_out", label: "Lùi ra xa", icon: ZoomOut },
  { value: "pan_left", label: "Quay sang trái", icon: ArrowLeft },
  { value: "pan_right", label: "Quay sang phải", icon: ArrowRight },
  { value: "tilt_up", label: "Ngẩng lên trên", icon: ArrowUp },
  { value: "orbit", label: "Xoay quanh", icon: Orbit },
  { value: "tracking", label: "Đi theo chủ thể", icon: MoveHorizontal },
  { value: "handheld", label: "Quay cầm tay", icon: Hand },
];

const STARTER_PROMPTS: { label: string; prompt: string; ratio: VideoAspect; camera: VideoCameraMotion }[] = [
  {
    label: "Sản phẩm bàn đá",
    prompt: "Cận cảnh chai serum thủy tinh đặt trên mặt đá travertine đón nắng sớm, giọt nước li ti lăn chậm, ánh sáng mềm phản chiếu vàng ấm.",
    ratio: "9:16",
    camera: "dolly_in",
  },
  {
    label: "Phố mưa neon",
    prompt: "Người mẫu bước chậm qua con hẻm Sài Gòn sau cơn mưa đêm, mặt đường ướt phản chiếu đèn bảng hiệu ấm, hơi sương mỏng bay nhẹ.",
    ratio: "16:9",
    camera: "tracking",
  },
  {
    label: "Cà phê rót đá",
    prompt: "Góc macro rót espresso nóng vào ly thủy tinh đầy đá viên, lớp crema xoáy chậm nổi bật trên nền gỗ tối giản, âm thanh rót cà phê êm dịu.",
    ratio: "9:16",
    camera: "static",
  },
];

function cameraLabel(motion: VideoCameraMotion): string {
  return CAMERA_OPTIONS.find((c) => c.value === motion)?.label ?? "Tự động";
}

function cameraIcon(motion: VideoCameraMotion) {
  return CAMERA_OPTIONS.find((c) => c.value === motion)?.icon ?? Compass;
}

function supportsHoverPreview(): boolean {
  if (typeof window === "undefined") return false;
  return (
    window.matchMedia("(hover: hover) and (pointer: fine)").matches &&
    !window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

function upsertJob(list: VideoJob[], next: VideoJob): VideoJob[] {
  const idx = list.findIndex((j) => j.id === next.id);
  if (idx === -1) return [next, ...list];
  const copy = list.slice();
  copy[idx] = next;
  return copy;
}

function toVideoAspectSafe(raw?: string | null): VideoAspect {
  if (raw === "9:16" || raw === "3:4" || raw === "4:5" || raw === "1:1" || raw === "4:3" || raw === "16:9") {
    return raw;
  }
  return "9:16";
}

interface FramePickerProps {
  label: string;
  asset: Asset | null;
  savedFrames: Asset[];
  indexBadge?: number;
  onSelect: (asset: Asset) => void;
  onClear: () => void;
  onUploadFile: (files: FileList | null) => Promise<Asset | null>;
}

function FrameSlotButton({
  label,
  asset,
  savedFrames,
  indexBadge,
  onSelect,
  onClear,
  onUploadFile,
}: FramePickerProps) {
  const pop = usePopover();
  const inputRef = useRef<HTMLInputElement>(null);

  return (
    <div className={s.slotWrap}>
      <button
        ref={pop.anchor}
        type="button"
        className={cx(s.slotBtn, !!asset && s.slotBtnFilled)}
        aria-haspopup="dialog"
        aria-expanded={pop.open}
        aria-label={asset ? `${label}: đã chọn ảnh` : label}
        title={label}
        onClick={pop.toggle}
      >
        {asset ? (
          <img src={asset.thumb} alt="" className={s.slotThumb} />
        ) : (
          <span className={s.slotEmptyIcon} aria-hidden="true">
            <ImagePlus size={15} />
          </span>
        )}
        {indexBadge !== undefined && asset && (
          <span className={s.slotIndex} aria-hidden="true">
            {indexBadge}
          </span>
        )}
        <span>{label}</span>
      </button>
      {asset && (
        <button
          type="button"
          className={s.slotClear}
          aria-label={`Xóa ${label}`}
          title={`Xóa ${label}`}
          onClick={(e) => {
            e.stopPropagation();
            onClear();
          }}
        >
          <X size={11} aria-hidden="true" />
        </button>
      )}
      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement="top-start" width={256}>
        <div className={s.pickerPop}>
          <Button
            size="sm"
            variant="secondary"
            icon={<Upload size={14} aria-hidden="true" />}
            onClick={() => inputRef.current?.click()}
          >
            Tải ảnh từ máy
          </Button>
          {savedFrames.length > 0 ? (
            <>
              <span className={s.popLabel}>Ảnh đã lưu gần đây</span>
              <div className={s.pickerGrid}>
                {savedFrames.map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    className={s.pickerThumbBtn}
                    aria-label={f.name ? `Chọn ${f.name}` : "Chọn ảnh đã lưu"}
                    onClick={() => {
                      onSelect(f);
                      pop.close();
                    }}
                  >
                    <img src={f.thumb} alt="" className={s.pickerThumb} />
                  </button>
                ))}
              </div>
            </>
          ) : (
            <span className={s.sceneMetaMuted}>
              Chưa có ảnh nào. Bấm &ldquo;Lấy ảnh cuối&rdquo; trên video đã tạo hoặc tải ảnh từ máy.
            </span>
          )}
        </div>
      </Popover>
      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        className={s.srOnly}
        onChange={async (e) => {
          const picked = await onUploadFile(e.target.files);
          e.target.value = "";
          if (picked) {
            onSelect(picked);
            pop.close();
          }
        }}
      />
    </div>
  );
}

function TakeCard({
  job,
  selected,
  sceneIndex,
  onSelect,
  onToggleTimeline,
  onExtend,
  onToggleFavorite,
  onReuse,
  onPoll,
  onCancel,
}: {
  job: VideoJob;
  selected: boolean;
  sceneIndex: number;
  onSelect: () => void;
  onToggleTimeline: () => void;
  onExtend: () => void;
  onToggleFavorite: () => void;
  onReuse: () => void;
  onPoll: () => void;
  onCancel: () => void;
}) {
  const [hovering, setHovering] = useState(false);
  const canHoverPlay = hovering && job.status === "done" && !!job.videoUrl && supportsHoverPreview();
  const active = job.status === "queued" || job.status === "running";
  const pct = Math.max(4, Math.min(100, Math.round((job.progress || 0) * 100)));
  const CamIcon = cameraIcon(job.cameraMotion);

  return (
    <article className={cx(s.takeCard, selected && s.takeCardSelected)}>
      <button
        type="button"
        className={s.takeMediaBtn}
        onClick={onSelect}
        onMouseEnter={() => setHovering(true)}
        onMouseLeave={() => setHovering(false)}
        aria-label={`Xem video: ${job.prompt.slice(0, 60) || job.id}`}
      >
        {canHoverPlay ? (
          <video
            src={job.videoUrl!}
            muted
            loop
            autoPlay
            playsInline
            className={s.takeMedia}
          />
        ) : job.thumbUrl ? (
          <img src={job.thumbUrl} alt="" className={s.takeMedia} loading="lazy" />
        ) : job.videoUrl ? (
          <video src={job.videoUrl} muted playsInline preload="metadata" className={s.takeMedia} />
        ) : null}

        <div className={s.takeOverlayTop}>
          <span className={s.takeBadgeDark}>
            {MODE_LABEL[job.mode] ?? "Văn bản"}
            {sceneIndex >= 0 ? ` · #${sceneIndex + 1}` : ""}
          </span>
          <span className={s.takeBadgeDark}>
            {job.ratio} · {job.duration}s
          </span>
        </div>

        {active && (
          <div className={s.takeOverlayCenter}>
            <Spinner size={18} />
            <span>{job.status === "queued" ? "Đang chờ…" : `Đang tạo ${pct}%`}</span>
            <div className={s.progressTrack}>
              <div className={s.progressFill} style={{ width: `${pct}%` }} />
            </div>
          </div>
        )}

        {(job.status === "failed" || job.status === "canceled") && (
          <div className={s.takeOverlayCenter}>
            <AlertCircle size={18} aria-hidden="true" />
            <span>{job.status === "canceled" ? "Đã hủy" : "Tạo thất bại"}</span>
          </div>
        )}
      </button>

      <div className={s.takeBody}>
        <p className={s.takePrompt} title={job.prompt}>
          {job.prompt || "Video chưa có mô tả"}
        </p>
        <div className={s.takeFooter}>
          <div className={s.stageBadges}>
            {job.cameraMotion && (
              <span className={s.badge}>
                <CamIcon size={11} aria-hidden="true" />
                {cameraLabel(job.cameraMotion)}
              </span>
            )}
          </div>
          <div className={s.takeActions}>
            {active ? (
              <>
                <IconButton small label="Kiểm tra tiến độ" onClick={onPoll}>
                  <RefreshCw size={14} aria-hidden="true" />
                </IconButton>
                <IconButton small label="Hủy tạo video" onClick={onCancel}>
                  <X size={14} aria-hidden="true" />
                </IconButton>
              </>
            ) : (
              <>
                {job.status === "done" && (
                  <>
                    <IconButton
                      small
                      active={sceneIndex >= 0}
                      label={sceneIndex >= 0 ? "Gỡ khỏi danh sách ghép" : "Thêm vào ghép cảnh"}
                      onClick={onToggleTimeline}
                    >
                      {sceneIndex >= 0 ? <Check size={14} aria-hidden="true" /> : <Plus size={14} aria-hidden="true" />}
                    </IconButton>
                    <IconButton small label="Nối cảnh tiếp từ ảnh cuối" onClick={onExtend}>
                      <FastForward size={14} aria-hidden="true" />
                    </IconButton>
                  </>
                )}
                <IconButton
                  small
                  active={job.favorite}
                  label={job.favorite ? "Bỏ yêu thích" : "Đánh dấu yêu thích"}
                  onClick={onToggleFavorite}
                >
                  <Star size={14} fill={job.favorite ? "currentColor" : "none"} aria-hidden="true" />
                </IconButton>
                <IconButton small label="Dùng lại mô tả" onClick={onReuse}>
                  <RotateCcw size={14} aria-hidden="true" />
                </IconButton>
              </>
            )}
          </div>
        </div>
      </div>
    </article>
  );
}

export function Video() {
  const { id: routeProjectId } = useParams<{ id?: string }>();
  const provider = useLive((st) => st.provider);
  const openProviderModal = useLive((st) => st.openProviderModal);
  const liveJobs = useVideoJobsLive();
  const handoffSeq = useVideoHandoff((st) => st.seq);

  const [projects, setProjects] = useState<VideoProject[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(routeProjectId ?? null);
  const [jobs, setJobs] = useState<VideoJob[]>([]);
  const [loading, setLoading] = useState(true);

  const [view, setView] = useState<StudioView>("clips");
  const [stageMode, setStageMode] = useState<StageMode>("cinema");
  const [reelPlatform, setReelPlatform] = useState<ReelPlatform>("tiktok");
  const [safeZone, setSafeZone] = useState(false);
  const [favoritesOnly, setFavoritesOnly] = useState(false);

  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [seqIndex, setSeqIndex] = useState(0);
  const [seqPlaying, setSeqPlaying] = useState(false);
  const seqVideoRef = useRef<HTMLVideoElement>(null);

  // Composer state
  const [mode, setMode] = useState<VideoMode>("text");
  const [prompt, setPrompt] = useState("");
  const [promptExpanded, setPromptExpanded] = useState(false);
  const [stagePromptExpanded, setStagePromptExpanded] = useState(false);
  const [copiedPrompt, setCopiedPrompt] = useState(false);
  const [ratio, setRatio] = useState<VideoAspect>("9:16");
  const [cameraMotion, setCameraMotion] = useState<VideoCameraMotion>("");
  const [duration, setDuration] = useState<number>(8);
  const [batch, setBatch] = useState<1 | 2>(1);
  const [modelOverride, setModelOverride] = useState("");
  const [folder, setFolder] = useState<string | null>(null);
  const [startFrame, setStartFrame] = useState<Asset | null>(null);
  const [endFrame, setEndFrame] = useState<Asset | null>(null);
  const [ingredients, setIngredients] = useState<Asset[]>([]);
  const [sourceJobId, setSourceJobId] = useState<string | null>(null);
  const [savedFrames, setSavedFrames] = useState<Asset[]>([]);

  const [generating, setGenerating] = useState(false);
  const [enhancing, setEnhancing] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [extractingId, setExtractingId] = useState<string | null>(null);
  const [promptHubOpen, setPromptHubOpen] = useState(false);

  // Project create / rename / delete modals
  const [newProjectName, setNewProjectName] = useState("");
  const [creatingProject, setCreatingProject] = useState(false);
  const [renameModalOpen, setRenameModalOpen] = useState(false);
  const [renameText, setRenameText] = useState("");
  const [deleteProjectOpen, setDeleteProjectOpen] = useState(false);
  const [deleteProjectVideos, setDeleteProjectVideos] = useState(false);
  const [deleteJobTarget, setDeleteJobTarget] = useState<VideoJob | null>(null);

  const workspaceRef = useRef<HTMLElement>(null);
  const promptRef = useRef<HTMLTextAreaElement>(null);

  useLayoutEffect(() => {
    const el = promptRef.current;
    if (!el) return;
    if (!prompt) {
      el.style.height = "";
      return;
    }
    el.style.height = "auto";
    const maxH = promptExpanded ? 300 : 168;
    el.style.height = `${Math.max(44, Math.min(el.scrollHeight, maxH))}px`;
  }, [prompt, promptExpanded, mode]);
  const projectPop = usePopover();
  const cameraPop = usePopover();
  const settingsPop = usePopover();
  const overlayPop = usePopover();
  const addClipPop = usePopover();

  const videoEndpoint = provider?.endpoints?.video;
  const videoConfigured = Boolean(videoEndpoint?.configured);

  const activeProject = useMemo(
    () => (activeProjectId ? projects.find((p) => p.id === activeProjectId) ?? null : null),
    [projects, activeProjectId],
  );

  // Merge SSE video_job updates
  useEffect(() => {
    const incoming = Object.values(liveJobs);
    if (!incoming.length) return;
    setJobs((prev) => {
      let next = prev;
      for (const job of incoming) {
        if (!activeProjectId || job.projectId === activeProjectId || prev.some((p) => p.id === job.id)) {
          next = upsertJob(next, job);
        }
      }
      return next.sort((a, b) => b.createdAt - a.createdAt);
    });
  }, [liveJobs, activeProjectId]);

  const loadData = useCallback(async (projectFilter: string | null) => {
    try {
      const [projList, jobList] = await Promise.all([
        api.videos.projects(),
        api.videos.list({ projectId: projectFilter ?? undefined, limit: 100 }),
      ]);
      setProjects(projList);
      setJobs(jobList);
      setSelectedJobId((cur) => (cur && jobList.some((j) => j.id === cur) ? cur : jobList[0]?.id ?? null));
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData(activeProjectId);
  }, [activeProjectId, loadData]);

  useEffect(() => {
    if (routeProjectId) setActiveProjectId(routeProjectId);
  }, [routeProjectId]);

  // Consume handoff images/prompt/aspect from Create, Library, or CreateRun
  useEffect(() => {
    if (handoffSeq === 0) return;
    const h = takeVideoHandoff();
    if (h.prompt) setPrompt(h.prompt);
    if (h.aspect) setRatio(toVideoAspectSafe(h.aspect));
    if (h.images.length) {
      setSavedFrames((prev) => {
        const ids = new Set(prev.map((a) => a.id));
        return [...h.images.filter((a) => !ids.has(a.id)), ...prev];
      });
      if (h.images.length >= 3) {
        setMode("ingredients");
        setIngredients(h.images.slice(0, 3));
      } else {
        setMode("frames");
        setStartFrame(h.images[0] ?? null);
        setEndFrame(h.images[1] ?? null);
      }
      toast(`Đã nạp ${Math.min(3, h.images.length)} ảnh từ Studio`);
    }
    window.setTimeout(() => promptRef.current?.focus(), 60);
  }, [handoffSeq]);

  // Also check any queued handoff on initial mount
  useEffect(() => {
    const h = takeVideoHandoff();
    if (!h.images.length && !h.prompt && !h.aspect) return;
    if (h.prompt) setPrompt(h.prompt);
    if (h.aspect) setRatio(toVideoAspectSafe(h.aspect));
    if (h.images.length) {
      setSavedFrames((prev) => {
        const ids = new Set(prev.map((a) => a.id));
        return [...h.images.filter((a) => !ids.has(a.id)), ...prev];
      });
      if (h.images.length >= 3) {
        setMode("ingredients");
        setIngredients(h.images.slice(0, 3));
      } else {
        setMode("frames");
        setStartFrame(h.images[0] ?? null);
        setEndFrame(h.images[1] ?? null);
      }
    }
  }, []);

  // Build lookup of known clips
  const jobsById = useMemo(() => new Map(jobs.map((j) => [j.id, j])), [jobs]);

  const visibleJobs = useMemo(
    () => (favoritesOnly ? jobs.filter((j) => j.favorite) : jobs),
    [jobs, favoritesOnly],
  );

  const selectedJob = useMemo(
    () => (selectedJobId ? jobsById.get(selectedJobId) ?? null : null),
    [selectedJobId, jobsById],
  );

  useEffect(() => {
    setStagePromptExpanded(false);
    setCopiedPrompt(false);
  }, [selectedJob?.id]);

  const timelineClips = useMemo(() => {
    if (!activeProject) return [];
    return activeProject.timeline.map((cid) => jobsById.get(cid)).filter((j): j is VideoJob => Boolean(j));
  }, [activeProject, jobsById]);

  const totalTimelineSec = useMemo(
    () => timelineClips.reduce((sum, c) => sum + (c.duration || 0), 0),
    [timelineClips],
  );

  useEffect(() => {
    if (seqIndex >= timelineClips.length) setSeqIndex(Math.max(0, timelineClips.length - 1));
  }, [seqIndex, timelineClips.length]);

  useEffect(() => {
    const el = seqVideoRef.current;
    if (!el) return;
    if (seqPlaying) {
      el.play().catch(() => setSeqPlaying(false));
    } else {
      el.pause();
    }
  }, [seqPlaying, seqIndex]);

  const attachedAssets = useMemo(() => {
    if (mode === "frames") return [startFrame, endFrame].filter((a): a is Asset => Boolean(a));
    if (mode === "ingredients") return ingredients;
    return [];
  }, [mode, startFrame, endFrame, ingredients]);

  const allAvailableFrames = useMemo(() => {
    const map = new Map<string, Asset>();
    for (const a of savedFrames) map.set(a.id, a);
    for (const j of jobs) {
      for (const a of j.assets) {
        if (!map.has(a.id)) map.set(a.id, a);
      }
    }
    return Array.from(map.values());
  }, [savedFrames, jobs]);

  const rememberFrame = (asset: Asset) => {
    setSavedFrames((prev) => (prev.some((a) => a.id === asset.id) ? prev : [asset, ...prev]));
  };

  const handleUploadFrame = async (fileList: FileList | null): Promise<Asset | null> => {
    if (!fileList?.length) return null;
    try {
      const uploaded = await uploadImages(fileList);
      const first = uploaded[0] ?? null;
      if (first) rememberFrame(first);
      return first;
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
      return null;
    }
  };

  async function ensureProjectForTimeline(): Promise<VideoProject | null> {
    if (activeProject) return activeProject;
    try {
      const created = await api.videos.createProject({ name: "Dự án mới", ratio, folder });
      setProjects((prev) => [created, ...prev]);
      setActiveProjectId(created.id);
      return created;
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
      return null;
    }
  }

  async function handleCreateProject() {
    const trimmed = newProjectName.trim();
    if (!trimmed) return;
    setCreatingProject(true);
    try {
      const created = await api.videos.createProject({ name: trimmed, ratio, folder });
      setProjects((prev) => [created, ...prev]);
      setActiveProjectId(created.id);
      setNewProjectName("");
      projectPop.close();
      toast(`Đã tạo dự án "${created.name}"`);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setCreatingProject(false);
    }
  }

  async function handleRenameProject() {
    if (!activeProject) return;
    const trimmed = renameText.trim();
    if (!trimmed) return;
    try {
      const updated = await api.videos.updateProject(activeProject.id, { name: trimmed });
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      setRenameModalOpen(false);
      toast("Đã đổi tên dự án");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function handleDeleteProject() {
    if (!activeProject) return;
    const id = activeProject.id;
    try {
      await api.videos.deleteProject(id, deleteProjectVideos);
      setProjects((prev) => prev.filter((p) => p.id !== id));
      setActiveProjectId(null);
      setDeleteProjectOpen(false);
      setDeleteProjectVideos(false);
      toast("Đã xóa dự án");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function updateTimeline(project: VideoProject, timeline: string[]) {
    try {
      const updated = await api.videos.updateProject(project.id, { timeline });
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function handleToggleTimeline(job: VideoJob) {
    const project = await ensureProjectForTimeline();
    if (!project) return;
    const exists = project.timeline.includes(job.id);
    const nextTimeline = exists
      ? project.timeline.filter((id) => id !== job.id)
      : [...project.timeline, job.id];
    await updateTimeline(project, nextTimeline);
    if (!exists && job.projectId !== project.id) {
      try {
        const patched = await api.videos.patch(job.id, { projectId: project.id });
        setJobs((prev) => upsertJob(prev, patched));
      } catch {
        /* non-fatal */
      }
    }
    toast(exists ? "Đã gỡ khỏi danh sách ghép" : "Đã thêm vào ghép cảnh");
  }

  async function handleExtract(job: VideoJob, loadAsStart: boolean) {
    setExtractingId(job.id);
    try {
      const frame = await api.videos.extractFrame(job.id, "last");
      rememberFrame(frame);
      if (loadAsStart) {
        setMode("frames");
        setStartFrame(frame);
        setEndFrame(null);
        setSourceJobId(job.id);
        setRatio(job.ratio);
        setView("clips");
        toast("Đã lấy ảnh cuối — hãy nhập mô tả cảnh tiếp theo");
        window.setTimeout(() => promptRef.current?.focus(), 60);
      } else {
        toast("Đã lưu ảnh cuối để dùng lại");
      }
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setExtractingId(null);
    }
  }

  async function handleToggleFavorite(job: VideoJob) {
    try {
      const updated = await api.videos.patch(job.id, { favorite: !job.favorite });
      setJobs((prev) => upsertJob(prev, updated));
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  function handleReuse(job: VideoJob) {
    setPrompt(job.prompt);
    setRatio(job.ratio);
    setDuration(DURATIONS.includes(job.duration as (typeof DURATIONS)[number]) ? job.duration : 8);
    setCameraMotion(job.cameraMotion || "");
    setMode(job.mode || "text");
    if (job.mode === "frames") {
      setStartFrame(job.assets[0] ?? null);
      setEndFrame(job.assets[1] ?? null);
    } else if (job.mode === "ingredients") {
      setIngredients(job.assets.slice(0, 3));
    }
    setSourceJobId(null);
    window.setTimeout(() => promptRef.current?.focus(), 60);
  }

  async function handleEnhance() {
    const raw = prompt.trim();
    if (!raw) {
      toast("Hãy nhập ý tưởng trước khi tối ưu mô tả");
      return;
    }
    setEnhancing(true);
    try {
      const res = await api.videos.enhancePrompt({
        prompt: raw,
        mode,
        cameraMotion,
        ratio,
        duration,
        images: attachedAssets.map((a) => a.id),
      });
      setPrompt(res.prompt);
      toast(raw.length > VIDEO_PROMPT_SOFT_LIMIT ? "Đã rút gọn mô tả video" : "Đã tối ưu mô tả video");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setEnhancing(false);
    }
  }

  async function handleGenerate() {
    const raw = prompt.trim();
    if (!raw) {
      toast("Hãy nhập mô tả video");
      promptRef.current?.focus();
      return;
    }
    if (!videoConfigured) {
      toast("Chưa cài đặt API Video — vui lòng nhập địa chỉ API và khóa trước", { tone: "error" });
      openProviderModal("video");
      return;
    }
    const imageIds = attachedAssets.map((a) => a.id).slice(0, 3);
    const submittedPrompt = raw;
    setGenerating(true);
    try {
      const calls = Array.from({ length: batch }, () =>
        api.videos.generate({
          prompt: raw,
          mode,
          cameraMotion,
          duration,
          ratio,
          model: modelOverride.trim() || undefined,
          images: mode === "text" ? [] : imageIds,
          projectId: activeProject?.id ?? null,
          sourceJobId,
          folder,
        }),
      );
      const created = await Promise.all(calls);
      setJobs((prev) => {
        let next = prev;
        for (const j of created) next = upsertJob(next, j);
        return next.sort((a, b) => b.createdAt - a.createdAt);
      });
      setPrompt("");
      setPromptExpanded(false);
      setSelectedJobId(created[0]?.id ?? null);
      setSourceJobId(null);
      setView("clips");
      workspaceRef.current?.scrollTo({ top: 0, behavior: "smooth" });
      toast(batch > 1 ? `Đã gửi tạo ${batch} video` : "Đã gửi yêu cầu tạo video", {
        action: {
          label: "Điền lại",
          onClick: () => {
            setPrompt(submittedPrompt);
            window.setTimeout(() => promptRef.current?.focus(), 40);
          },
        },
      });
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setGenerating(false);
    }
  }

  async function handlePoll(job: VideoJob) {
    try {
      const updated = await api.videos.poll(job.id);
      setJobs((prev) => upsertJob(prev, updated));
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function handleCancel(job: VideoJob) {
    try {
      const updated = await api.videos.cancel(job.id);
      setJobs((prev) => upsertJob(prev, updated));
      toast("Đã hủy tạo video");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function handleDeleteJobConfirm() {
    if (!deleteJobTarget) return;
    const target = deleteJobTarget;
    try {
      await api.videos.delete(target.id, false);
      setJobs((prev) => prev.filter((j) => j.id !== target.id));
      setProjects((prev) =>
        prev.map((p) => (p.timeline.includes(target.id) ? { ...p, timeline: p.timeline.filter((id) => id !== target.id) } : p)),
      );
      if (selectedJobId === target.id) setSelectedJobId(null);
      setDeleteJobTarget(null);
      toast("Đã xóa video");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function handleExportSequence() {
    if (!activeProject) return;
    setExporting(true);
    try {
      const updated = await api.videos.exportProject(activeProject.id);
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      toast("Đã xuất video ghép thành công");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setExporting(false);
    }
  }

  function moveShot(idx: number, delta: -1 | 1) {
    if (!activeProject) return;
    const targetIdx = idx + delta;
    if (targetIdx < 0 || targetIdx >= activeProject.timeline.length) return;
    const next = activeProject.timeline.slice();
    const [item] = next.splice(idx, 1);
    next.splice(targetIdx, 0, item);
    void updateTimeline(activeProject, next);
    setSeqIndex(targetIdx);
  }

  function onComposerKeyDown(e: ReactKeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (!generating) void handleGenerate();
    }
  }

  const activeStageMedia = (job: VideoJob, inPhone: boolean) => {
    const active = job.status === "queued" || job.status === "running";
    const pct = Math.max(4, Math.min(100, Math.round((job.progress || 0) * 100)));
    if (job.status === "done" && job.videoUrl) {
      return (
        <video
          key={job.id}
          src={job.videoUrl}
          controls
          playsInline
          className={inPhone ? s.phoneMedia : s.cinemaVideo}
        />
      );
    }
    return (
      <div className={cx(s.stageStatus, inPhone && s.stageStatusInPhone)}>
        {active ? <Spinner size={24} /> : <AlertCircle size={24} aria-hidden="true" />}
        <h3 className={s.stageStatusTitle}>
          {job.status === "queued"
            ? "Đang chờ xử lý"
            : job.status === "running"
              ? `Đang tạo video · ${pct}%`
              : job.status === "canceled"
                ? "Đã hủy"
                : "Không thể tạo video"}
        </h3>
        <p className={s.stageStatusText}>
          {active
            ? job.remoteStatus || "Máy chủ đang tạo video — hệ thống sẽ tự cập nhật khi hoàn tất."
            : job.error || "Hãy thử rút gọn mô tả hoặc kiểm tra cài đặt API Video."}
        </p>
        {active && (
          <div className={s.progressTrack}>
            <div className={s.progressFill} style={{ width: `${pct}%` }} />
          </div>
        )}
        <div className={s.chipRow}>
          {active ? (
            <>
              <button type="button" className={s.stageLightBtn} onClick={() => void handlePoll(job)}>
                <RefreshCw size={14} aria-hidden="true" />
                Kiểm tra
              </button>
              <button type="button" className={s.stageGhostBtn} onClick={() => void handleCancel(job)}>
                <X size={14} aria-hidden="true" />
                Hủy
              </button>
            </>
          ) : (
            <button type="button" className={s.stageLightBtn} onClick={() => handleReuse(job)}>
              <RotateCcw size={14} aria-hidden="true" />
              Dùng lại mô tả
            </button>
          )}
        </div>
      </div>
    );
  };

  const activeSceneClip = timelineClips[seqIndex] ?? null;
  const CamTriggerIcon = cameraIcon(cameraMotion);
  const selectedSceneIdx = activeProject && selectedJob ? activeProject.timeline.indexOf(selectedJob.id) : -1;
  const addableClips = useMemo(
    () => jobs.filter((j) => j.status === "done" && j.videoUrl),
    [jobs],
  );

  return (
    <div className={s.page}>
      {/* ---------- 48px Top Bar ---------- */}
      <header className={s.topbar}>
        <div className={s.topbarGroup}>
          <button
            ref={projectPop.anchor}
            type="button"
            className={s.projectBtn}
            aria-haspopup="dialog"
            aria-expanded={projectPop.open}
            aria-label="Chọn dự án video"
            onClick={projectPop.toggle}
          >
            <FolderKanban size={14} aria-hidden="true" />
            <span className={s.projectBtnLabel}>{activeProject ? activeProject.name : "Tất cả video"}</span>
            <ChevronDown size={13} aria-hidden="true" />
          </button>

          <Popover anchor={projectPop.anchor} open={projectPop.open} onClose={projectPop.close} placement="bottom-start" width={296}>
            <div className={s.projectPop}>
              <div className={s.projectList}>
                <button
                  type="button"
                  className={cx(s.projectItem, activeProjectId === null && s.projectItemOn)}
                  onClick={() => {
                    setActiveProjectId(null);
                    projectPop.close();
                  }}
                >
                  <LayoutGrid size={14} aria-hidden="true" />
                  <span>Tất cả video</span>
                  {activeProjectId === null && <Check size={13} className={s.projectItemMeta} aria-hidden="true" />}
                </button>
                {projects.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    className={cx(s.projectItem, p.id === activeProjectId && s.projectItemOn)}
                    onClick={() => {
                      setActiveProjectId(p.id);
                      projectPop.close();
                    }}
                  >
                    <Film size={14} aria-hidden="true" />
                    <span className={s.projectBtnLabel}>{p.name}</span>
                    <span className={s.projectItemMeta}>{p.clipCount}</span>
                  </button>
                ))}
              </div>
              <div className={s.popDivider} />
              <div className={s.inlineRow}>
                <input
                  className={inputClass}
                  type="text"
                  placeholder="Tên dự án mới…"
                  aria-label="Tên dự án mới"
                  value={newProjectName}
                  onChange={(e) => setNewProjectName(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && void handleCreateProject()}
                />
                <Button size="sm" variant="primary" loading={creatingProject} onClick={() => void handleCreateProject()}>
                  Tạo
                </Button>
              </div>
              {activeProject && (
                <>
                  <div className={s.popDivider} />
                  <div className={s.inlineRow}>
                    <Button
                      size="sm"
                      icon={<Pencil size={13} aria-hidden="true" />}
                      onClick={() => {
                        setRenameText(activeProject.name);
                        setRenameModalOpen(true);
                        projectPop.close();
                      }}
                    >
                      Đổi tên
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={<Trash2 size={13} aria-hidden="true" />}
                      onClick={() => {
                        setDeleteProjectOpen(true);
                        projectPop.close();
                      }}
                    >
                      Xóa dự án
                    </Button>
                  </div>
                </>
              )}
            </div>
          </Popover>

          <Segmented<StudioView>
            label="Chế độ xem Video"
            value={view}
            onChange={setView}
            options={[
              { value: "clips", label: "Danh sách", icon: <LayoutGrid size={13} aria-hidden="true" /> },
              {
                value: "scenebuilder",
                label: timelineClips.length ? `Ghép cảnh (${timelineClips.length})` : "Ghép cảnh",
                icon: <Film size={13} aria-hidden="true" />,
              },
            ]}
          />
        </div>

        <div className={s.topbarGroup}>
          <Segmented<StageMode>
            label="Khung xem trước"
            value={stageMode}
            onChange={setStageMode}
            options={[
              { value: "cinema", label: "Màn hình", icon: <Play size={13} aria-hidden="true" /> },
              { value: "iphone", label: "Điện thoại", icon: <Smartphone size={13} aria-hidden="true" /> },
            ]}
          />

          {stageMode === "iphone" && (
            <>
              <button
                ref={overlayPop.anchor}
                type="button"
                className={s.headerBtn}
                aria-haspopup="dialog"
                aria-expanded={overlayPop.open}
                aria-label="Tùy chỉnh khung điện thoại"
                onClick={overlayPop.toggle}
              >
                <SlidersHorizontal size={13} aria-hidden="true" />
                <span className={s.headerLabelHideSm}>{PLATFORM_LABEL[reelPlatform]}</span>
              </button>
              <Popover anchor={overlayPop.anchor} open={overlayPop.open} onClose={overlayPop.close} placement="bottom-end" width={236}>
                <div className={s.overlayPop}>
                  <span className={s.popLabel}>Nền tảng</span>
                  <div className={s.chipRow}>
                    {(["tiktok", "reels", "shorts"] as ReelPlatform[]).map((pl) => (
                      <Chip key={pl} selected={reelPlatform === pl} onClick={() => setReelPlatform(pl)}>
                        {PLATFORM_LABEL[pl]}
                      </Chip>
                    ))}
                  </div>
                  <Switch checked={safeZone} onChange={setSafeZone} label="Hiện vùng an toàn" />
                </div>
              </Popover>
            </>
          )}

          {view === "clips" && (
            <button
              type="button"
              className={cx(s.headerBtn, favoritesOnly && s.headerBtnOn)}
              aria-pressed={favoritesOnly}
              aria-label="Lọc video yêu thích"
              title="Chỉ hiện video yêu thích"
              onClick={() => setFavoritesOnly((v) => !v)}
            >
              <Star size={14} fill={favoritesOnly ? "currentColor" : "none"} aria-hidden="true" />
            </button>
          )}

          <button
            type="button"
            className={s.headerBtn}
            onClick={() => setPromptHubOpen(true)}
            aria-label="Mở kho mẫu mô tả"
          >
            <BookOpen size={14} aria-hidden="true" />
            <span className={s.headerLabelHideSm}>Kho mẫu</span>
          </button>

          <button
            type="button"
            className={s.statusPill}
            onClick={() => openProviderModal("video")}
            aria-label="Cấu hình API Video"
            title="Cấu hình API Video"
          >
            <span className={cx(s.statusDot, videoConfigured && s.statusDotOk)} aria-hidden="true" />
            <span className={cx(s.statusPillText, s.headerLabelHideSm)}>
              {videoConfigured ? videoEndpoint?.model || "API Video" : "Cài API Video"}
            </span>
            <span className={s.mobileOnlyLabel}>API</span>
          </button>

          {view === "scenebuilder" && activeProject && (
            <Button
              size="sm"
              variant="primary"
              icon={<Download size={14} aria-hidden="true" />}
              loading={exporting}
              disabled={!timelineClips.some((c) => c.status === "done" && c.videoUrl)}
              onClick={() => void handleExportSequence()}
            >
              Xuất video ghép
            </Button>
          )}
        </div>
      </header>

      {/* ---------- Scrollable Workspace ---------- */}
      <main ref={workspaceRef} className={s.workspace}>
        <div className={s.content}>
          {loading ? (
            <div className={s.emptyHero}>
              <Spinner size={22} />
              <p className={s.emptySub}>Đang tải…</p>
            </div>
          ) : view === "clips" ? (
            visibleJobs.length === 0 ? (
              <section className={s.emptyHero}>
                <span className={s.emptyIcon} aria-hidden="true">
                  <Clapperboard size={22} />
                </span>
                <h2 className={s.emptyTitle}>
                  {favoritesOnly ? "Chưa có video yêu thích" : "Tạo Video AI"}
                </h2>
                <p className={s.emptySub}>
                  {favoritesOnly
                    ? "Bấm biểu tượng ngôi sao trên video bạn thích để lọc nhanh tại đây."
                    : "Tạo video từ văn bản hoặc ảnh, nối tiếp cảnh quay và ghép thành một video hoàn chỉnh."}
                </p>
                {!favoritesOnly && (
                  <>
                    <div className={s.starterRow}>
                      {STARTER_PROMPTS.map((sp) => (
                        <button
                          key={sp.label}
                          type="button"
                          className={s.starterChip}
                          onClick={() => {
                            setPrompt(sp.prompt);
                            setRatio(sp.ratio);
                            setCameraMotion(sp.camera);
                            setMode("text");
                            window.setTimeout(() => promptRef.current?.focus(), 40);
                          }}
                        >
                          <Sparkles size={13} aria-hidden="true" />
                          {sp.label}
                        </button>
                      ))}
                    </div>
                    <div className={s.chipRow}>
                      <Button size="sm" icon={<BookOpen size={14} aria-hidden="true" />} onClick={() => setPromptHubOpen(true)}>
                        Kho mẫu video
                      </Button>
                      {!videoConfigured && (
                        <Button
                          size="sm"
                          variant="primary"
                          icon={<Settings2 size={14} aria-hidden="true" />}
                          onClick={() => openProviderModal("video")}
                        >
                          Cấu hình API Video
                        </Button>
                      )}
                    </div>
                  </>
                )}
              </section>
            ) : (
              <div className={s.clipsSplit}>
                {selectedJob && (
                  <section className={s.stageSection} aria-label="Video đang xem">
                    {stageMode === "cinema" ? (
                      <div className={s.cinemaFrame}>{activeStageMedia(selectedJob, false)}</div>
                    ) : (
                      <div className={s.phoneWrap}>
                        <IPhoneSimulator
                          mode="reel"
                          platform={reelPlatform}
                          aspect={selectedJob.ratio}
                          safeZone={safeZone}
                          mediaSlot={activeStageMedia(selectedJob, true)}
                          caption={selectedJob.prompt}
                          accountName={activeProject?.name ?? "WiseAI Flow"}
                        />
                      </div>
                    )}

                    <div className={s.stageMetaBar}>
                      <div className={s.stageMetaTop}>
                        <div className={s.stageBadges}>
                          <span className={s.badge}>{MODE_LABEL[selectedJob.mode] ?? "Văn bản"}</span>
                          <span className={s.badge}>{selectedJob.ratio}</span>
                          <span className={s.badge}>{selectedJob.duration}s</span>
                          {selectedJob.cameraMotion && <span className={s.badge}>{cameraLabel(selectedJob.cameraMotion)}</span>}
                          {selectedJob.model && <span className={s.badge}>{selectedJob.model}</span>}
                        </div>

                        <div className={s.actionRow}>
                          {selectedJob.status === "done" && (
                            <>
                              <Button
                                size="sm"
                                variant={selectedSceneIdx >= 0 ? "primary" : "secondary"}
                                icon={selectedSceneIdx >= 0 ? <Check size={14} aria-hidden="true" /> : <Plus size={14} aria-hidden="true" />}
                                onClick={() => void handleToggleTimeline(selectedJob)}
                              >
                                {selectedSceneIdx >= 0 ? `Đã ghép #${selectedSceneIdx + 1}` : "Ghép cảnh"}
                              </Button>
                              <Button
                                size="sm"
                                icon={<FastForward size={14} aria-hidden="true" />}
                                loading={extractingId === selectedJob.id}
                                onClick={() => void handleExtract(selectedJob, true)}
                              >
                                Nối cảnh tiếp
                              </Button>
                              <Button
                                size="sm"
                                icon={<Camera size={14} aria-hidden="true" />}
                                loading={extractingId === selectedJob.id}
                                onClick={() => void handleExtract(selectedJob, false)}
                              >
                                Lấy ảnh cuối
                              </Button>
                            </>
                          )}
                          <IconButton
                            label={selectedJob.favorite ? "Bỏ yêu thích" : "Đánh dấu yêu thích"}
                            active={selectedJob.favorite}
                            onClick={() => void handleToggleFavorite(selectedJob)}
                          >
                            <Star size={16} fill={selectedJob.favorite ? "currentColor" : "none"} aria-hidden="true" />
                          </IconButton>
                          <IconButton label="Dùng lại mô tả" onClick={() => handleReuse(selectedJob)}>
                            <RotateCcw size={16} aria-hidden="true" />
                          </IconButton>
                          {selectedJob.videoUrl && (
                            <a
                              href={selectedJob.videoUrl}
                              download={`clip-${selectedJob.id}.mp4`}
                              className={s.downloadLink}
                              aria-label="Tải file MP4"
                            >
                              <Download size={14} aria-hidden="true" />
                              Tải MP4
                            </a>
                          )}
                          <IconButton label="Xóa video" onClick={() => setDeleteJobTarget(selectedJob)}>
                            <Trash2 size={16} aria-hidden="true" />
                          </IconButton>
                        </div>
                      </div>

                      {selectedJob.prompt && (
                        <div className={s.stagePromptBox}>
                          <div className={s.stagePromptWrap}>
                            <p className={cx(s.stagePrompt, stagePromptExpanded && s.stagePromptExpanded)}>
                              {selectedJob.prompt}
                            </p>
                            {selectedJob.prompt.length > 180 && (
                              <button
                                type="button"
                                className={s.promptMoreBtn}
                                onClick={() => setStagePromptExpanded((v) => !v)}
                              >
                                {stagePromptExpanded ? "Thu gọn" : "Xem thêm"}
                              </button>
                            )}
                          </div>
                          <IconButton
                            small
                            label={copiedPrompt ? "Đã sao chép mô tả" : "Sao chép mô tả"}
                            onClick={() => {
                              navigator.clipboard
                                ?.writeText(selectedJob.prompt)
                                .then(() => {
                                  setCopiedPrompt(true);
                                  toast("Đã sao chép mô tả");
                                  window.setTimeout(() => setCopiedPrompt(false), 1800);
                                })
                                .catch(() => toast("Không thể sao chép mô tả", { tone: "error" }));
                            }}
                          >
                            {copiedPrompt ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
                          </IconButton>
                        </div>
                      )}
                    </div>
                  </section>
                )}

                <aside className={s.takesRail} aria-label="Danh sách video">
                  <div className={s.sectionHead}>
                    <h2 className={s.sectionTitle}>
                      <Film size={14} aria-hidden="true" />
                      {visibleJobs.length} video
                    </h2>
                    {favoritesOnly && <span className={s.badge}>Yêu thích</span>}
                  </div>
                  <div className={s.takesGrid}>
                    {visibleJobs.map((job) => (
                      <TakeCard
                        key={job.id}
                        job={job}
                        selected={job.id === selectedJob?.id}
                        sceneIndex={activeProject ? activeProject.timeline.indexOf(job.id) : -1}
                        onSelect={() => setSelectedJobId(job.id)}
                        onToggleTimeline={() => void handleToggleTimeline(job)}
                        onExtend={() => void handleExtract(job, true)}
                        onToggleFavorite={() => void handleToggleFavorite(job)}
                        onReuse={() => handleReuse(job)}
                        onPoll={() => void handlePoll(job)}
                        onCancel={() => void handleCancel(job)}
                      />
                    ))}
                  </div>
                </aside>
              </div>
            )
          ) : !activeProject ? (
            <section className={s.emptyHero}>
              <span className={s.emptyIcon} aria-hidden="true">
                <Film size={22} />
              </span>
              <h2 className={s.emptyTitle}>Chọn hoặc tạo dự án để ghép cảnh</h2>
              <p className={s.emptySub}>Mỗi dự án lưu riêng danh sách các cảnh để bạn sắp xếp thứ tự và xuất thành một file MP4.</p>
              <div className={s.chipRow}>
                {projects.map((p) => (
                  <Button key={p.id} size="sm" onClick={() => setActiveProjectId(p.id)}>
                    {p.name}
                  </Button>
                ))}
                <Button size="sm" variant="primary" icon={<Plus size={14} aria-hidden="true" />} onClick={projectPop.toggle}>
                  Dự án mới
                </Button>
              </div>
            </section>
          ) : (
            <section className={s.stageSection} aria-label="Ghép cảnh">
              {activeSceneClip ? (
                stageMode === "cinema" ? (
                  <div className={s.cinemaFrame}>
                    {activeSceneClip.videoUrl ? (
                      <video
                        ref={seqVideoRef}
                        key={activeSceneClip.id}
                        src={activeSceneClip.videoUrl}
                        controls
                        playsInline
                        onPlay={() => setSeqPlaying(true)}
                        onPause={() => setSeqPlaying(false)}
                        onEnded={() => {
                          if (seqIndex + 1 < timelineClips.length) {
                            setSeqIndex(seqIndex + 1);
                            setSeqPlaying(true);
                          } else {
                            setSeqPlaying(false);
                          }
                        }}
                        className={s.cinemaVideo}
                      />
                    ) : (
                      activeStageMedia(activeSceneClip, false)
                    )}
                  </div>
                ) : (
                  <div className={s.phoneWrap}>
                    <IPhoneSimulator
                      mode="reel"
                      platform={reelPlatform}
                      aspect={activeSceneClip.ratio}
                      safeZone={safeZone}
                      mediaSlot={
                        activeSceneClip.videoUrl ? (
                          <video
                            ref={seqVideoRef}
                            key={activeSceneClip.id}
                            src={activeSceneClip.videoUrl}
                            controls
                            playsInline
                            onPlay={() => setSeqPlaying(true)}
                            onPause={() => setSeqPlaying(false)}
                            onEnded={() => {
                              if (seqIndex + 1 < timelineClips.length) {
                                setSeqIndex(seqIndex + 1);
                                setSeqPlaying(true);
                              } else {
                                setSeqPlaying(false);
                              }
                            }}
                            className={s.phoneMedia}
                          />
                        ) : (
                          activeStageMedia(activeSceneClip, true)
                        )
                      }
                      caption={activeSceneClip.prompt}
                      accountName={activeProject.name}
                    />
                  </div>
                )
              ) : (
                <div className={s.emptyHero}>
                  <span className={s.emptyIcon} aria-hidden="true">
                    <Film size={22} />
                  </span>
                  <h2 className={s.emptyTitle}>Chưa có cảnh nào để ghép</h2>
                  <p className={s.emptySub}>Thêm các video đã tạo vào bên dưới để xem nối tiếp và ghép thành 1 file MP4 hoàn chỉnh.</p>
                </div>
              )}

              <div className={s.sceneBar}>
                <div className={s.sceneControls}>
                  <IconButton
                    label="Cảnh trước"
                    disabled={seqIndex <= 0}
                    onClick={() => setSeqIndex((i) => Math.max(0, i - 1))}
                  >
                    <SkipBack size={16} aria-hidden="true" />
                  </IconButton>
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={!timelineClips.length}
                    icon={seqPlaying ? <Pause size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
                    onClick={() => setSeqPlaying((v) => !v)}
                  >
                    {seqPlaying ? "Tạm dừng" : "Phát toàn bộ"}
                  </Button>
                  <IconButton
                    label="Cảnh tiếp"
                    disabled={seqIndex + 1 >= timelineClips.length}
                    onClick={() => setSeqIndex((i) => Math.min(timelineClips.length - 1, i + 1))}
                  >
                    <SkipForward size={16} aria-hidden="true" />
                  </IconButton>
                </div>

                <div className={s.sceneControls}>
                  <span className={s.sceneMeta}>
                    {timelineClips.length ? `Cảnh ${seqIndex + 1} / ${timelineClips.length}` : "0 cảnh"}
                  </span>
                  <span className={s.sceneMetaMuted}>· {totalTimelineSec}s</span>
                </div>

                {activeProject.exportUrl && (
                  <a href={activeProject.exportUrl} download={`${activeProject.name}.mp4`} className={s.downloadLink}>
                    <Download size={14} aria-hidden="true" />
                    Tải video đã ghép
                  </a>
                )}
              </div>

              <div className={s.storyboardStrip}>
                {timelineClips.map((clip, idx) => (
                  <div key={`${clip.id}-${idx}`} className={cx(s.shotCard, idx === seqIndex && s.shotCardActive)}>
                    <button
                      type="button"
                      className={s.shotThumbBtn}
                      aria-label={`Chọn cảnh ${idx + 1}`}
                      onClick={() => {
                        setSeqIndex(idx);
                        setSeqPlaying(false);
                      }}
                    >
                      {clip.thumbUrl ? (
                        <img src={clip.thumbUrl} alt="" className={s.shotThumb} />
                      ) : clip.videoUrl ? (
                        <video src={clip.videoUrl} muted playsInline preload="metadata" className={s.shotThumb} />
                      ) : null}
                      <span className={s.shotIndex}>#{idx + 1}</span>
                      <span className={s.shotDur}>{clip.duration}s</span>
                    </button>
                    <div className={s.shotBody}>
                      <p className={s.shotPrompt} title={clip.prompt}>
                        {clip.prompt || `Clip ${idx + 1}`}
                      </p>
                      <div className={s.shotActions}>
                        <div className={s.takeActions}>
                          <IconButton small label="Chuyển sang trái" disabled={idx === 0} onClick={() => moveShot(idx, -1)}>
                            <ArrowLeft size={13} aria-hidden="true" />
                          </IconButton>
                          <IconButton
                            small
                            label="Chuyển sang phải"
                            disabled={idx === timelineClips.length - 1}
                            onClick={() => moveShot(idx, 1)}
                          >
                            <ArrowRight size={13} aria-hidden="true" />
                          </IconButton>
                          <IconButton
                            small
                            label="Nối cảnh tiếp từ ảnh cuối"
                            onClick={() => void handleExtract(clip, true)}
                          >
                            <FastForward size={13} aria-hidden="true" />
                          </IconButton>
                        </div>
                        <IconButton
                          small
                          label="Gỡ khỏi danh sách ghép"
                          onClick={() => {
                            const next = activeProject.timeline.slice();
                            next.splice(idx, 1);
                            void updateTimeline(activeProject, next);
                          }}
                        >
                          <X size={13} aria-hidden="true" />
                        </IconButton>
                      </div>
                    </div>
                  </div>
                ))}

                <button
                  ref={addClipPop.anchor}
                  type="button"
                  className={s.addShotBtn}
                  aria-haspopup="dialog"
                  aria-expanded={addClipPop.open}
                  onClick={addClipPop.toggle}
                >
                  <Plus size={18} aria-hidden="true" />
                  <span>Thêm video</span>
                </button>
                <Popover anchor={addClipPop.anchor} open={addClipPop.open} onClose={addClipPop.close} placement="top-start" width={296}>
                  <div className={s.addClipPop}>
                    <span className={s.popLabel}>Chọn video đã tạo xong</span>
                    {addableClips.length === 0 ? (
                      <span className={s.sceneMetaMuted}>Chưa có video nào hoàn tất để thêm.</span>
                    ) : (
                      addableClips.map((c) => (
                        <button
                          key={c.id}
                          type="button"
                          className={s.addClipRow}
                          onClick={() => {
                            void updateTimeline(activeProject, [...activeProject.timeline, c.id]);
                            addClipPop.close();
                          }}
                        >
                          {c.thumbUrl ? (
                            <img src={c.thumbUrl} alt="" className={s.addClipThumb} />
                          ) : (
                            <span className={s.addClipThumb} aria-hidden="true" />
                          )}
                          <span className={s.projectBtnLabel}>{c.prompt || c.id}</span>
                          <span className={s.projectItemMeta}>{c.duration}s</span>
                        </button>
                      ))
                    )}
                  </div>
                </Popover>
              </div>
            </section>
          )}
        </div>
      </main>

      {/* ---------- Pinned Floating Bottom Composer ---------- */}
      <footer className={s.composerDock}>
        <div className={s.composerCard}>
          <div className={s.composerTop}>
            <div className={s.composerTopLeft}>
              <Segmented<VideoMode>
                label="Chế độ tạo video"
                value={mode}
                onChange={setMode}
                options={[
                  { value: "text", label: "Văn bản", icon: <Type size={13} aria-hidden="true" /> },
                  { value: "frames", label: "Ảnh đầu–cuối", icon: <Clapperboard size={13} aria-hidden="true" /> },
                  { value: "ingredients", label: "Ảnh tham chiếu", icon: <Layers size={13} aria-hidden="true" /> },
                ]}
              />

              {sourceJobId && (
                <span className={s.extendBanner}>
                  <FastForward size={12} aria-hidden="true" />
                  Nối tiếp từ video #{sourceJobId.slice(0, 6)}
                  <button
                    type="button"
                    className={s.clearInline}
                    aria-label="Hủy chế độ nối tiếp"
                    onClick={() => setSourceJobId(null)}
                  >
                    <X size={11} aria-hidden="true" />
                  </button>
                </span>
              )}
            </div>

            {prompt.trim().length > 0 && (
              <div className={s.composerTopActions}>
                <span
                  className={cx(s.charCount, prompt.length > VIDEO_PROMPT_SOFT_LIMIT && s.charCountWarn)}
                  title={
                    prompt.length > VIDEO_PROMPT_SOFT_LIMIT
                      ? "Mô tả quá dài (trên 3.800 ký tự) dễ bị máy chủ tạo video từ chối. Bấm «Rút gọn AI» để viết lại ngắn gọn, hoặc hệ thống sẽ tự cắt gọn khi gửi."
                      : "Số ký tự hiện tại"
                  }
                >
                  {prompt.length.toLocaleString("vi-VN")} ký tự
                </span>
                <button
                  type="button"
                  className={cx(s.composerMiniBtn, prompt.length > VIDEO_PROMPT_SOFT_LIMIT && s.composerMiniBtnWarn)}
                  disabled={enhancing}
                  title="Dùng AI viết lại hoặc rút gọn mô tả cho rõ ràng, dễ tạo video hơn"
                  onClick={() => void handleEnhance()}
                >
                  {enhancing ? <Spinner size={13} /> : <Wand2 size={13} aria-hidden="true" />}
                  <span>
                    {enhancing
                      ? prompt.length > VIDEO_PROMPT_SOFT_LIMIT
                        ? "Đang rút gọn…"
                        : "Đang tối ưu…"
                      : prompt.length > VIDEO_PROMPT_SOFT_LIMIT
                        ? "Rút gọn AI"
                        : "Tối ưu mô tả"}
                  </span>
                </button>
                {(prompt.length > 160 || prompt.includes("\n")) && (
                  <button
                    type="button"
                    className={s.composerIconBtn}
                    aria-label={promptExpanded ? "Thu gọn ô nhập" : "Mở rộng ô nhập"}
                    title={promptExpanded ? "Thu gọn ô nhập" : "Mở rộng ô nhập"}
                    onClick={() => setPromptExpanded((v) => !v)}
                  >
                    {promptExpanded ? <Minimize2 size={13} aria-hidden="true" /> : <Maximize2 size={13} aria-hidden="true" />}
                  </button>
                )}
                <button
                  type="button"
                  className={s.composerIconBtn}
                  aria-label="Xóa nội dung"
                  title="Xóa nội dung"
                  onClick={() => {
                    setPrompt("");
                    setPromptExpanded(false);
                    promptRef.current?.focus();
                  }}
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
            )}
          </div>

          {mode === "frames" && (
            <div className={s.frameRow}>
              <FrameSlotButton
                label="Ảnh đầu"
                asset={startFrame}
                savedFrames={allAvailableFrames}
                onSelect={setStartFrame}
                onClear={() => setStartFrame(null)}
                onUploadFile={handleUploadFrame}
              />
              <IconButton
                small
                label="Đổi ảnh đầu và cuối"
                onClick={() => {
                  setStartFrame(endFrame);
                  setEndFrame(startFrame);
                }}
              >
                <ArrowLeftRight size={14} aria-hidden="true" />
              </IconButton>
              <FrameSlotButton
                label="Ảnh cuối"
                asset={endFrame}
                savedFrames={allAvailableFrames}
                onSelect={setEndFrame}
                onClear={() => setEndFrame(null)}
                onUploadFile={handleUploadFrame}
              />
            </div>
          )}

          {mode === "ingredients" && (
            <div className={s.frameRow}>
              {[0, 1, 2].map((slotIdx) => (
                <FrameSlotButton
                  key={slotIdx}
                  label={`Ảnh ${slotIdx + 1}`}
                  asset={ingredients[slotIdx] ?? null}
                  indexBadge={slotIdx + 1}
                  savedFrames={allAvailableFrames}
                  onSelect={(asset) =>
                    setIngredients((prev) => {
                      const next = prev.slice(0, 3);
                      next[slotIdx] = asset;
                      return next.filter(Boolean);
                    })
                  }
                  onClear={() => setIngredients((prev) => prev.filter((_, i) => i !== slotIdx))}
                  onUploadFile={handleUploadFrame}
                />
              ))}
            </div>
          )}

          <div className={s.promptRow}>
            <textarea
              ref={promptRef}
              rows={1}
              className={cx(s.promptInput, promptExpanded && s.promptInputExpanded)}
              placeholder={
                mode === "frames"
                  ? "Mô tả chuyển động từ ảnh đầu đến ảnh cuối…"
                  : mode === "ingredients"
                    ? "Mô tả cảnh quay kết hợp các ảnh tham chiếu…"
                    : "Mô tả cảnh quay, nhân vật, ánh sáng và góc máy…"
              }
              aria-label="Mô tả video"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={onComposerKeyDown}
            />
          </div>

          <div className={s.composerBottom}>
            <div className={s.controlsRow}>
              <AspectPopoverButton<VideoAspect>
                value={ratio}
                options={VIDEO_ASPECT_META}
                onChange={setRatio}
                placement="top-start"
              />

              <button
                ref={cameraPop.anchor}
                type="button"
                className={s.capsuleBtn}
                aria-haspopup="dialog"
                aria-expanded={cameraPop.open}
                aria-label="Chuyển động camera"
                onClick={cameraPop.toggle}
              >
                <CamTriggerIcon size={13} aria-hidden="true" />
                <span>{cameraLabel(cameraMotion)}</span>
              </button>
              <Popover anchor={cameraPop.anchor} open={cameraPop.open} onClose={cameraPop.close} placement="top-start" width={316}>
                <div className={s.cameraGrid}>
                  {CAMERA_OPTIONS.map((opt) => {
                    const Icon = opt.icon;
                    return (
                      <button
                        key={opt.value || "auto"}
                        type="button"
                        className={cx(s.cameraOption, cameraMotion === opt.value && s.cameraOptionOn)}
                        onClick={() => {
                          setCameraMotion(opt.value);
                          cameraPop.close();
                        }}
                      >
                        <Icon size={14} aria-hidden="true" />
                        <span>{opt.label}</span>
                      </button>
                    );
                  })}
                </div>
              </Popover>

              <div className={s.pillGroup} role="group" aria-label="Thời lượng video">
                {DURATIONS.map((sec) => (
                  <button
                    key={sec}
                    type="button"
                    className={cx(s.pillBtn, duration === sec && s.pillBtnOn)}
                    aria-pressed={duration === sec}
                    onClick={() => setDuration(sec)}
                  >
                    {sec}s
                  </button>
                ))}
              </div>

              <div className={s.pillGroup} role="group" aria-label="Số lượng bản tạo">
                {([1, 2] as const).map((cnt) => (
                  <button
                    key={cnt}
                    type="button"
                    className={cx(s.pillBtn, batch === cnt && s.pillBtnOn)}
                    aria-pressed={batch === cnt}
                    onClick={() => setBatch(cnt)}
                  >
                    ×{cnt}
                  </button>
                ))}
              </div>

              <button
                ref={settingsPop.anchor}
                type="button"
                className={s.capsuleBtn}
                aria-haspopup="dialog"
                aria-expanded={settingsPop.open}
                aria-label="Tùy chọn khác"
                title="Tùy chọn khác"
                onClick={settingsPop.toggle}
              >
                <Settings2 size={13} aria-hidden="true" />
              </button>
              <Popover anchor={settingsPop.anchor} open={settingsPop.open} onClose={settingsPop.close} placement="top-start" width={280}>
                <div className={s.settingsPop}>
                  <label className={s.fieldLabel}>
                    Đổi model riêng (tùy chọn)
                    <input
                      className={inputClass}
                      type="text"
                      placeholder={videoEndpoint?.model || "Mặc định từ API Video"}
                      value={modelOverride}
                      onChange={(e) => setModelOverride(e.target.value)}
                    />
                  </label>
                  <div className={s.fieldLabel}>
                    Thư mục lưu
                    <FolderPicker value={folder} onChange={setFolder} prefix="Lưu vào" />
                  </div>
                  <Button
                    size="sm"
                    icon={<Settings2 size={14} aria-hidden="true" />}
                    onClick={() => {
                      settingsPop.close();
                      openProviderModal("video");
                    }}
                  >
                    Cài đặt API Video
                  </Button>
                </div>
              </Popover>
            </div>

            <Button
              variant="primary"
              size="md"
              loading={generating}
              icon={<Sparkles size={15} aria-hidden="true" />}
              title="Enter để tạo video · Shift+Enter để xuống dòng"
              onClick={() => void handleGenerate()}
            >
              {batch > 1 ? `Tạo ${batch} bản` : "Tạo video"}
            </Button>
          </div>
        </div>
      </footer>

      {/* ---------- Modals ---------- */}
      <PromptHubModal
        open={promptHubOpen}
        onClose={() => setPromptHubOpen(false)}
        attachedImages={attachedAssets}
        defaultMediaType="video"
        onApplyPrompt={(nextPrompt, nextAspect) => {
          setPrompt(nextPrompt);
          if (nextAspect && nextAspect !== "auto") setRatio(toVideoAspectSafe(nextAspect));
          setPromptHubOpen(false);
          window.setTimeout(() => promptRef.current?.focus(), 60);
        }}
      />

      <Modal
        open={renameModalOpen}
        onClose={() => setRenameModalOpen(false)}
        title="Đổi tên dự án"
        footer={
          <>
            <Button onClick={() => setRenameModalOpen(false)}>Hủy</Button>
            <Button variant="primary" onClick={() => void handleRenameProject()}>
              Lưu
            </Button>
          </>
        }
      >
        <input
          className={inputClass}
          type="text"
          aria-label="Tên dự án"
          value={renameText}
          onChange={(e) => setRenameText(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void handleRenameProject()}
        />
      </Modal>

      <Modal
        open={deleteProjectOpen}
        onClose={() => setDeleteProjectOpen(false)}
        title="Xóa dự án?"
        footer={
          <>
            <Button onClick={() => setDeleteProjectOpen(false)}>Hủy</Button>
            <Button variant="danger" onClick={() => void handleDeleteProject()}>
              Xóa dự án
            </Button>
          </>
        }
      >
        <p className={s.emptySub}>
          Xóa dự án <strong>{activeProject?.name}</strong>? Mặc định các video đã tạo vẫn được giữ lại trong mục Tất cả video.
        </p>
        <div style={{ marginTop: 12 }}>
          <Switch checked={deleteProjectVideos} onChange={setDeleteProjectVideos} label="Xóa kèm file MP4 trên ổ đĩa" />
        </div>
      </Modal>

      <Modal
        open={Boolean(deleteJobTarget)}
        onClose={() => setDeleteJobTarget(null)}
        title="Xóa video này?"
        footer={
          <>
            <Button onClick={() => setDeleteJobTarget(null)}>Hủy</Button>
            <Button variant="danger" onClick={() => void handleDeleteJobConfirm()}>
              Xóa video
            </Button>
          </>
        }
      >
        <p className={s.emptySub}>Video sẽ bị gỡ khỏi danh sách và khỏi các dự án ghép cảnh.</p>
      </Modal>
    </div>
  );
}
