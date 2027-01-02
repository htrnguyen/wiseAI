import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  Copy,
  Eye,
  EyeOff,
  Image as ImageIcon,
  KeyRound,
  MessageSquareText,
  PlugZap,
  RefreshCw,
  Search,
  Trash2,
  Video,
  Zap,
} from "lucide-react";
import {
  api,
  type EndpointKind,
  type EndpointStatus,
  type ProviderMode,
  type ProviderModels,
  type ProviderStatus,
} from "../lib/api";
import { useLive } from "../lib/events";
import { Button, Field, IconButton, Modal, Segmented, cx, inputClass, selectClass, toast } from "./ui";
import s from "./ProviderModal.module.css";

const PROVIDER_MODES: { value: ProviderMode; label: string; hint: string }[] = [
  { value: "auto", label: "Auto / OpenAI-compatible", hint: "Uses LiteLLM prefix routing, or OpenAI-compatible when Base URL is set." },
  { value: "custom_openai", label: "Custom OpenAI-compatible gateway", hint: "Routes via OpenAI protocol to your Base URL." },
  { value: "openai", label: "OpenAI", hint: "Official OpenAI API." },
  { value: "gemini", label: "Google Gemini", hint: "Google AI Studio / Gemini models via LiteLLM." },
  { value: "openrouter", label: "OpenRouter", hint: "OpenRouter API via LiteLLM." },
  { value: "azure", label: "Azure OpenAI", hint: "Azure OpenAI endpoint (requires Base URL)." },
];

const ENDPOINT_LABEL: Record<EndpointKind, string> = {
  llm: "LLM",
  image: "Image",
  video: "Video",
};

const XAH_VIDEO_PRESET = {
  providerMode: "custom_openai" as ProviderMode,
  apiBase: "https://api.xah.io/v2",
  model: "darlack13/Veo-3.1-Lite-720p-8s",
};

const MAX_VISIBLE_MODELS = 120;

interface EndpointDraft {
  providerMode: ProviderMode;
  apiBase: string;
  apiKey: string;
  clearStoredKey: boolean;
  copyKeyFrom: EndpointKind | null;
  model: string;
  editModel: string;
  fallbackModel: string;
  multiImageEdit: boolean;
  maxConcurrency: number;
}

const EMPTY_DRAFT: EndpointDraft = {
  providerMode: "auto",
  apiBase: "",
  apiKey: "",
  clearStoredKey: false,
  copyKeyFrom: null,
  model: "",
  editModel: "",
  fallbackModel: "",
  multiImageEdit: false,
  maxConcurrency: 6,
};

function isValidOptionalUrl(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) return true;
  try {
    const parsed = new URL(trimmed);
    return (parsed.protocol === "http:" || parsed.protocol === "https:") && !!parsed.hostname;
  } catch {
    return false;
  }
}

function savedMeta(
  status: ProviderStatus | null,
  kind: EndpointKind,
): { configured: boolean; hasStoredKey: boolean; hasEnvKey: boolean; apiKeyPreview: string } {
  const ep = status?.endpoints?.[kind];
  if (ep) return ep;
  return {
    configured: Boolean(status?.configured),
    hasStoredKey: Boolean(status?.hasStoredKey),
    hasEnvKey: Boolean(status?.hasEnvKey),
    apiKeyPreview: status?.apiKeyPreview ?? "",
  };
}

function buildDrafts(p: ProviderStatus): Record<EndpointKind, EndpointDraft> {
  const llm: EndpointStatus | undefined = p.endpoints?.llm;
  const img: EndpointStatus | undefined = p.endpoints?.image;
  const vid: EndpointStatus | undefined = p.endpoints?.video;
  return {
    llm: {
      ...EMPTY_DRAFT,
      providerMode: llm?.providerMode ?? p.providerMode,
      apiBase: llm?.apiBase ?? p.apiBase,
      model: llm?.model ?? p.textModel,
    },
    image: {
      ...EMPTY_DRAFT,
      providerMode: img?.providerMode ?? p.providerMode,
      apiBase: img?.apiBase ?? p.apiBase,
      model: img?.model ?? p.imageModel,
      editModel: img?.editModel ?? p.imageEditModel,
      fallbackModel: img?.fallbackModel ?? p.imageFallbackModel ?? "",
      multiImageEdit: img?.multiImageEdit ?? p.multiImageEdit,
      maxConcurrency: img?.maxConcurrency ?? p.maxConcurrency ?? 6,
    },
    video: {
      ...EMPTY_DRAFT,
      providerMode: vid?.providerMode ?? "custom_openai",
      apiBase: vid?.apiBase ?? "",
      model: vid?.model ?? p.videoModel ?? "darlack13/Veo-3.1-Lite-720p-8s",
    },
  };
}

