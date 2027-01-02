import { useEffect, useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { Activity, Check, Clapperboard, Image as ImageIcon, Images, MessageSquareText, Monitor, Moon, Settings2, Sparkles, Sun, Video, Workflow } from "lucide-react";
import { api, type Status } from "../lib/api";
import { useActiveCount, useLive } from "../lib/events";
import { applyTheme, loadTheme, type Theme } from "../lib/prefs";
import { ProviderModal } from "./ProviderModal";
import { Button, IconButton, Popover, cx, usePopover } from "./ui";
import s from "./Shell.module.css";

const NAV = [
  { to: "/", label: "Tạo ảnh", icon: Sparkles, end: true },
  { to: "/workflows", label: "Quy trình", icon: Workflow, end: false },
  { to: "/video", label: "Video", icon: Clapperboard, end: false },
  { to: "/activity", label: "Hoạt động", icon: Activity, end: false },
  { to: "/library", label: "Thư viện", icon: Images, end: false },
];

const THEMES: { value: Theme; label: string; icon: typeof Monitor }[] = [
  { value: "system", label: "Hệ thống", icon: Monitor },
  { value: "light", label: "Sáng", icon: Sun },
  { value: "dark", label: "Tối", icon: Moon },
];

export function Shell({ children }: { children: ReactNode }) {
  const active = useActiveCount();

  return (
    <div className={s.shell}>
      <nav className={s.rail} aria-label="Điều hướng chính">
        <NavLink to="/" className={s.logo} title="WiseAI Studio" aria-label="WiseAI Studio">
          <img src="/brand/avatar.png" alt="WiseAI Studio" />
        </NavLink>
        <div className={s.navLinks}>
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => cx(s.item, isActive && s.active)}>
              <Icon size={19} strokeWidth={1.9} aria-hidden="true" />
              <span className={s.itemLabel}>{label}</span>
              {to === "/activity" && active > 0 && <span className={s.badge}>{active}</span>}
            </NavLink>
          ))}
        </div>
        <div className={s.spacer} />
        <div className={s.railFooter}>
          <ProviderIndicator />
          <ThemeSwitch />
        </div>
      </nav>
      <main className={s.main}>{children}</main>
    </div>
  );
}

/** The operating system's own light/dark setting, kept live. */
function useSystemDark(): boolean {
  const [dark, setDark] = useState(() => window.matchMedia("(prefers-color-scheme: dark)").matches);
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const update = () => setDark(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return dark;
}

/** System follows macOS or Windows live; Light and Dark force a theme. */
function ThemeSwitch() {
  const [theme, setTheme] = useState<Theme>(loadTheme);
  const systemDark = useSystemDark();
  const pop = usePopover();
  useEffect(() => applyTheme(theme), [theme]);
  const current = THEMES.find((t) => t.value === theme) ?? THEMES[0];

  return (
    <>
      <IconButton ref={pop.anchor} label={`Giao diện: ${current.label}`} active={pop.open} onClick={pop.toggle}>
        <current.icon size={18} aria-hidden="true" />
      </IconButton>
      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement="top-start" title="Giao diện" width={236}>
        <div role="menu" aria-label="Giao diện">
          {THEMES.map((t) => (
            <button
              key={t.value}
              type="button"
              role="menuitemradio"
              aria-checked={theme === t.value}
              className={cx(s.themeItem, theme === t.value && s.themeOn)}
              onClick={() => {
                setTheme(t.value);
                pop.close();
              }}
            >
              <t.icon size={16} aria-hidden="true" />
              <span className={s.themeLabel}>
                {t.label}
                {t.value === "system" && <span className={s.themeHint}>{systemDark ? "Tối" : "Sáng"} trên máy</span>}
              </span>
              {theme === t.value && <Check size={16} className={s.themeCheck} aria-hidden="true" />}
            </button>
          ))}
        </div>
      </Popover>
    </>
  );
}

function ProviderIndicator() {
  const provider = useLive((st) => st.provider);
  const connected = useLive((st) => st.connected);
  const modalOpen = useLive((st) => st.providerModalOpen);
  const modalTab = useLive((st) => st.providerModalTab);
  const setModalOpen = useLive((st) => st.setProviderModalOpen);
  const openProviderModal = useLive((st) => st.openProviderModal);
  const active = useActiveCount();
  const pop = usePopover();
  const [status, setStatus] = useState<Status | null>(null);

  useEffect(() => {
    if (pop.open) api.status().then(setStatus).catch(() => setStatus(null));
  }, [pop.open]);

  const info = status?.provider ?? provider;
  const configured = connected && info?.configured === true;
  const busy = configured && active > 0;
  const label = !connected ? "Mất kết nối" : !configured ? "Chưa cấu hình API" : busy ? "Đang chạy…" : "API sẵn sàng";

  return (
    <>
      <button ref={pop.anchor} type="button" className={s.engineButton} onClick={pop.toggle} aria-label={label} title={label}>
        <span className={cx(s.dot, busy ? s.busy : configured ? s.online : s.offline)} aria-hidden="true" />
        <span>API</span>
      </button>
      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement="top-start" width={310}>
        <div className={s.enginePanel}>
          <div className={s.engineTitle}>
            <span className={cx(s.dot, busy ? s.busy : configured ? s.online : s.offline)} aria-hidden="true" />
            {label}
          </div>
          {!connected ? (
            <div>Không thể kết nối tới máy chủ cục bộ.</div>
          ) : !configured ? (
            <div>Cấu hình API key, base URL và model để bắt đầu tạo ảnh hoặc kịch bản.</div>
          ) : (
            <div className={s.models}>
              <button
                type="button"
                className={s.modelRow}
                onClick={() => {
                  pop.close();
                  openProviderModal("llm");
                }}
              >
                <span className={s.epLabel}>
                  <span className={cx(s.dot, info?.endpoints?.llm.configured ?? configured ? s.online : s.offline)} aria-hidden="true" />
                  <MessageSquareText size={13} aria-hidden="true" />
                  LLM
                </span>
                <span className={s.monoVal}>{info?.endpoints?.llm.model ?? info?.textModel}</span>
              </button>
              <button
                type="button"
                className={s.modelRow}
                onClick={() => {
                  pop.close();
                  openProviderModal("image");
                }}
              >
                <span className={s.epLabel}>
                  <span className={cx(s.dot, info?.endpoints?.image.configured ?? configured ? s.online : s.offline)} aria-hidden="true" />
                  <ImageIcon size={13} aria-hidden="true" />
                  Image
                </span>
                <span className={s.monoVal}>{info?.endpoints?.image.model ?? info?.imageModel}</span>
              </button>
              <button
                type="button"
                className={s.modelRow}
                onClick={() => {
                  pop.close();
                  openProviderModal("video");
                }}
              >
                <span className={s.epLabel}>
                  <span className={cx(s.dot, info?.endpoints?.video?.configured ? s.online : s.offline)} aria-hidden="true" />
                  <Video size={13} aria-hidden="true" />
                  Video
                </span>
                <span className={s.monoVal}>{info?.endpoints?.video?.model ?? info?.videoModel ?? "Chưa cấu hình"}</span>
              </button>
            </div>
          )}
          <Button
            size="sm"
            variant={configured ? "secondary" : "primary"}
            icon={<Settings2 size={14} aria-hidden="true" />}
            onClick={() => {
              pop.close();
              openProviderModal("llm");
            }}
          >
            Cấu hình API…
          </Button>
        </div>
      </Popover>
      <ProviderModal open={modalOpen} initialTab={modalTab} onClose={() => setModalOpen(false)} />
    </>
  );
}
