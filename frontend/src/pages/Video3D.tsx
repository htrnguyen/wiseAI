import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  Check,
  Clapperboard,
  Copy,
  Download,
  Film,
  ImagePlus,
  Lock,
  MoreHorizontal,
  Music2,
  PanelRight,
  Pause,
  Play,
  Plus,
  Smartphone,
  Sparkles,
  Trash2,
  Volume2,
  Wand2,
  X,
} from "lucide-react";
import {
  api,
  type Asset,
  type Video3DAspect,
  type Video3DBgm,
  type Video3DCameraMotion,
  type Video3DProject,
  type Video3DScene,
  type Video3DStyle,
  type Video3DTransition,
  type Video3DVoiceOption,
} from "../lib/api";
import { useVideo3DLive } from "../lib/events";
import { takeVideoHandoff, useVideoHandoff } from "../lib/handoff";
import { IPhoneSimulator, type ReelPlatform } from "../components/preview/IPhoneSimulator";
import { PromptHubModal } from "../components/studio/PromptHubModal";
import {
  AspectPopoverButton,
  AudioVoicePopoverButton,
  CameraMotionPopoverButton,
  PlatformOverlayButton,
  VIDEO_ASPECT_META,
  VideoAdvancedPopoverButton,
} from "../components/studio/StudioControls";
import {
  Button,
  IconButton,
  Menu,
  Popover,
  Segmented,
  Spinner,
  Switch,
  cx,
  inputClass,
  textareaClass,
  toast,
  usePopover,
} from "../components/ui";
import s from "./Video3D.module.css";

type StageMode = "clean" | "iphone" | "split";
type MediaMode = "photo" | "iframe" | "mp4";
type LeftTab = "scenes" | "brief";
type PipelineStep = "script" | "build" | "render" | null;

const ROLE_LABEL: Record<string, string> = {
  hook: "Hook",
  demo: "Demo",
  proof: "Proof",
  cta: "CTA",
};

const PLATFORM_LABEL: Record<ReelPlatform, string> = {
  tiktok: "TikTok",
  reels: "Reels",
  shorts: "Shorts",
};

const STATUS_LABEL: Record<Video3DProject["status"], string> = {
  draft: "Nháp",
  scripting: "Đang viết…",
  scripted: "Có kịch bản",
  generating: "Đang dựng…",
  ready: "Sẵn sàng",
  rendering: "Đang xuất…",
  done: "Hoàn tất",
  failed: "Lỗi",
};

const DEFAULT_VOICES: Video3DVoiceOption[] = [
  { id: "korva:hoang_nam", label: "Hoàng Nam · MC Nam trầm ấm", lang: "vi" },
  { id: "korva:quang_huy", label: "Quang Huy · Nam tin tức rõ nét", lang: "vi" },
  { id: "korva:gia_bao", label: "Gia Bảo · Nam trẻ năng động", lang: "vi" },
  { id: "korva:huu_dat", label: "Hữu Đạt · Nam kể chuyện", lang: "vi" },
  { id: "korva:thanh_phong", label: "Thanh Phong · Nam hiện đại", lang: "vi" },
  { id: "korva:khanh_vy", label: "Khánh Vy · MC Nữ tự nhiên", lang: "vi" },
  { id: "korva:ngoc_huyen", label: "Ngọc Huyền · Nữ review ấm áp", lang: "vi" },
  { id: "korva:bao_kim", label: "Bảo Kim · Nữ truyền cảm", lang: "vi" },
  { id: "korva:phuong_linh", label: "Phương Linh · Nữ trẻ trung", lang: "vi" },
  { id: "korva:quynh_nhu", label: "Quỳnh Như · Nữ nhẹ nhàng", lang: "vi" },
  { id: "none", label: "Không lồng tiếng", lang: "" },
];

const STARTERS_PHOTO: { label: string; aspect: Video3DAspect; name: string; idea: string }[] = [
  {
    label: "Review sản phẩm 20s",
    aspect: "9:16",
    name: "Review sản phẩm",
    idea: "Video review 20 giây giới thiệu sản phẩm nổi bật: Hook nêu vấn đề thực tế, Demo cận cảnh chi tiết chất liệu & cách dùng, Proof kết quả trước/sau rõ rệt, CTA mời xem giỏ hàng.",
  },
  {
    label: "Lookbook thời trang",
    aspect: "3:4",
    name: "Lookbook bộ sưu tập",
    idea: "Video lookbook 20 giây phong cách tối giản ánh sáng tự nhiên: cận chất vải, dáng mặc chuyển động, phối đồ 2 góc máy và lời mời xem chi tiết.",
  },
];

const STARTERS_EDITORIAL: { label: string; aspect: Video3DAspect; name: string; idea: string }[] = [
  {
    label: "Giới thiệu Repo GitHub",
    aspect: "9:16",
    name: "Giới thiệu Repo GitHub",
    idea: "Giới thiệu rõ ràng repo https://github.com/google-research/harness2 cho người mới hiểu: vòng lặp hoạt động, so sánh với cách cũ, số liệu benchmark và 3 điểm áp dụng.",
  },
  {
    label: "Giải thích 1% = ×37",
    aspect: "9:16",
    name: "Quy luật 1% = ×37",
    idea: "Giải thích trực quan quy luật cải thiện 1% mỗi ngày trong 1 năm: 1.01^365 = 37.78 lần so với bỏ cuộc 0.99^365 = 0.03, kèm 3 bước áp dụng.",
  },
];

const WAVE_BARS = [24, 58, 36, 78, 44, 88, 32, 66, 52, 92, 38, 72, 46, 84, 30, 62, 56, 76, 40, 68, 28, 82, 48, 60];

function formatTimecode(sec: number): string {
  const safe = Math.max(0, sec);
  const m = Math.floor(safe / 60);
  const sPart = Math.floor(safe % 60);
  const tenths = Math.floor((safe % 1) * 10);
  return `${m}:${String(sPart).padStart(2, "0")}.${tenths}`;
}

