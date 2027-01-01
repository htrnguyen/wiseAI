import { useCallback, useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import {
  Bookmark,
  Camera,
  ChevronLeft,
  ChevronRight,
  Heart,
  Home,
  MessageCircle,
  MoreHorizontal,
  Music2,
  PlusSquare,
  Repeat2,
  Search,
  Send,
  Share2,
  ThumbsUp,
  User,
} from "lucide-react";
import type { Aspect, SocialPlatform, Video3DAspect } from "../../lib/api";
import { cx } from "../ui";
import s from "./IPhoneSimulator.module.css";

export type ReelPlatform = "tiktok" | "reels" | "shorts";

export interface SocialMediaItem {
  url: string;
  alt?: string;
  width?: number;
  height?: number;
}

export interface SocialSimulatorProps {
  mode: "social";
  platform: SocialPlatform;
  viewMode: "iphone" | "web";
  aspect: Aspect;
  simulateFeedCrop: boolean;
  images: SocialMediaItem[];
  caption: string;
  accountName?: string;
  handle?: string;
  emptyText?: string;
  onOpenLightbox?: (index: number) => void;
}

export interface ReelSimulatorProps {
  mode: "reel";
  platform: ReelPlatform;
  aspect: Video3DAspect;
  safeZone: boolean;
  scrollable?: boolean;
  mediaSlot: ReactNode;
  caption?: string;
  ctaText?: string;
  accountName?: string;
  musicLabel?: string;
}

export type IPhoneSimulatorProps = SocialSimulatorProps | ReelSimulatorProps;

const RATIO_MAP: Record<string, number> = {
  "1:1": 1,
  "4:5": 4 / 5,
  "3:4": 3 / 4,
  "9:16": 9 / 16,
  "4:3": 4 / 3,
  "16:9": 16 / 9,
  "3:2": 3 / 2,
  "2:3": 2 / 3,
};

function resolveRatio(aspect: Aspect | Video3DAspect, first?: SocialMediaItem): { raw: number; label: string } {
  if (aspect === "auto") {
    if (first?.width && first?.height) {
      return { raw: first.width / first.height, label: "Auto" };
    }
    return { raw: 1, label: "Auto · 1:1" };
  }
  return { raw: RATIO_MAP[aspect] ?? 1, label: aspect };
}

function StatusBar({ overlay }: { overlay?: boolean }) {
  return (
    <div className={cx(s.statusBar, overlay && s.statusOverlay)} aria-hidden="true">
      <span className={s.statusTime}>9:41</span>
      <span className={s.island} />
      <span className={s.statusIcons}>
        <span className={s.signalBar} />
        <span className={s.battery} />
      </span>
    </div>
  );
}

function useDragScroll<T extends HTMLElement>(enabled = true) {
  const ref = useRef<T>(null);
  const [dragging, setDragging] = useState(false);
  const dragState = useRef<{ active: boolean; startY: number; startTop: number; moved: boolean }>({
    active: false,
    startY: 0,
    startTop: 0,
    moved: false,
  });

  const onPointerDown = useCallback(
    (e: ReactPointerEvent<T>) => {
      if (!enabled || e.pointerType !== "mouse" || e.button !== 0) return;
      const target = e.target as HTMLElement;
      if (target.closest("button, a, input, textarea, select")) return;
      const el = ref.current;
      if (!el) return;
      dragState.current = { active: true, startY: e.clientY, startTop: el.scrollTop, moved: false };
      setDragging(true);
      el.setPointerCapture(e.pointerId);
    },
    [enabled],
  );

  const onPointerMove = useCallback((e: ReactPointerEvent<T>) => {
    const st = dragState.current;
    const el = ref.current;
    if (!st.active || !el) return;
    const dy = e.clientY - st.startY;
    if (Math.abs(dy) > 4) st.moved = true;
    el.scrollTop = st.startTop - dy;
  }, []);

  const endDrag = useCallback((e: ReactPointerEvent<T>) => {
    const st = dragState.current;
    if (!st.active) return;
    st.active = false;
    setDragging(false);
    try {
      ref.current?.releasePointerCapture(e.pointerId);
    } catch {
      /* ignore if not captured */
    }
  }, []);

  return { ref, dragging, movedRef: dragState, handlers: { onPointerDown, onPointerMove, onPointerUp: endDrag, onPointerCancel: endDrag } };
}

function SocialSimulator(props: SocialSimulatorProps) {
  const {
    platform,
    viewMode,
    aspect,
    simulateFeedCrop,
    images,
    caption,
    accountName = "WiseAI Studio",
    handle = "wiseai.studio",
    emptyText = "Ảnh tạo mới hoặc ảnh sản phẩm sẽ hiển thị trực tiếp ở đây.",
    onOpenLightbox,
  } = props;

  const [slide, setSlide] = useState(0);
  const [liked, setLiked] = useState(false);
  const [saved, setSaved] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const drag = useDragScroll<HTMLDivElement>(viewMode === "iphone");

  useEffect(() => {
    setSlide((prev) => (images.length ? Math.min(prev, images.length - 1) : 0));
  }, [images.length]);

  const activeImage = images[slide] ?? images[0];
  const { raw: rawRatio, label: ratioLabel } = resolveRatio(aspect, activeImage);
  const cropLimit = platform === "facebook" ? 4 / 5 : 3 / 4;
  const isCropped = simulateFeedCrop && rawRatio < cropLimit - 0.01;
  const effectiveRatio = isCropped ? cropLimit : Math.max(0.45, Math.min(2.2, rawRatio));
  const cropLabel = platform === "facebook" ? "Cắt Feed FB 4:5" : platform === "instagram" ? "Cắt Feed IG 3:4" : "Cắt Threads 3:4";

  const trimmedCaption = caption.trim();
  const displayCaption =
    trimmedCaption || "Ánh sáng studio mềm, tông màu trung tính sắc nét — sẵn sàng đăng lên mạng xã hội.";
  const isLongCaption = displayCaption.length > 108;
  const visibleCaption = expanded || !isLongCaption ? displayCaption : `${displayCaption.slice(0, 108).trimEnd()}…`;

  const mediaFrame = (
    <div className={s.socialMediaWrap} style={{ aspectRatio: String(effectiveRatio) }}>
      {activeImage ? (
        <img
          src={activeImage.url}
          alt={activeImage.alt || "Xem trước bài đăng"}
          className={s.socialImg}
          draggable={false}
          onClick={() => {
            if (!drag.movedRef.current.moved) onOpenLightbox?.(slide);
          }}
        />
      ) : (
        <div className={s.emptyMedia}>
          <span>{emptyText}</span>
        </div>
      )}
      <div className={s.mediaBadges}>
        <span className={s.ratioBadge}>{ratioLabel}</span>
        {isCropped && <span className={s.cropBadge}>{cropLabel}</span>}
      </div>
      {images.length > 1 && (
        <>
          <button
            type="button"
            className={cx(s.carouselBtn, s.carouselPrev)}
            aria-label="Ảnh trước"
            onClick={() => setSlide((i) => (i - 1 + images.length) % images.length)}
          >
            <ChevronLeft size={16} aria-hidden="true" />
          </button>
          <button
            type="button"
            className={cx(s.carouselBtn, s.carouselNext)}
            aria-label="Ảnh tiếp theo"
            onClick={() => setSlide((i) => (i + 1) % images.length)}
          >
            <ChevronRight size={16} aria-hidden="true" />
          </button>
          <div className={s.carouselDots} aria-hidden="true">
            {images.map((_, idx) => (
              <span key={idx} className={cx(s.carouselDot, idx === slide && s.carouselDotOn)} />
            ))}
          </div>
        </>
      )}
    </div>
  );

  const postCard = (
    <article className={cx(s.socialCard, viewMode === "web" && s.webCard)}>
      <header className={s.postHeader}>
        <div className={s.avatar} aria-hidden="true">
          <img src="/brand/avatar.png" alt="" draggable={false} />
        </div>
        <div className={s.postMeta}>
          <strong className={s.accountName}>{platform === "threads" ? handle : accountName}</strong>
          <span className={s.postSub}>
            {platform === "facebook" ? "Vừa xong · Công khai" : platform === "instagram" ? "Được đề xuất" : "Vừa đăng"}
          </span>
        </div>
        <span className={s.moreDots} aria-hidden="true">
          <MoreHorizontal size={16} />
        </span>
      </header>

      {(platform === "facebook" || platform === "threads") && (
        <p className={s.captionText}>
          {visibleCaption}
          {isLongCaption && (
            <button type="button" className={s.seeMore} onClick={() => setExpanded((v) => !v)}>
              {expanded ? " Thu gọn" : " Xem thêm"}
            </button>
          )}
        </p>
      )}

      {mediaFrame}

      <div className={s.socialActions}>
        {platform === "facebook" && (
          <>
            <button type="button" className={cx(s.actBtn, liked && s.fbLiked)} onClick={() => setLiked((v) => !v)}>
              <ThumbsUp size={15} aria-hidden="true" />
              <span>{liked ? "Đã thích" : "Thích"}</span>
            </button>
            <span className={s.actBtn} aria-hidden="true">
              <MessageCircle size={15} />
              <span>Bình luận</span>
            </span>
            <span className={s.actBtn} aria-hidden="true">
              <Share2 size={15} />
              <span>Chia sẻ</span>
            </span>
          </>
        )}
        {platform === "instagram" && (
          <div className={s.igActionRow}>
            <div className={s.igLeftActions}>
              <button
                type="button"
                className={cx(s.iconAct, liked && s.heartOn)}
                aria-label={liked ? "Bỏ thích" : "Thích"}
                onClick={() => setLiked((v) => !v)}
              >
                <Heart size={18} fill={liked ? "currentColor" : "none"} aria-hidden="true" />
              </button>
              <span className={s.iconAct} aria-hidden="true">
                <MessageCircle size={18} />
              </span>
              <span className={s.iconAct} aria-hidden="true">
                <Send size={17} />
              </span>
            </div>
            <button
              type="button"
              className={cx(s.iconAct, saved && s.savedOn)}
              aria-label={saved ? "Bỏ lưu" : "Lưu bài"}
              onClick={() => setSaved((v) => !v)}
            >
              <Bookmark size={18} fill={saved ? "currentColor" : "none"} aria-hidden="true" />
            </button>
          </div>
        )}
        {platform === "threads" && (
          <div className={s.threadsActions}>
            <button
              type="button"
              className={cx(s.iconAct, liked && s.heartOn)}
              aria-label={liked ? "Bỏ thích" : "Thích"}
              onClick={() => setLiked((v) => !v)}
            >
              <Heart size={16} fill={liked ? "currentColor" : "none"} aria-hidden="true" />
            </button>
            <span className={s.iconAct} aria-hidden="true">
              <MessageCircle size={16} />
            </span>
            <span className={s.iconAct} aria-hidden="true">
              <Repeat2 size={16} />
            </span>
            <span className={s.iconAct} aria-hidden="true">
              <Send size={15} />
            </span>
          </div>
        )}
      </div>

      {platform === "instagram" && (
        <p className={cx(s.captionText, s.igCaption)}>
          <strong>{handle}</strong> {visibleCaption}
          {isLongCaption && (
            <button type="button" className={s.seeMore} onClick={() => setExpanded((v) => !v)}>
              {expanded ? " Thu gọn" : " Xem thêm"}
            </button>
          )}
        </p>
      )}
    </article>
  );

  if (viewMode === "web") {
    return <div className={s.webStage}>{postCard}</div>;
  }

  return (
    <div className={s.frameWrap}>
      <div className={s.shell}>
        <div className={s.screen}>
          <StatusBar />
          <div className={cx(s.appBar, platform === "threads" && s.appBarCenter)}>
            {platform === "facebook" && (
              <>
                <span className={s.fbBrand}>facebook</span>
                <span className={s.appBarIcons} aria-hidden="true">
                  <Search size={16} />
                  <MessageCircle size={16} />
                </span>
              </>
            )}
            {platform === "instagram" && (
              <>
                <span className={s.igBrand}>Instagram</span>
                <span className={s.appBarIcons} aria-hidden="true">
                  <Heart size={16} />
                  <Send size={16} />
                </span>
              </>
            )}
            {platform === "threads" && <span className={s.threadsBrand}>@</span>}
          </div>

          <div
            ref={drag.ref}
            className={cx(s.feed, drag.dragging && s.dragging)}
            aria-label={`Mô phỏng bảng tin ${platform}`}
            {...drag.handlers}
          >
            {platform === "instagram" && (
              <div className={s.stories} aria-hidden="true">
                {["Tin của bạn", "Studio", "Lookbook", "Mới"].map((name, i) => (
                  <div key={name} className={s.story}>
                    <div className={cx(s.storyRing, i === 0 && s.storySelf)}>
                      <div className={s.storyInner} />
                    </div>
                    <span>{name}</span>
                  </div>
                ))}
              </div>
            )}

            {postCard}

            <div className={s.neighborCard} aria-hidden="true">
              <div className={s.neighborHead}>
                <div className={s.neighborAvatar} />
                <div className={s.neighborLines}>
                  <span />
                  <span />
                </div>
              </div>
              <div className={s.neighborMedia} />
            </div>
          </div>

          <div className={s.tabBar} aria-hidden="true">
            <Home size={17} className={platform === "facebook" ? s.fbActive : s.tabActive} />
            <Search size={17} />
            <PlusSquare size={17} />
            <Heart size={17} />
            <User size={17} />
          </div>
          <div className={s.homeBar} aria-hidden="true" />
        </div>
      </div>
    </div>
  );
}

function ReelSimulator(props: ReelSimulatorProps) {
  const {
    platform,
    aspect,
    safeZone,
    scrollable = false,
    mediaSlot,
    caption = "",
    ctaText = "",
    accountName = "@wiseai.studio",
    musicLabel = "Âm thanh gốc · KorvaTTS",
  } = props;

  const drag = useDragScroll<HTMLDivElement>(scrollable);
  const ratio = RATIO_MAP[aspect] ?? 9 / 16;
  const isFullBleed = aspect === "9:16";
  const topTabs =
    platform === "tiktok" ? ["Đang follow", "Dành cho bạn"] : platform === "reels" ? ["Reels", "Đang theo dõi"] : ["Shorts", "Đăng ký"];

  const onKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (!scrollable || !drag.ref.current) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const dir = e.key === "ArrowDown" ? 1 : -1;
      drag.ref.current.scrollBy({ top: dir * drag.ref.current.clientHeight, behavior: "smooth" });
    }
  };

  return (
    <div className={s.frameWrap}>
      <div className={s.shell}>
        <div className={cx(s.screen, s.reelScreen, safeZone && s.showSafeZone)}>
          <StatusBar overlay />

          <div
            ref={drag.ref}
            tabIndex={scrollable ? 0 : undefined}
            role={scrollable ? "region" : undefined}
            aria-label={scrollable ? `Lướt xem ${platform}` : undefined}
            onKeyDown={onKeyDown}
            className={cx(s.reelFeed, !scrollable && s.reelStatic, drag.dragging && s.dragging)}
            {...drag.handlers}
          >
            <div className={s.reelSlide}>
              <div className={cx(s.reelMediaBox, isFullBleed && s.reelFullBleed)} style={isFullBleed ? undefined : { aspectRatio: String(ratio) }}>
                {mediaSlot}
              </div>

              <div className={s.reelScrimTop} aria-hidden="true" />
              <div className={s.reelScrimBottom} aria-hidden="true" />

              <div className={s.reelTopHud} aria-hidden="true">
                <div className={s.reelTabs}>
                  {topTabs.map((tab, i) => (
                    <span key={tab} className={cx(s.reelTab, i === (platform === "tiktok" ? 1 : 0) && s.reelTabOn)}>
                      {tab}
                    </span>
                  ))}
                </div>
                {platform === "reels" ? <Camera size={16} /> : <Search size={16} />}
              </div>

              <div className={s.reelRightRail} aria-hidden="true">
                <div className={s.railAvatar}>
                  <img src="/brand/avatar.png" alt="" draggable={false} />
                </div>
                <span className={s.railStat}>
                  <Heart size={20} />
                  <b>12,4K</b>
                </span>
                <span className={s.railStat}>
                  <MessageCircle size={20} />
                  <b>348</b>
                </span>
                <span className={s.railStat}>
                  <Bookmark size={19} />
                  <b>1,9K</b>
                </span>
                <span className={s.railStat}>
                  <Share2 size={19} />
                  <b>612</b>
                </span>
              </div>

              <div className={s.reelBottomHud}>
                <strong className={s.reelAuthor}>{accountName}</strong>
                {caption && <p className={s.reelCaption}>{caption}</p>}
                {ctaText && <span className={s.reelCta}>{ctaText}</span>}
                <div className={s.reelMusic} aria-hidden="true">
                  <Music2 size={12} />
                  <span>{musicLabel}</span>
                </div>
              </div>

              {safeZone && (
                <div className={s.safeGuides} aria-hidden="true">
                  <div className={s.safeTop}>
                    <span>Vùng HUD trên</span>
                  </div>
                  <div className={s.safeRight}>
                    <span>Nút</span>
                  </div>
                  <div className={s.safeBottom}>
                    <span>Vùng caption / CTA</span>
                  </div>
                </div>
              )}
            </div>

            {scrollable &&
              ["Clip kế tiếp trong Feed", "Clip đề xuất #3"].map((label, idx) => (
                <div key={label} className={cx(s.reelSlide, s.reelNeighbor)} aria-hidden="true">
                  <div className={s.reelNeighborContent}>
                    <span className={s.reelNeighborPill}>Clip #{idx + 2}</span>
                    <p>{label}</p>
                    <small>Kéo lên hoặc bấm ↑ để quay lại clip đang dựng</small>
                  </div>
                </div>
              ))}
          </div>

          <div className={cx(s.homeBar, s.homeBarDark)} aria-hidden="true" />
        </div>
      </div>
    </div>
  );
}

export function IPhoneSimulator(props: IPhoneSimulatorProps) {
  if (props.mode === "reel") return <ReelSimulator {...props} />;
  return <SocialSimulator {...props} />;
}