export function ProviderModal({ open, initialTab, onClose }: { open: boolean; initialTab?: EndpointKind; onClose: () => void }) {
  const [activeEp, setActiveEp] = useState<EndpointKind>(initialTab ?? "llm");
  const [drafts, setDrafts] = useState<Record<EndpointKind, EndpointDraft>>({
    llm: { ...EMPTY_DRAFT, model: "openai/gpt-4o-mini" },
    image: { ...EMPTY_DRAFT, model: "openai/gpt-image-1" },
    video: { ...EMPTY_DRAFT, providerMode: "custom_openai", model: "darlack13/Veo-3.1-Lite-720p-8s" },
  });
  const [showKey, setShowKey] = useState(false);
  const [current, setCurrent] = useState<ProviderStatus | null>(null);
  const [loadedSettings, setLoadedSettings] = useState(false);

  const [modelsByEp, setModelsByEp] = useState<Partial<Record<EndpointKind, ProviderModels>>>({});
  const [loadingModels, setLoadingModels] = useState(false);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [showAllModels, setShowAllModels] = useState(false);

  const [saving, setSaving] = useState(false);
  const [testingKind, setTestingKind] = useState<EndpointKind | null>(null);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);
  const reqIdRef = useRef(0);

  const curDraft = drafts[activeEp];
  const curMeta = savedMeta(current, activeEp);
  const curModels = modelsByEp[activeEp] ?? null;

  const updateDraft = useCallback((kind: EndpointKind, patch: Partial<EndpointDraft>) => {
    setDrafts((prev) => ({ ...prev, [kind]: { ...prev[kind], ...patch } }));
  }, []);

  const fetchModels = useCallback(
    async (kind: EndpointKind, draft: EndpointDraft, silent = false) => {
      const reqId = ++reqIdRef.current;
      setLoadingModels(true);
      setModelsError(null);
      try {
        const res = await api.listProviderModels({
          kind,
          providerMode: draft.providerMode,
          apiBase: draft.apiBase.trim(),
          apiKey: draft.apiKey.trim() || undefined,
          copyKeyFrom: draft.apiKey.trim() ? undefined : draft.copyKeyFrom ?? undefined,
        });
        if (reqId !== reqIdRef.current) return;
        setModelsByEp((prev) => ({ ...prev, [kind]: res }));
        if (!silent) {
          const count =
            kind === "image"
              ? res.imageModels.length
              : kind === "video"
                ? (res.videoModels?.length ?? 0)
                : res.textModels.length;
          toast(`Đã tải ${res.total} model (${count} ${ENDPOINT_LABEL[kind]})`);
        }
      } catch (e) {
        if (reqId !== reqIdRef.current) return;
        const msg = (e as Error).message;
        setModelsError(msg);
        if (!silent) toast(msg, { tone: "error" });
      } finally {
        if (reqId === reqIdRef.current) setLoadingModels(false);
      }
    },
    [],
  );

  useEffect(() => {
    if (!open) {
      setLoadedSettings(false);
      setShowKey(false);
      return;
    }
    setTestResult(null);
    setModelsError(null);
    setLoadedSettings(false);
    setSearch("");
    setShowAllModels(false);
    if (initialTab) setActiveEp(initialTab);
    api
      .settings()
      .then((res) => {
        setCurrent(res.provider);
        setDrafts(buildDrafts(res.provider));
        setLoadedSettings(true);
      })
      .catch((e: Error) => toast(e.message, { tone: "error" }));
  }, [open, initialTab]);

  // Auto-load models for active tab when key & base URL are valid (debounced).
  useEffect(() => {
    if (!open || !loadedSettings) return;
    const hasKey =
      curDraft.apiKey.trim().length > 0 ||
      curDraft.copyKeyFrom !== null ||
      (curMeta.configured && !curDraft.clearStoredKey);
    if (!hasKey || !isValidOptionalUrl(curDraft.apiBase)) return;
    if (curDraft.providerMode === "azure" && !curDraft.apiBase.trim()) return;

    const timer = window.setTimeout(() => {
      void fetchModels(activeEp, curDraft, true);
    }, 600);
    return () => window.clearTimeout(timer);
  }, [
    open,
    loadedSettings,
    activeEp,
    curDraft.providerMode,
    curDraft.apiBase,
    curDraft.apiKey,
    curDraft.copyKeyFrom,
    curDraft.clearStoredKey,
    curMeta.configured,
    fetchModels,
  ]);

  function copyFrom(source: EndpointKind) {
    const src = drafts[source];
    const srcMeta = savedMeta(current, source);
    const hasTypedKey = src.apiKey.trim().length > 0;
    updateDraft(activeEp, {
      providerMode: src.providerMode,
      apiBase: src.apiBase,
      apiKey: hasTypedKey ? src.apiKey : "",
      clearStoredKey: false,
      copyKeyFrom: !hasTypedKey && srcMeta.configured ? source : null,
    });
    toast(`Đã sao chép URL & Key từ ${ENDPOINT_LABEL[source]}`);
  }

  async function saveConfig(): Promise<ProviderStatus | null> {
    setSaving(true);
    try {
      const llmD = drafts.llm;
      const imgD = drafts.image;
      const vidD = drafts.video;
      const res = await api.saveSettings({
        provider: {
          llm: {
            providerMode: llmD.providerMode,
            apiBase: llmD.apiBase.trim(),
            apiKey: llmD.apiKey.trim() || undefined,
            clearApiKey: llmD.clearStoredKey,
            copyKeyFrom: llmD.apiKey.trim() ? undefined : llmD.copyKeyFrom ?? undefined,
            model: llmD.model.trim(),
          },
          image: {
            providerMode: imgD.providerMode,
            apiBase: imgD.apiBase.trim(),
            apiKey: imgD.apiKey.trim() || undefined,
            clearApiKey: imgD.clearStoredKey,
            copyKeyFrom: imgD.apiKey.trim() ? undefined : imgD.copyKeyFrom ?? undefined,
            model: imgD.model.trim(),
            editModel: imgD.editModel.trim(),
            fallbackModel: imgD.fallbackModel.trim(),
            multiImageEdit: imgD.multiImageEdit,
            maxConcurrency: imgD.maxConcurrency,
          },
          video: {
            providerMode: vidD.providerMode,
            apiBase: vidD.apiBase.trim(),
            apiKey: vidD.apiKey.trim() || undefined,
            clearApiKey: vidD.clearStoredKey,
            copyKeyFrom: vidD.apiKey.trim() ? undefined : vidD.copyKeyFrom ?? undefined,
            model: vidD.model.trim(),
          },
        },
      });
      setCurrent(res.provider);
      setDrafts(buildDrafts(res.provider));
      useLive.setState({ provider: res.provider });
      toast("Đã lưu cấu hình API (LLM · Image · Video)");
      return res.provider;
    } catch (e) {
      toast((e as Error).message, { tone: "error" });
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function handleSave() {
    const saved = await saveConfig();
    if (saved) onClose();
  }

  async function handleTest(kind: EndpointKind) {
    setTestingKind(kind);
    setTestResult(null);
    try {
      const saved = await saveConfig();
      if (!saved) return;
      const apiKind = kind === "llm" ? "text" : kind;
      const result = await api.testProvider(apiKind);
      const extra =
        kind === "image" && result.bytes
          ? ` (${Math.round(result.bytes / 1024)} KB PNG)`
          : kind === "video"
            ? result.note
              ? ` · ${result.note}`
              : result.modelsCount !== undefined
                ? ` · ${result.modelsCount} model`
                : ""
            : "";
      setTestResult({ ok: true, message: `${ENDPOINT_LABEL[kind]} sẵn sàng: ${result.model}${extra}` });
    } catch (e) {
      setTestResult({ ok: false, message: (e as Error).message });
    } finally {
      setTestingKind(null);
    }
  }

  const categoryModels = useMemo(() => {
    if (!curModels) return [];
    if (showAllModels) return curModels.allModels;
    if (activeEp === "image") return curModels.imageModels;
    if (activeEp === "video") return curModels.videoModels ?? [];
    return curModels.textModels;
  }, [curModels, activeEp, showAllModels]);

  const filteredModels = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return categoryModels;
    return categoryModels.filter((id) => id.toLowerCase().includes(q));
  }, [categoryModels, search]);

  const visibleModels = filteredModels.slice(0, MAX_VISIBLE_MODELS);
  const hiddenCount = Math.max(0, filteredModels.length - visibleModels.length);

  const keyBadge = curDraft.copyKeyFrom
    ? `Will copy saved key from ${ENDPOINT_LABEL[curDraft.copyKeyFrom]} on Save`
    : curDraft.clearStoredKey
      ? curMeta.hasEnvKey
        ? "Will fall back to .env key after saving"
        : "Saved key will be cleared"
      : curMeta.hasStoredKey
        ? `Saved in app: ${curMeta.apiKeyPreview}`
        : curMeta.hasEnvKey
          ? `From .env: ${curMeta.apiKeyPreview}`
          : "Not configured yet";

  const otherKinds = (["llm", "image", "video"] as EndpointKind[]).filter((k) => k !== activeEp);
  const modeHint = PROVIDER_MODES.find((m) => m.value === curDraft.providerMode)?.hint;
  const busy = saving || testingKind !== null;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={
        <span className={s.modalTitleRow}>
          <PlugZap size={16} aria-hidden="true" />
          <span>Cài đặt API</span>
        </span>
      }
      size="wide"
      footer={
        <div className={s.footerRow}>
          <div className={s.footerGroup}>
            <Button
              size="sm"
              icon={
                activeEp === "llm" ? (
                  <PlugZap size={14} aria-hidden="true" />
                ) : activeEp === "video" ? (
                  <Video size={14} aria-hidden="true" />
                ) : (
                  <ImageIcon size={14} aria-hidden="true" />
                )
              }
              loading={testingKind === activeEp}
              disabled={busy}
              onClick={() => void handleTest(activeEp)}
            >
              Kiểm tra
            </Button>
          </div>
          <div className={s.footerGroup}>
            <Button variant="ghost" onClick={onClose}>
              Hủy
            </Button>
            <Button
              variant="primary"
              icon={<Check size={15} aria-hidden="true" />}
              loading={saving}
              disabled={testingKind !== null}
              onClick={handleSave}
            >
              Lưu
            </Button>
          </div>
        </div>
      }
    >
      {/* Top 3-Endpoint Tab Selector */}
      <div className={s.endpointTabs} role="tablist" aria-label="API Endpoints">
        {(["llm", "image", "video"] as EndpointKind[]).map((kind) => {
          const meta = savedMeta(current, kind);
          const isReady = meta.configured || drafts[kind].apiKey.trim().length > 0 || drafts[kind].copyKeyFrom !== null;
          const Icon = kind === "llm" ? MessageSquareText : kind === "video" ? Video : ImageIcon;
          return (
            <button
              key={kind}
              type="button"
              role="tab"
              aria-selected={activeEp === kind}
              className={cx(s.endpointTab, activeEp === kind && s.endpointTabActive)}
              onClick={() => {
                setActiveEp(kind);
                setShowKey(false);
                setModelsError(null);
                setSearch("");
                setShowAllModels(false);
              }}
            >
              <span className={cx(s.statusDot, isReady && s.statusDotOn)} aria-hidden="true" />
              <Icon size={15} aria-hidden="true" />
              <span>{ENDPOINT_LABEL[kind]}</span>
            </button>
          );
        })}
      </div>

      <div className={s.layout}>
        {/* Left column: Standardized endpoint config */}
        <div className={s.column}>
          <div className={s.sectionHead}>
            <span className={s.sectionTitle}>{ENDPOINT_LABEL[activeEp]} Endpoint</span>
          </div>

          <div className={s.copyRow}>
            {otherKinds.map((src) => (
              <button key={src} type="button" className={s.copyBtn} onClick={() => copyFrom(src)}>
                <Copy size={12} aria-hidden="true" />
                Từ {ENDPOINT_LABEL[src]}
              </button>
            ))}
            {activeEp === "video" && (
              <button
                type="button"
                className={cx(s.copyBtn, s.presetBtn)}
                onClick={() => {
                  updateDraft("video", XAH_VIDEO_PRESET);
                  toast("Đã điền preset XAH.io v2 · Veo 3.1");
                }}
              >
                <Zap size={12} aria-hidden="true" />
                XAH.io v2 · Veo 3.1
              </button>
            )}
          </div>

          <Field label="Provider mode" hint={modeHint}>
            <select
              className={selectClass}
              value={curDraft.providerMode}
              onChange={(e) => updateDraft(activeEp, { providerMode: e.target.value as ProviderMode })}
            >
              {PROVIDER_MODES.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
          </Field>

          <Field
            label="API Base URL"
            hint={
              activeEp === "video"
                ? "Địa chỉ API Video v2, ví dụ https://api.xah.io/v2 (tự chuyển /v1 → /v2 và tải danh sách model từ /v1/models)."
                : "Leave blank for official endpoints. Supports /models and /v1/models fallback."
            }
          >
            <input
              className={cx(inputClass, s.monoInput)}
              type="url"
              placeholder={activeEp === "video" ? "https://api.xah.io/v2" : "https://api.example.com/v1"}
              value={curDraft.apiBase}
              onChange={(e) => updateDraft(activeEp, { apiBase: e.target.value })}
            />
          </Field>

          <Field label="API Key" hint={keyBadge}>
            <div className={s.keyRow}>
              <div className={s.keyInputWrap}>
                <input
                  className={cx(inputClass, s.keyInput)}
                  type={showKey ? "text" : "password"}
                  autoComplete="off"
                  placeholder={curMeta.configured && !curDraft.clearStoredKey ? "Enter a new key to replace…" : "sk-…"}
                  value={curDraft.apiKey}
                  onChange={(e) =>
                    updateDraft(activeEp, {
                      apiKey: e.target.value,
                      clearStoredKey: false,
                      copyKeyFrom: e.target.value ? null : curDraft.copyKeyFrom,
                    })
                  }
                />
                <IconButton
                  label={showKey ? "Hide API key" : "Show API key"}
                  small
                  className={s.eyeButton}
                  onClick={() => setShowKey((v) => !v)}
                >
                  {showKey ? <EyeOff size={15} /> : <Eye size={15} />}
                </IconButton>
              </div>
              {curMeta.hasStoredKey && !curDraft.clearStoredKey && (
                <Button
                  size="sm"
                  variant="ghost"
                  icon={<Trash2 size={14} />}
                  onClick={() => updateDraft(activeEp, { clearStoredKey: true, apiKey: "", copyKeyFrom: null })}
                >
                  Clear
                </Button>
              )}
            </div>
          </Field>

          <div className={s.selectedCard}>
            <span className={s.sectionTitle}>Model Configuration</span>
            {activeEp === "llm" && (
              <Field label="LLM / Vision model ID" hint="Used for Improve prompt, Prompt nodes, Video director assist & safety audit.">
                <input
                  className={cx(inputClass, s.monoInput)}
                  placeholder="openai/gpt-4o-mini"
                  value={curDraft.model}
                  onChange={(e) => updateDraft("llm", { model: e.target.value })}
                />
              </Field>
            )}
            {activeEp === "image" && (
              <>
                <Field label="Image model ID">
                  <input
                    className={cx(inputClass, s.monoInput)}
                    placeholder="openai/gpt-image-1"
                    value={curDraft.model}
                    onChange={(e) => updateDraft("image", { model: e.target.value })}
                  />
                </Field>
                <Field label="Edit model ID (optional)" hint="Leave empty to reuse Image model.">
                  <input
                    className={cx(inputClass, s.monoInput)}
                    placeholder="Same as image model"
                    value={curDraft.editModel}
                    onChange={(e) => updateDraft("image", { editModel: e.target.value })}
                  />
                </Field>
                <Field
                  label="Fallback model ID (optional)"
                  hint="Automatically used if the primary image model fails."
                >
                  <input
                    className={cx(inputClass, s.monoInput)}
                    placeholder="e.g. gpt-image-2.6"
                    value={curDraft.fallbackModel}
                    onChange={(e) => updateDraft("image", { fallbackModel: e.target.value })}
                  />
                </Field>
                <Field label="Parallel tasks" hint="Max images generated simultaneously.">
                  <Segmented<string>
                    label="Parallel tasks"
                    value={String(curDraft.maxConcurrency)}
                    onChange={(v) => updateDraft("image", { maxConcurrency: Number(v) })}
                    options={["2", "4", "6", "8", "10"].map((n) => ({ value: n, label: n }))}
                  />
                </Field>
                <label className={s.checkboxRow}>
                  <input
                    type="checkbox"
                    checked={curDraft.multiImageEdit}
                    onChange={(e) => updateDraft("image", { multiImageEdit: e.target.checked })}
                  />
                  <span>Send 3–5 reference images natively (multi-image edit)</span>
                </label>
              </>
            )}
            {activeEp === "video" && (
              <Field
                label="Video model ID"
                hint="Chuẩn API bất đồng bộ v2 (POST /video_generation & GET /query/video_generation/{id})."
              >
                <input
                  className={cx(inputClass, s.monoInput)}
                  placeholder="darlack13/Veo-3.1-Lite-720p-8s"
                  value={curDraft.model}
                  onChange={(e) => updateDraft("video", { model: e.target.value })}
                />
              </Field>
            )}
          </div>

          <div className={s.securityNote}>
            <KeyRound size={15} aria-hidden="true" />
            <span>
              Ba API key (LLM · Image · Video) được lưu tách biệt trong SQLite local và không bao giờ trả ngược về trình duyệt. MCP: <code>http://127.0.0.1:8989/mcp</code>.
            </span>
          </div>
        </div>

        {/* Right column: Live Searchable Model Browser for Active Endpoint */}
        <div className={s.browserPanel}>
          <div className={s.sectionHead}>
            <span className={s.sectionTitle}>
              {ENDPOINT_LABEL[activeEp]} Models{curModels ? ` (${filteredModels.length})` : ""}
            </span>
            <Button
              size="sm"
              icon={<RefreshCw size={14} aria-hidden="true" />}
              loading={loadingModels}
              disabled={busy}
              onClick={() => void fetchModels(activeEp, curDraft)}
            >
              Tải
            </Button>
          </div>

          {curModels?.endpoint && (
            <div className={s.endpointPill} title={curModels.endpoint}>
              {curModels.endpoint}
            </div>
          )}
          {modelsError && <div className={s.endpointError}>{modelsError}</div>}

          <div className={s.browserControls}>
            <Segmented<string>
              label="Filter models"
              value={showAllModels ? "all" : "filtered"}
              onChange={(v) => setShowAllModels(v === "all")}
              options={[
                {
                  value: "filtered",
                  label: `${ENDPOINT_LABEL[activeEp]} (${
                    activeEp === "image"
                      ? (curModels?.imageModels.length ?? 0)
                      : activeEp === "video"
                        ? (curModels?.videoModels?.length ?? 0)
                        : (curModels?.textModels.length ?? 0)
                  })`,
                },
                { value: "all", label: `Tất cả (${curModels?.allModels.length ?? 0})` },
              ]}
            />
            <div className={s.searchWrap}>
              <Search size={15} className={s.searchIcon} />
              <input
                className={cx(inputClass, s.searchInput)}
                placeholder={curModels ? `Search ${filteredModels.length} models…` : "Search models…"}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
          </div>

          <div className={s.listBox} role="list" aria-label="Available models">
            {visibleModels.length === 0 ? (
              <div className={s.listEmpty}>
                {loadingModels
                  ? "Fetching models from endpoint…"
                  : curModels
                    ? "No matching models — try switching to All."
                    : "Enter a Base URL & API Key (or Copy from another tab) to load models."}
              </div>
            ) : (
              <>
                {visibleModels.map((mid) => {
                  const isMain = mid === curDraft.model;
                  const isEdit = activeEp === "image" && mid === curDraft.editModel;
                  const isFallback = activeEp === "image" && mid === curDraft.fallbackModel;
                  return (
                    <div
                      key={mid}
                      role="listitem"
                      className={cx(s.modelRow, (isMain || isEdit || isFallback) && s.modelRowActive)}
                    >
                      <span className={s.modelId} title={mid}>
                        {mid}
                      </span>
                      <div className={s.rowActions}>
                        <button
                          type="button"
                          className={cx(s.pillBtn, isMain && s.pillBtnActive)}
                          onClick={() => updateDraft(activeEp, { model: mid })}
                        >
                          {isMain && <Check size={12} />}
                          {ENDPOINT_LABEL[activeEp]}
                        </button>
                        {activeEp === "image" && (
                          <>
                            <button
                              type="button"
                              className={cx(s.pillBtn, isEdit && s.pillBtnActive)}
                              onClick={() => updateDraft("image", { editModel: mid })}
                            >
                              {isEdit && <Check size={12} />}
                              Edit
                            </button>
                            <button
                              type="button"
                              className={cx(s.pillBtn, isFallback && s.pillBtnActive)}
                              onClick={() => updateDraft("image", { fallbackModel: isFallback ? "" : mid })}
                            >
                              {isFallback && <Check size={12} />}
                              Fallback
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  );
                })}
                {hiddenCount > 0 && (
                  <div className={s.listFooterHint}>
                    Showing {visibleModels.length} of {filteredModels.length} — refine your search to see {hiddenCount} more.
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </div>

      {testResult && (
        <div className={testResult.ok ? s.testOk : s.testError} role="status">
          {testResult.message}
        </div>
      )}
    </Modal>
  );
}