export function Video3D() {
  const { id } = useParams();
  const navigate = useNavigate();

  const [projects, setProjects] = useState<Video3DProject[]>([]);
  const [project, setProject] = useState<Video3DProject | null>(null);
  const [voices, setVoices] = useState<Video3DVoiceOption[]>(DEFAULT_VOICES);
  const [caps, setCaps] = useState({ playwright: true, ffmpeg: true, tts: true });
  const [loading, setLoading] = useState(true);

  const [busy, setBusy] = useState<"pipeline" | "script" | "build" | "audio" | "upload" | "batchImg" | number | null>(null);
  const [pipelineStep, setPipelineStep] = useState<PipelineStep>(null);
  const [stageMode, setStageMode] = useState<StageMode>("split");
  const [reelPlatform, setReelPlatform] = useState<ReelPlatform>("tiktok");
  const [safeZone, setSafeZone] = useState(false);
  const [mediaMode, setMediaMode] = useState<MediaMode>("photo");
  const [leftTab, setLeftTab] = useState<LeftTab>("scenes");
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [promptHubOpen, setPromptHubOpen] = useState(false);
  const [timingOpen, setTimingOpen] = useState(false);
  const [activeSceneIdx, setActiveSceneIdx] = useState(0);

  const [sceneRev, setSceneRev] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [playTime, setPlayTime] = useState(0);
  const [previewingVoiceId, setPreviewingVoiceId] = useState<string | null>(null);

  const iframeRef = useRef<HTMLIFrameElement>(null);
  const assetInputRef = useRef<HTMLInputElement>(null);
  const previewAudioRef = useRef<HTMLAudioElement | null>(null);
  const previewUrlRef = useRef<string | null>(null);
  const handoffSeqRef = useRef(0);
  const sceneMenuPop = usePopover();

  const liveEvent = useVideo3DLive(project?.id);
  const handoffSeq = useVideoHandoff((st) => st.seq);

  const syncProject = useCallback((next: Video3DProject) => {
    setProject(next);
    setProjects((prev) => (prev.some((p) => p.id === next.id) ? prev.map((p) => (p.id === next.id ? next : p)) : [next, ...prev]));
  }, []);

  const chooseInitialMediaMode = useCallback((p: Video3DProject) => {
    if (p.videoUrl) setMediaMode("mp4");
    else if (p.sceneUrl && p.style === "editorial") setMediaMode("iframe");
    else setMediaMode("photo");
  }, []);

  const loadAll = useCallback(async () => {
    try {
      const [meta, list] = await Promise.all([api.video3d.presets(), api.video3d.list()]);
      if (meta.voices?.length) setVoices(meta.voices);
      setCaps({ playwright: meta.playwrightAvailable, ffmpeg: meta.ffmpegAvailable, tts: meta.ttsAvailable });
      setProjects(list);
      const target = id ? list.find((p) => p.id === id) ?? (await api.video3d.get(id).catch(() => null)) : list[0] ?? null;
      if (target) {
        setProject(target);
        setActiveSceneIdx(0);
        setLeftTab(target.script.length > 0 ? "scenes" : "brief");
        chooseInitialMediaMode(target);
      } else {
        setProject(null);
        setLeftTab("brief");
      }
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setLoading(false);
    }
  }, [id, chooseInitialMediaMode]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (handoffSeq === 0 || handoffSeq === handoffSeqRef.current) return;
    const handed = takeVideoHandoff();
    if (!handed.images.length && !handed.prompt) return;
    handoffSeqRef.current = handoffSeq;
    void (async () => {
      try {
        const created = await api.video3d.create({
          name: handed.prompt ? handed.prompt.slice(0, 42) : `Video từ ảnh (${handed.images.length})`,
          idea: handed.prompt ?? "",
          style: "photo_motion",
          aspect: handed.aspect ?? "9:16",
          duration: 20,
          fps: 30,
          assets: handed.images.slice(0, 8).map((a) => a.id),
        });
        syncProject(created);
        setActiveSceneIdx(0);
        setLeftTab("brief");
        setMediaMode("photo");
        navigate(`/video3d/${created.id}`, { replace: true });
        toast(`Đã tạo dự án Ảnh → Motion với ${handed.images.length} ảnh`);
      } catch (e) {
        toast((e as Error).message, { tone: "error" });
      }
    })();
  }, [handoffSeq, syncProject, navigate]);

  useEffect(() => {
    if (!liveEvent || !project || liveEvent.id !== project.id) return;
    setProject((prev) => {
      if (!prev || prev.id !== liveEvent.id) return prev;
      const merged = { ...prev, ...liveEvent } as Video3DProject;
      if (liveEvent.sceneUrl && liveEvent.status === "ready" && prev.status === "generating") {
        setSceneRev((n) => n + 1);
        setMediaMode("iframe");
      }
      if (liveEvent.videoUrl && liveEvent.status === "done" && prev.status === "rendering") {
        setMediaMode("mp4");
      }
      return merged;
    });
    setProjects((prev) => prev.map((p) => (p.id === liveEvent.id ? ({ ...p, ...liveEvent } as Video3DProject) : p)));
    if (liveEvent.status === "done" || liveEvent.status === "failed") {
      setPipelineStep(null);
    }
  }, [liveEvent, project?.id]);

  useEffect(() => {
    const onMessage = (e: MessageEvent) => {
      if (e.data?.type === "video3d:time" && typeof e.data.time === "number") {
        setPlayTime(e.data.time);
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  useEffect(
    () => () => {
      previewAudioRef.current?.pause();
      if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
    },
    [],
  );

  const ensureProject = useCallback(
    async (overrides?: Partial<{ name: string; idea: string; aspect: Video3DAspect; style: Video3DStyle }>): Promise<Video3DProject> => {
      if (project) return project;
      const style = overrides?.style ?? "photo_motion";
      const created = await api.video3d.create({
        name: overrides?.name ?? `Video ${projects.length + 1}`,
        idea: overrides?.idea ?? "",
        style,
        aspect: overrides?.aspect ?? "9:16",
        duration: style === "photo_motion" ? 20 : 45,
        fps: 30,
      });
      syncProject(created);
      navigate(`/video3d/${created.id}`, { replace: true });
      return created;
    },
    [project, projects.length, syncProject, navigate],
  );

  async function createNew(style: Video3DStyle = project?.style ?? "photo_motion") {
    try {
      const created = await api.video3d.create({
        name: `Video ${projects.length + 1}`,
        idea: "",
        style,
        aspect: "9:16",
        duration: style === "photo_motion" ? 20 : 45,
        fps: 30,
      });
      syncProject(created);
      setActiveSceneIdx(0);
      setLeftTab("brief");
      setPlayTime(0);
      setPlaying(false);
      setMediaMode("photo");
      navigate(`/video3d/${created.id}`);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function removeProject() {
    if (!project) return;
    try {
      await api.video3d.delete(project.id, true);
      const next = projects.filter((p) => p.id !== project.id);
      setProjects(next);
      setProject(next[0] ?? null);
      setActiveSceneIdx(0);
      setLeftTab(next[0]?.script.length ? "scenes" : "brief");
      setPlayTime(0);
      setPlaying(false);
      navigate(next[0] ? `/video3d/${next[0].id}` : "/video3d", { replace: true });
      toast("Đã xóa dự án video");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function savePatch(patch: Parameters<typeof api.video3d.patch>[1]) {
    if (!project) return;
    const { assets: _assets, ...rest } = patch;
    void _assets;
    setProject((prev) => (prev ? { ...prev, ...rest } : prev));
    try {
      const updated = await api.video3d.patch(project.id, patch);
      syncProject(updated);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function switchMode(nextStyle: Video3DStyle) {
    if (!project) {
      await createNew(nextStyle);
      return;
    }
    if (project.style === nextStyle) return;
    await savePatch({ style: nextStyle });
    setMediaMode(project.videoUrl ? "mp4" : nextStyle === "editorial" && project.sceneUrl ? "iframe" : "photo");
  }

  async function handleUploadAssets(fileList: FileList | null) {
    if (!fileList?.length) return;
    setBusy("upload");
    try {
      const cur = await ensureProject();
      const uploaded: Asset[] = await api.upload(Array.from(fileList));
      const merged = [...cur.assets.map((a) => a.id), ...uploaded.map((a) => a.id)].slice(0, 8);
      const updated = await api.video3d.patch(cur.id, { assets: merged });
      syncProject(updated);
      toast(`Đã thêm ${uploaded.length} ảnh tham chiếu`);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setBusy(null);
    }
  }

  async function removeAsset(assetId: string) {
    if (!project) return;
    const nextIds = project.assets.filter((a) => a.id !== assetId).map((a) => a.id);
    try {
      const updated = await api.video3d.patch(project.id, { assets: nextIds });
      syncProject(updated);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function handleAudioUpload(files: FileList | null) {
    const file = files?.[0];
    if (!file) return;
    setBusy("audio");
    try {
      const cur = await ensureProject();
      const updated = await api.video3d.uploadAudio(cur.id, file);
      syncProject(updated);
      toast(`Đã tải nhạc nền: ${file.name}`);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setBusy(null);
    }
  }

  async function handlePreviewVoice(voiceId: string) {
    if (voiceId === "none") return;
    setPreviewingVoiceId(voiceId);
    try {
      const blob = await api.video3d.previewVoice({ voice: voiceId, rate: project?.voiceRate ?? "+0%" });
      previewAudioRef.current?.pause();
      if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
      const url = URL.createObjectURL(blob);
      previewUrlRef.current = url;
      const audio = new Audio(url);
      previewAudioRef.current = audio;
      await audio.play();
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setPreviewingVoiceId(null);
    }
  }

  async function applyStarter(chip: { label: string; aspect: Video3DAspect; name: string; idea: string }) {
    try {
      const cur = await ensureProject({ name: chip.name, idea: chip.idea, aspect: chip.aspect });
      const updated = await api.video3d.patch(cur.id, {
        name: cur.idea.trim() ? cur.name : chip.name,
        idea: chip.idea,
        aspect: chip.aspect,
        style: cur.style,
      });
      syncProject(updated);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    }
  }

  async function handleGenerateScript() {
    try {
      const cur = await ensureProject();
      if (!cur.idea.trim()) {
        toast("Nhập brief hoặc ý tưởng video trước", { tone: "error" });
        return;
      }
      setBusy("script");
      setPipelineStep("script");
      await api.video3d.patch(cur.id, {
        name: cur.name,
        idea: cur.idea,
        style: cur.style,
        aspect: cur.aspect,
        duration: cur.duration,
      });
      const updated = await api.video3d.generateScript(cur.id);
      syncProject(updated);
      setActiveSceneIdx(0);
      setLeftTab("scenes");
      setMediaMode("photo");
      toast(`Đã tạo ${updated.script.length} phân cảnh`);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setBusy(null);
      setPipelineStep(null);
    }
  }

  async function handleSceneImage(scene: Video3DScene, opts?: { assetId?: string }) {
    if (!project) return;
    setBusy(scene.index);
    try {
      const updated = await api.video3d.generateSceneImage(project.id, scene.index, {
        assetId: opts?.assetId,
        prompt: opts?.assetId ? undefined : scene.imagePrompt || scene.visual || project.idea,
        size: "1k",
        quality: "standard",
      });
      syncProject(updated);
      setMediaMode("photo");
      toast(opts?.assetId ? `Đã gán ảnh gốc cho cảnh ${scene.index}` : `Đã tạo ảnh cho cảnh ${scene.index}`);
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setBusy(null);
    }
  }

  async function handleBatchSceneImages() {
    if (!project || !project.script.length) return;
    setBusy("batchImg");
    try {
      const updated = await api.video3d.generateAllSceneImages(project.id, { onlyMissing: true, size: "1k", quality: "standard" });
      syncProject(updated);
      setMediaMode("photo");
      toast("Đã tạo xong ảnh phân cảnh còn thiếu");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setBusy(null);
    }
  }

  async function handleBuildPreview() {
    if (!project) return;
    if (!project.script.length) {
      toast("Hãy tạo hoặc thêm ít nhất 1 phân cảnh trước", { tone: "error" });
      return;
    }
    setBusy("build");
    setPipelineStep("build");
    try {
      await api.video3d.patch(project.id, {
        style: project.style,
        aspect: project.aspect,
        duration: project.duration,
        fps: project.fps,
        hud: project.hud,
        captions: project.captions,
        script: project.script,
      });
      const built = await api.video3d.generateScene(project.id);
      syncProject(built);
      setSceneRev((n) => n + 1);
      setMediaMode("iframe");
      setPlayTime(0);
      setPlaying(false);
      toast("Đã dựng bản xem trước mượt 30fps");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
    } finally {
      setBusy(null);
      setPipelineStep(null);
    }
  }

  const handleRenderVideo = useCallback(async () => {
    if (busy || (project && ["scripting", "generating", "rendering"].includes(project.status))) return;
    try {
      const cur = await ensureProject();
      if (!cur.idea.trim() && !cur.script.length) {
        toast("Nhập brief hoặc chọn mẫu trước", { tone: "error" });
        return;
      }
      if (!caps.playwright || !caps.ffmpeg) {
        toast("Cần Playwright Chromium và FFmpeg trong container để xuất MP4", { tone: "error" });
        return;
      }
      setBusy("pipeline");
      let latest = await api.video3d.patch(cur.id, {
        name: cur.name,
        idea: cur.idea,
        style: cur.style,
        aspect: cur.aspect,
        duration: cur.duration,
        fps: cur.fps,
        voice: cur.voice,
        voiceRate: cur.voiceRate,
        bgm: cur.bgm,
        hud: cur.hud,
        captions: cur.captions,
        folder: cur.folder,
        script: cur.script,
      });
      syncProject(latest);

      if (!latest.script.length) {
        setPipelineStep("script");
        latest = await api.video3d.generateScript(latest.id);
        syncProject(latest);
        setLeftTab("scenes");
      }

      setPipelineStep("build");
      latest = await api.video3d.generateScene(latest.id);
      syncProject(latest);
      setSceneRev((n) => n + 1);
      setPlayTime(0);
      setPlaying(false);

      setPipelineStep("render");
      latest = await api.video3d.render(latest.id);
      syncProject(latest);
      setMediaMode("mp4");
      toast("Đang xuất video MP4 kèm giọng KorvaTTS & SFX…");
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
      setPipelineStep(null);
    } finally {
      setBusy(null);
    }
  }, [busy, project, ensureProject, caps.playwright, caps.ffmpeg, syncProject]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        if (document.querySelector('[aria-modal="true"]')) return;
        e.preventDefault();
        void handleRenderVideo();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [handleRenderVideo]);

  function updateSceneLocal(idx: number, patch: Partial<Video3DScene>) {
    if (!project) return;
    const next = project.script.map((sc, i) => (i === idx ? { ...sc, ...patch } : sc));
    setProject({ ...project, script: next });
  }

  function commitScenes(next: Video3DScene[]) {
    const reindexed = next.map((sc, i) => ({ ...sc, index: i + 1 }));
    void savePatch({ script: reindexed });
  }

  function addScene() {
    if (!project) return;
    const lastEnd = project.script.length ? project.script[project.script.length - 1].end : 0;
    const nextEnd = Math.min(Math.max(project.duration, lastEnd + 4), lastEnd + 4);
    const created: Video3DScene = {
      index: project.script.length + 1,
      sceneRole: project.script.length === 0 ? "hook" : "demo",
      title: `Cảnh ${project.script.length + 1}`,
      start: Number(lastEnd.toFixed(1)),
      end: Number(nextEnd.toFixed(1)),
      camera: "Push-in mượt",
      visual: "Cận cảnh sản phẩm với ánh sáng studio",
      caption: "Tiêu đề ngắn gọn",
      voiceover: "",
      imagePrompt: project.idea,
      cameraMotion: "push",
      transition: "fade",
      ctaText: "",
      motion: "Smooth ease-out",
    };
    const next = [...project.script, created];
    setActiveSceneIdx(next.length - 1);
    setLeftTab("scenes");
    commitScenes(next);
  }

  function moveScene(idx: number, delta: -1 | 1) {
    if (!project) return;
    const target = idx + delta;
    if (target < 0 || target >= project.script.length) return;
    const next = [...project.script];
    const [item] = next.splice(idx, 1);
    next.splice(target, 0, item);
    setActiveSceneIdx(target);
    commitScenes(next);
  }

  function duplicateScene(idx: number) {
    if (!project) return;
    const src = project.script[idx];
    if (!src) return;
    const next = [...project.script];
    next.splice(idx + 1, 0, { ...src, title: `${src.title} (bản sao)` });
    setActiveSceneIdx(idx + 1);
    commitScenes(next);
  }

  function deleteScene(idx: number) {
    if (!project) return;
    const next = project.script.filter((_, i) => i !== idx);
    setActiveSceneIdx(Math.max(0, Math.min(activeSceneIdx, next.length - 1)));
    commitScenes(next);
  }

  function postPreview(msg: { type: "play" | "pause" | "seek"; time?: number }) {
    iframeRef.current?.contentWindow?.postMessage(msg, "*");
  }

  function togglePlay() {
    const next = !playing;
    setPlaying(next);
    postPreview({ type: next ? "play" : "pause" });
  }

  function seekTo(t: number) {
    setPlaying(false);
    setPlayTime(t);
    postPreview({ type: "seek", time: t });
  }

  if (loading) {
    return (
      <div className={s.loadingState}>
        <Spinner size={24} />
      </div>
    );
  }

  const isBusyStatus = project ? ["scripting", "generating", "rendering"].includes(project.status) : false;
  const isWorking = Boolean(busy === "pipeline" || busy === "script" || busy === "build" || isBusyStatus);
  const currentStyle: Video3DStyle = project?.style ?? "photo_motion";
  const currentAspect: Video3DAspect = project?.aspect ?? "9:16";
  const aspectRatioCss = VIDEO_ASPECT_META.find((a) => a.value === currentAspect)?.w
    ? `${VIDEO_ASPECT_META.find((a) => a.value === currentAspect)!.w} / ${VIDEO_ASPECT_META.find((a) => a.value === currentAspect)!.h}`
    : "9 / 16";
  const activeScene = project?.script[activeSceneIdx] ?? project?.script[0] ?? null;
  const maxDuration = Math.max(project?.duration ?? 20, project?.script.at(-1)?.end ?? 0, 1);

  const fallbackImgUrl =
    activeScene?.imageUrl ||
    (project?.assets.length ? project.assets[activeSceneIdx % project.assets.length]?.url : null) ||
    null;

  const activeStep: PipelineStep =
    pipelineStep ??
    (project?.status === "scripting"
      ? "script"
      : project?.status === "generating"
        ? "build"
        : project?.status === "rendering"
          ? "render"
          : null);

  const renderMediaElement = (inPhone: boolean) => {
    if (mediaMode === "mp4" && project?.videoUrl) {
      return (
        <video
          src={project.videoUrl}
          className={s.stageMedia}
          controls={!inPhone}
          muted={inPhone}
          loop
          playsInline
        />
      );
    }
    if (mediaMode === "iframe" && project?.sceneUrl) {
      return (
        <iframe
          ref={inPhone ? undefined : iframeRef}
          src={`${project.sceneUrl}?v=${sceneRev}`}
          title="Xem trước cảnh video"
          className={s.stageIframe}
        />
      );
    }
    if (currentStyle === "photo_motion" && fallbackImgUrl) {
      const motion = activeScene?.cameraMotion ?? "push";
      return (
        <div className={s.photoPreviewWrap}>
          <img
            src={fallbackImgUrl}
            alt={activeScene?.title || "Ảnh phân cảnh"}
            className={cx(
              s.photoPreviewImg,
              motion === "push" && s.motionPush,
              motion === "orbit" && s.motionOrbit,
              motion === "handheld" && s.motionHandheld,
              motion === "parallax" && s.motionParallax,
            )}
          />
          <div className={s.photoPreviewScrim} aria-hidden="true" />
          <div className={s.photoPreviewText}>
            {activeScene?.caption && <strong>{activeScene.caption}</strong>}
            {activeScene?.ctaText && <span className={s.photoPreviewCta}>{activeScene.ctaText}</span>}
          </div>
        </div>
      );
    }
    return (
      <div className={s.stageEmpty}>
        <Clapperboard size={26} aria-hidden="true" />
        <strong>{currentStyle === "photo_motion" ? "Thêm ảnh hoặc tạo ảnh phân cảnh" : "Bấm Tạo kịch bản hoặc Dựng preview"}</strong>
        <span>Hỗ trợ 6 tỷ lệ, giọng KorvaTTS tiếng Việt và xuất MP4 cục bộ.</span>
      </div>
    );
  };

  const cleanSlot = (
    <div className={s.cleanFrame} style={{ aspectRatio: aspectRatioCss }}>
      {renderMediaElement(false)}
    </div>
  );

  const voiceLabel = voices.find((v) => v.id === (project?.voice ?? "korva:hoang_nam"))?.label.split(" · ")[0] ?? "KorvaTTS";
  const bgmLabel =
    project?.bgm === "upbeat" ? "Sôi động" : project?.bgm === "ambient" ? "Êm dịu" : project?.bgm === "custom" ? "MP3 riêng" : "Tắt nhạc";

  return (
    <div className={s.page}>
      {/* SINGLE UNIFIED 48PX STUDIO HEADER */}
      <header className={s.topbar}>
        <div className={s.topLeft}>
          <PlatformOverlayButton
            icon={<Clapperboard size={13} aria-hidden="true" />}
            label={project?.name || "Dự án video"}
            placement="bottom-start"
            width={256}
          >
            {(close) => (
              <div className={s.projMenu}>
                <div className={s.projList}>
                  {projects.length === 0 && <div className={s.projEmpty}>Chưa có dự án nào</div>}
                  {projects.map((p) => {
                    const selected = p.id === project?.id;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        className={cx(s.projRow, selected && s.projRowOn)}
                        onClick={() => {
                          setProject(p);
                          setActiveSceneIdx(0);
                          setLeftTab(p.script.length > 0 ? "scenes" : "brief");
                          chooseInitialMediaMode(p);
                          navigate(`/video3d/${p.id}`);
                          close();
                        }}
                      >
                        <span className={s.projRowTitle}>{p.name}</span>
                        {selected && <Check size={14} aria-hidden="true" />}
                      </button>
                    );
                  })}
                </div>
                <div className={s.projDivider} />
                <button
                  type="button"
                  className={s.projAction}
                  onClick={() => {
                    close();
                    void createNew();
                  }}
                >
                  <Plus size={14} aria-hidden="true" /> Dự án mới
                </button>
                {project && (
                  <button
                    type="button"
                    className={cx(s.projAction, s.projDanger)}
                    onClick={() => {
                      close();
                      void removeProject();
                    }}
                  >
                    <Trash2 size={14} aria-hidden="true" /> Xóa dự án hiện tại
                  </button>
                )}
              </div>
            )}
          </PlatformOverlayButton>

          <Segmented<Video3DStyle>
            label="Chế độ video"
            value={currentStyle}
            onChange={(next) => void switchMode(next)}
            options={[
              { value: "photo_motion", label: "Ảnh → Motion" },
              { value: "editorial", label: "3D Explainer" },
            ]}
          />
        </div>

        <div className={s.topCenter}>
          <Segmented<StageMode>
            label="Bố cục xem"
            value={stageMode}
            onChange={setStageMode}
            options={[
              { value: "clean", label: "Clip" },
              { value: "iphone", label: "iPhone" },
              { value: "split", label: "Song song" },
            ]}
          />
          {stageMode !== "clean" && (
            <PlatformOverlayButton
              icon={<Smartphone size={13} aria-hidden="true" />}
              label={`${PLATFORM_LABEL[reelPlatform]}${safeZone ? " · Safe" : ""}`}
              placement="bottom-start"
              width={220}
            >
              {() => (
                <div className={s.overlayPop}>
                  <div className={s.overlayLabel}>Giao diện nền tảng</div>
                  <div className={s.platformStack}>
                    {(["tiktok", "reels", "shorts"] as ReelPlatform[]).map((p) => (
                      <button
                        key={p}
                        type="button"
                        className={cx(s.platformRow, reelPlatform === p && s.platformRowOn)}
                        onClick={() => setReelPlatform(p)}
                      >
                        <span>{PLATFORM_LABEL[p]}</span>
                        {reelPlatform === p && <Check size={13} aria-hidden="true" />}
                      </button>
                    ))}
                  </div>
                  <div className={s.projDivider} />
                  <div className={s.switchRow}>
                    <span className={s.switchLabel}>Lưới Safe zone</span>
                    <Switch checked={safeZone} onChange={setSafeZone} label="Hiện Safe zone" />
                  </div>
                </div>
              )}
            </PlatformOverlayButton>
          )}
        </div>

        <div className={s.topRight}>
          {project && (project.status === "failed" || isBusyStatus) && (
            <span
              className={cx(
                s.statusBadge,
                project.status === "failed" ? s.statusFailed : s.statusBusy,
              )}
            >
              {isBusyStatus && <Spinner size={11} />}
              {activeStep === "render" ? `${Math.round((project.progress ?? 0) * 100)}%` : STATUS_LABEL[project.status]}
            </span>
          )}
          {project?.videoUrl && (
            <a className={s.downloadLink} href={project.videoUrl} download>
              <Download size={14} aria-hidden="true" />
              <span>Tải MP4</span>
            </a>
          )}
          <Button
            size="sm"
            variant="ghost"
            icon={<BookOpen size={14} aria-hidden="true" />}
            onClick={() => setPromptHubOpen(true)}
          >
            Mẫu
          </Button>
          <IconButton
            label={inspectorOpen ? "Ẩn chi tiết cảnh" : "Hiện chi tiết cảnh"}
            active={inspectorOpen}
            small
            onClick={() => setInspectorOpen((v) => !v)}
          >
            <PanelRight size={16} aria-hidden="true" />
          </IconButton>
          <Button
            size="sm"
            variant="primary"
            className={s.renderCta}
            loading={busy === "pipeline" || project?.status === "rendering"}
            disabled={isWorking}
            icon={<Sparkles size={13} aria-hidden="true" />}
            onClick={() => void handleRenderVideo()}
          >
            Xuất MP4
          </Button>
        </div>
      </header>

      {/* Main Studio Body */}
      <div className={cx(s.workbench, !inspectorOpen && s.workbenchNoInspector)}>
        {/* LEFT PANE: Clean 2-Tab Switcher (Phân cảnh | Ý tưởng & Ảnh) */}
        <aside className={s.leftPane} aria-label="Phân cảnh và nguyên liệu">
          <div className={s.leftTabs}>
            <button
              type="button"
              className={cx(s.leftTab, leftTab === "scenes" && s.leftTabOn)}
              onClick={() => setLeftTab("scenes")}
            >
              Phân cảnh {project?.script.length ? `(${project.script.length})` : ""}
            </button>
            <button
              type="button"
              className={cx(s.leftTab, leftTab === "brief" && s.leftTabOn)}
              onClick={() => setLeftTab("brief")}
            >
              Ý tưởng &amp; Ảnh
            </button>
          </div>

          <div className={s.leftScroll}>
            {leftTab === "brief" ? (
              <>
                <section className={s.section}>
                  <div className={s.sectionHead}>
                    <h2 className={s.sectionTitle}>Ảnh sản phẩm / tham chiếu</h2>
                    <span className={s.lockBadge}>
                      <Lock size={10} aria-hidden="true" /> Khóa
                    </span>
                  </div>
                  <div className={s.assetGrid}>
                    {(project?.assets ?? []).map((asset) => (
                      <div key={asset.id} className={s.assetItem}>
                        <img src={asset.thumb || asset.url} alt={asset.name} />
                        <button
                          type="button"
                          className={s.assetRemove}
                          aria-label={`Gỡ ảnh ${asset.name}`}
                          onClick={() => void removeAsset(asset.id)}
                        >
                          <X size={10} aria-hidden="true" />
                        </button>
                      </div>
                    ))}
                    {(project?.assets.length ?? 0) < 8 && (
                      <button
                        type="button"
                        className={s.assetAdd}
                        disabled={busy === "upload"}
                        aria-label="Thêm ảnh tham chiếu"
                        onClick={() => assetInputRef.current?.click()}
                      >
                        {busy === "upload" ? <Spinner size={14} /> : <ImagePlus size={15} aria-hidden="true" />}
                        <span>Thêm</span>
                      </button>
                    )}
                  </div>
                </section>

                <section className={s.section}>
                  <label className={s.sectionTitle} htmlFor="video-brief">
                    Brief / Ý tưởng
                  </label>
                  <textarea
                    id="video-brief"
                    className={cx(textareaClass, s.briefInput)}
                    rows={5}
                    placeholder={
                      currentStyle === "photo_motion"
                        ? "Mô tả sản phẩm, điểm nổi bật, khách hàng mục tiêu…"
                        : "Dán link repo GitHub hoặc chủ đề cần giải thích…"
                    }
                    value={project?.idea ?? ""}
                    onChange={(e) => {
                      const val = e.target.value;
                      if (project) setProject({ ...project, idea: val });
                      else void ensureProject({ idea: val });
                    }}
                    onBlur={() => {
                      if (project) void savePatch({ idea: project.idea });
                    }}
                  />
                  <div className={s.starterRow}>
                    {(currentStyle === "photo_motion" ? STARTERS_PHOTO : STARTERS_EDITORIAL).map((chip) => (
                      <button key={chip.label} type="button" className={s.starterChip} onClick={() => void applyStarter(chip)}>
                        {chip.label}
                      </button>
                    ))}
                    <button type="button" className={s.starterChip} onClick={() => setPromptHubOpen(true)}>
                      Kho mẫu có ảnh/video →
                    </button>
                  </div>
                  <Button
                    size="sm"
                    variant="primary"
                    loading={busy === "script"}
                    disabled={isWorking}
                    icon={<Wand2 size={14} aria-hidden="true" />}
                    onClick={() => void handleGenerateScript()}
                  >
                    Tạo kịch bản
                  </Button>
                </section>
              </>
            ) : (
              <section className={s.section}>
                <div className={s.sectionHead}>
                  <button type="button" className={s.textBtn} onClick={addScene}>
                    + Thêm cảnh
                  </button>
                  {currentStyle === "photo_motion" && (project?.script.length ?? 0) > 0 && (
                    <button
                      type="button"
                      className={s.textBtn}
                      disabled={isWorking || busy === "batchImg"}
                      onClick={() => void handleBatchSceneImages()}
                    >
                      {busy === "batchImg" ? "Đang tạo…" : "Tạo ảnh thiếu"}
                    </button>
                  )}
                </div>

                <div className={s.sceneList}>
                  {(project?.script ?? []).map((sc, idx) => {
                    const role = ROLE_LABEL[sc.sceneRole || ""] || sc.layout || `Cảnh ${sc.index}`;
                    const thumb =
                      sc.imageThumbUrl || sc.imageUrl || (project?.assets[idx % Math.max(1, project.assets.length)]?.thumb ?? null);
                    const selected = idx === activeSceneIdx;
                    return (
                      <button
                        key={`${sc.index}-${idx}`}
                        type="button"
                        className={cx(s.sceneCard, selected && s.sceneSelected)}
                        onClick={() => {
                          setActiveSceneIdx(idx);
                          seekTo(sc.start);
                        }}
                      >
                        <div className={s.sceneThumb}>
                          {thumb ? <img src={thumb} alt="" /> : <span>{sc.index}</span>}
                        </div>
                        <div className={s.sceneInfo}>
                          <div className={s.sceneMeta}>
                            <span className={s.roleTag}>{role}</span>
                            <span className={s.sceneDur}>{(sc.end - sc.start).toFixed(1)}s</span>
                          </div>
                          <strong className={s.sceneTitle}>{sc.title}</strong>
                        </div>
                      </button>
                    );
                  })}
                  {!(project?.script.length ?? 0) && (
                    <div className={s.emptyNote}>
                      Chưa có phân cảnh. Chuyển sang tab <strong>Ý tưởng &amp; Ảnh</strong> để tạo kịch bản tự động.
                    </div>
                  )}
                </div>
              </section>
            )}
          </div>

          <input
            ref={assetInputRef}
            type="file"
            accept="image/*"
            multiple
            hidden
            onChange={(e) => {
              void handleUploadAssets(e.target.files);
              e.target.value = "";
            }}
          />
        </aside>

        {/* CENTER PANE: Pure Matte Cinema Stage */}
        <section className={s.centerPane} aria-label="Khung dựng video">
          {(project?.videoUrl || project?.sceneUrl) && (
            <div className={s.stageFloatSwitch}>
              <Segmented<MediaMode>
                label="Nguồn hiển thị"
                value={mediaMode}
                onChange={setMediaMode}
                options={[
                  ...(currentStyle === "photo_motion" ? [{ value: "photo" as const, label: "Ảnh cảnh" }] : []),
                  ...(project?.sceneUrl ? [{ value: "iframe" as const, label: "Preview" }] : []),
                  ...(project?.videoUrl ? [{ value: "mp4" as const, label: "MP4" }] : []),
                ]}
              />
            </div>
          )}

          <div className={s.stageViewport}>
            {stageMode === "clean" && cleanSlot}
            {stageMode === "iphone" && (
              <IPhoneSimulator
                mode="reel"
                platform={reelPlatform}
                aspect={currentAspect}
                safeZone={safeZone}
                scrollable
                mediaSlot={renderMediaElement(true)}
                caption={activeScene?.caption || project?.name || ""}
                ctaText={activeScene?.ctaText || ""}
                musicLabel={`${voiceLabel} · ${bgmLabel}`}
              />
            )}
            {stageMode === "split" && (
              <div className={s.splitStage}>
                <div className={s.splitClean}>{cleanSlot}</div>
                <div className={s.splitPhone}>
                  <IPhoneSimulator
                    mode="reel"
                    platform={reelPlatform}
                    aspect={currentAspect}
                    safeZone={safeZone}
                    scrollable={false}
                    mediaSlot={renderMediaElement(true)}
                    caption={activeScene?.caption || project?.name || ""}
                    ctaText={activeScene?.ctaText || ""}
                    musicLabel={`${voiceLabel} · ${bgmLabel}`}
                  />
                </div>
              </div>
            )}
          </div>
          {project?.error && <div className={s.errorBanner}>{project.error}</div>}
        </section>

        {/* RIGHT PANE: Focused Collapsible Scene Inspector */}
        {inspectorOpen && (
          <aside className={s.rightPane} aria-label="Chi tiết phân cảnh">
            <div className={s.rightScroll}>
              {activeScene ? (
                <section className={s.section}>
                  <div className={s.sectionHead}>
                    <h2 className={s.sectionTitle}>
                      Cảnh {activeScene.index} · {ROLE_LABEL[activeScene.sceneRole || ""] || activeScene.layout || "Scene"}
                    </h2>
                    <div className={s.headActions}>
                      <button
                        type="button"
                        className={s.timingPill}
                        onClick={() => setTimingOpen((v) => !v)}
                        title="Chỉnh mốc thời gian cảnh"
                      >
                        {activeScene.start.toFixed(1)}s → {activeScene.end.toFixed(1)}s
                      </button>
                      <IconButton ref={sceneMenuPop.anchor} label="Tác vụ phân cảnh" small onClick={sceneMenuPop.toggle}>
                        <MoreHorizontal size={15} aria-hidden="true" />
                      </IconButton>
                    </div>
                    <Popover anchor={sceneMenuPop.anchor} open={sceneMenuPop.open} onClose={sceneMenuPop.close} placement="bottom-end" width={188}>
                      <Menu
                        onDone={sceneMenuPop.close}
                        items={[
                          { label: "Di chuyển lên", icon: <ArrowUp size={14} />, onSelect: () => moveScene(activeSceneIdx, -1) },
                          { label: "Di chuyển xuống", icon: <ArrowDown size={14} />, onSelect: () => moveScene(activeSceneIdx, 1) },
                          { label: "Nhân bản cảnh", icon: <Copy size={14} />, onSelect: () => duplicateScene(activeSceneIdx) },
                          { label: "Xóa cảnh", icon: <Trash2 size={14} />, danger: true, separatorBefore: true, onSelect: () => deleteScene(activeSceneIdx) },
                        ]}
                      />
                    </Popover>
                  </div>

                  {timingOpen && (
                    <div className={s.gridTwo}>
                      <label className={s.fieldLabel}>
                        Bắt đầu (s)
                        <input
                          type="number"
                          step="0.5"
                          min="0"
                          className={inputClass}
                          value={activeScene.start}
                          onChange={(e) => updateSceneLocal(activeSceneIdx, { start: Number(e.target.value) })}
                          onBlur={() => project && void savePatch({ script: project.script })}
                        />
                      </label>
                      <label className={s.fieldLabel}>
                        Kết thúc (s)
                        <input
                          type="number"
                          step="0.5"
                          min="0.5"
                          className={inputClass}
                          value={activeScene.end}
                          onChange={(e) => updateSceneLocal(activeSceneIdx, { end: Number(e.target.value) })}
                          onBlur={() => project && void savePatch({ script: project.script })}
                        />
                      </label>
                    </div>
                  )}

                  {currentStyle === "photo_motion" && (
                    <>
                      <div className={s.inspectorPreview}>
                        {fallbackImgUrl ? <img src={fallbackImgUrl} alt={activeScene.title} /> : <span>Chưa có ảnh</span>}
                        <Button
                          size="sm"
                          variant="primary"
                          className={s.previewGenBtn}
                          loading={busy === activeScene.index}
                          disabled={isWorking}
                          icon={<Sparkles size={12} aria-hidden="true" />}
                          onClick={() => void handleSceneImage(activeScene)}
                        >
                          Tạo ảnh cảnh
                        </Button>
                      </div>

                      {(project?.assets.length ?? 0) > 0 && (
                        <div className={s.quickAssign}>
                          <span>Gán ảnh gốc ($0)</span>
                          <div className={s.quickRow}>
                            {project!.assets.map((asset, i) => (
                              <button
                                key={asset.id}
                                type="button"
                                className={cx(s.quickThumb, activeScene.imageAssetId === asset.id && s.quickThumbOn)}
                                aria-label={`Gán ảnh gốc ${i + 1}`}
                                onClick={() => void handleSceneImage(activeScene, { assetId: asset.id })}
                              >
                                <img src={asset.thumb || asset.url} alt="" />
                              </button>
                            ))}
                          </div>
                        </div>
                      )}

                      <div className={s.fieldLabel}>
                        Chuyển động &amp; chuyển cảnh
                        <CameraMotionPopoverButton
                          cameraMotion={activeScene.cameraMotion ?? "push"}
                          transition={activeScene.transition ?? "fade"}
                          placement="bottom-end"
                          onChange={(patch: { cameraMotion?: Video3DCameraMotion; transition?: Video3DTransition }) => {
                            const next = project!.script.map((sc, i) => (i === activeSceneIdx ? { ...sc, ...patch } : sc));
                            void savePatch({ script: next });
                          }}
                        />
                      </div>

                      <label className={s.fieldLabel}>
                        Prompt ảnh phân cảnh
                        <textarea
                          className={cx(textareaClass, s.fieldInput)}
                          rows={2}
                          value={activeScene.imagePrompt ?? ""}
                          onChange={(e) => updateSceneLocal(activeSceneIdx, { imagePrompt: e.target.value })}
                          onBlur={() => project && void savePatch({ script: project.script })}
                        />
                      </label>
                    </>
                  )}

                  <label className={s.fieldLabel}>
                    Phụ đề màn hình
                    <input
                      className={inputClass}
                      value={activeScene.caption}
                      onChange={(e) => updateSceneLocal(activeSceneIdx, { caption: e.target.value })}
                      onBlur={() => project && void savePatch({ script: project.script })}
                    />
                  </label>

                  <label className={s.fieldLabel}>
                    Lời thoại MC
                    <textarea
                      className={cx(textareaClass, s.fieldInput)}
                      rows={4}
                      value={activeScene.voiceover ?? ""}
                      onChange={(e) => updateSceneLocal(activeSceneIdx, { voiceover: e.target.value })}
                      onBlur={() => project && void savePatch({ script: project.script })}
                    />
                  </label>

                  {currentStyle === "photo_motion" && (
                    <label className={s.fieldLabel}>
                      Nhãn CTA
                      <input
                        className={inputClass}
                        value={activeScene.ctaText ?? ""}
                        placeholder="Ví dụ: Xem giỏ hàng ngay…"
                        onChange={(e) => updateSceneLocal(activeSceneIdx, { ctaText: e.target.value })}
                        onBlur={() => project && void savePatch({ script: project.script })}
                      />
                    </label>
                  )}
                </section>
              ) : (
                <div className={s.emptyNote}>Chọn một phân cảnh để tinh chỉnh chi tiết.</div>
              )}
            </div>
          </aside>
        )}
      </div>

      {/* SLEEK NLE MULTITRACK TIMELINE DOCK WITH GLOBAL SINGLE-BUTTON CAPSULES */}
      <footer className={s.timelineDock} aria-label="Timeline và thiết lập video">
        <div className={s.timelineHead}>
          <div className={s.timelineLeft}>
            <button
              type="button"
              className={s.playCircle}
              aria-label={playing ? "Tạm dừng" : "Phát xem trước"}
              disabled={!project?.sceneUrl}
              onClick={togglePlay}
            >
              {playing ? <Pause size={13} aria-hidden="true" /> : <Play size={13} aria-hidden="true" />}
            </button>
            <span className={s.timecode}>
              {formatTimecode(playTime)} / {formatTimecode(maxDuration)}
            </span>
            <input
              type="range"
              aria-label="Tua thời gian"
              className={s.scrubber}
              min={0}
              max={maxDuration}
              step={0.1}
              value={Math.min(playTime, maxDuration)}
              disabled={!project?.sceneUrl}
              onChange={(e) => seekTo(Number(e.target.value))}
            />
          </div>

          <div className={s.timelineControls}>
            <AspectPopoverButton<Video3DAspect>
              value={currentAspect}
              options={VIDEO_ASPECT_META}
              placement="top-end"
              title="Tỷ lệ khung hình video"
              onChange={(aspect) => void savePatch({ aspect })}
            />
            <AudioVoicePopoverButton
              voices={voices}
              voice={project?.voice ?? "korva:hoang_nam"}
              voiceRate={project?.voiceRate ?? "+0%"}
              bgm={project?.bgm ?? "ambient"}
              previewingVoiceId={previewingVoiceId}
              uploadingAudio={busy === "audio"}
              placement="top-end"
              onVoiceChange={(voice) => void savePatch({ voice })}
              onRateChange={(voiceRate) => void savePatch({ voiceRate })}
              onBgmChange={(bgm: Video3DBgm) => void savePatch({ bgm })}
              onPreviewVoice={(vId) => void handlePreviewVoice(vId)}
              onUploadAudio={(files) => void handleAudioUpload(files)}
            />
            <VideoAdvancedPopoverButton
              duration={project?.duration ?? 20}
              fps={project?.fps ?? 30}
              hud={project?.hud ?? false}
              captions={project?.captions ?? false}
              folder={project?.folder ?? null}
              placement="top-end"
              onDurationDraft={(duration) => project && setProject({ ...project, duration })}
              onSave={(patch) => void savePatch(patch)}
            />
            <Button
              size="sm"
              variant="secondary"
              loading={busy === "build"}
              disabled={isWorking || !(project?.script.length ?? 0)}
              icon={<Film size={13} aria-hidden="true" />}
              onClick={() => void handleBuildPreview()}
            >
              Dựng preview
            </Button>
          </div>
        </div>

        <div className={s.timelineTrack}>
          {(project?.script ?? []).map((sc, idx) => {
            const dur = Math.max(0.5, sc.end - sc.start);
            const thumb = sc.imageThumbUrl || sc.imageUrl || (project?.assets[idx % Math.max(1, project.assets.length)]?.thumb ?? null);
            return (
              <div key={`${sc.index}-${idx}`} className={s.clipGroup} style={{ flex: `${dur} 0 132px` }}>
                <button
                  type="button"
                  aria-current={idx === activeSceneIdx ? "true" : undefined}
                  className={cx(s.tlClip, sc.imageAssetId && s.tlClipReady)}
                  onClick={() => {
                    setActiveSceneIdx(idx);
                    seekTo(sc.start);
                  }}
                >
                  {thumb && <img src={thumb} alt="" />}
                  <div className={s.tlClipInfo}>
                    <strong>{sc.title}</strong>
                    <span>
                      {dur.toFixed(1)}s · {sc.cameraMotion ?? "push"}
                    </span>
                  </div>
                </button>
                {idx < (project?.script.length ?? 0) - 1 && <span className={s.tlTrans}>{sc.transition ?? "fade"}</span>}
              </div>
            );
          })}
        </div>

        <div className={s.audioLane}>
          <div className={s.audioMeta}>
            <Volume2 size={11} aria-hidden="true" />
            <span>{voiceLabel}</span>
            <span className={s.dotSep}>·</span>
            <Music2 size={11} aria-hidden="true" />
            <span>{bgmLabel}</span>
          </div>
          <div className={s.waveform} aria-hidden="true">
            {WAVE_BARS.map((h, i) => (
              <span key={i} style={{ height: `${h}%` }} />
            ))}
          </div>
        </div>
      </footer>

      <PromptHubModal
        open={promptHubOpen}
        onClose={() => setPromptHubOpen(false)}
        attachedImages={project?.assets ?? []}
        defaultMediaType="video"
        onApplyPrompt={(nextPrompt, nextAspect) => {
          const validAspects: Video3DAspect[] = ["9:16", "1:1", "4:5", "3:4", "4:3", "16:9"];
          const mappedAspect =
            nextAspect && validAspects.includes(nextAspect as Video3DAspect) ? (nextAspect as Video3DAspect) : undefined;
          setLeftTab("brief");
          void (async () => {
            try {
              const cur = await ensureProject({ idea: nextPrompt, aspect: mappedAspect });
              const patched = await api.video3d.patch(cur.id, {
                idea: nextPrompt,
                ...(mappedAspect ? { aspect: mappedAspect } : {}),
              });
              syncProject(patched);
            } catch (e) {
              toast((e as Error).message, { tone: "error" });
            }
          })();
        }}
      />
    </div>
  );
}
