import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Check,
  CheckSquare,
  ChevronDown,
  Clapperboard,
  Copy,
  Folder as FolderIcon,
  FolderCheck,
  FolderPlus,
  FolderX,
  Image as ImageIcon,
  ImagePlus,
  MoreHorizontal,
  Pencil,
  Plus,
  Search,
  Sparkles,
  Star,
  Trash2,
  X,
} from "lucide-react";
import { api, type Folder, type FolderImage } from "../lib/api";
import { useFolderVersion } from "../lib/events";
import { basename, shortPath } from "../lib/format";
import { rememberFolder, useFolders } from "../lib/folders";
import { sendToCreate, sendToVideo } from "../lib/handoff";
import { FolderBrowser } from "../components/folders/FolderBrowser";
import { Lightbox, type LightboxItem } from "../components/media/Lightbox";
import { deleteImage } from "../components/media/RunResults";
import {
  Button,
  Empty,
  Field,
  IconButton,
  Menu,
  Modal,
  Popover,
  Spinner,
  cx,
  inputClass,
  toast,
  usePopover,
} from "../components/ui";
import s from "./library.module.css";

const PAGE = 120;
const errorToast = (e: unknown) => toast((e as Error).message, { tone: "error" });

/** The folders the app saves to, and their images. */
export function Library() {
  const navigate = useNavigate();
  const { folders, defaultFolder, refresh, loaded } = useFolders();
  const [params, setParams] = useSearchParams();
  const sorted = useMemo(
    () => [...folders].sort((a, b) => Number(b.pinned) - Number(a.pinned) || (b.lastUsedAt ?? 0) - (a.lastUsedAt ?? 0)),
    [folders],
  );
  const path = params.get("path") ?? defaultFolder ?? sorted[0]?.path ?? null;
  const folder = folders.find((f) => f.path === path);
  const version = useFolderVersion(path);

  const [items, setItems] = useState<FolderImage[]>([]);
  const [total, setTotal] = useState(0);
  const [itemsPath, setItemsPath] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [browsing, setBrowsing] = useState(false);
  const [renaming, setRenaming] = useState<Folder | null>(null);
  const [openPath, setOpenPath] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [search, setSearch] = useState("");
  const [selectMode, setSelectMode] = useState(false);
  const [selectedPaths, setSelectedPaths] = useState<string[]>([]);
  // Read by the loader below without making it reload.
  const loadedCount = useRef(0);
  loadedCount.current = items.length;
  const loadedPath = useRef<string | null>(null);
  const folderMissing = useRef(false);
  folderMissing.current = folder?.exists === false;

  const select = (p: string) => setParams({ path: p });

  // First page (or as many as are shown) whenever the folder or its contents change.
  useEffect(() => {
    if (!path) return;
    let cancelled = false;
    const count = loadedPath.current === path ? Math.max(PAGE, loadedCount.current) : PAGE;
    const done = (list: FolderImage[], n: number) => {
      setItems(list);
      setTotal(n);
      setItemsPath(path);
      loadedPath.current = path;
    };
    api
      .folderImages(path, 0, count)
      .then((r) => !cancelled && done(r.items, r.total))
      .catch((e) => {
        if (cancelled) return;
        done([], 0);
        if (!folderMissing.current) errorToast(e);
      });
    return () => {
      cancelled = true;
    };
  }, [path, version, reload]);

  // Keep the image counts in the folder list current.
  useEffect(() => {
    if (version) refresh().catch(() => undefined);
  }, [version, refresh]);

  async function loadMore() {
    if (!path) return;
    setLoadingMore(true);
    try {
      const r = await api.folderImages(path, items.length, PAGE);
      setItems((prev) => [...prev, ...r.items]);
      setTotal(r.total);
    } catch (e) {
      errorToast(e);
    } finally {
      setLoadingMore(false);
    }
  }

  async function addFolder(p: string) {
    setBrowsing(false);
    try {
      await rememberFolder(p);
      select(p);
    } catch (e) {
      errorToast(e);
    }
  }

  async function togglePin(f: Folder) {
    try {
      await api.updateFolder(f.id, { pinned: !f.pinned });
      await refresh();
    } catch (e) {
      errorToast(e);
    }
  }

  async function rename(f: Folder, name: string) {
    try {
      await api.updateFolder(f.id, { name });
      await refresh();
      setRenaming(null);
    } catch (e) {
      errorToast(e);
    }
  }

  async function forget(f: Folder) {
    try {
      await api.forgetFolder(f.id);
      await refresh();
      if (f.path === path) setParams({});
      toast("Đã bỏ khỏi danh sách — thư mục và ảnh vẫn giữ nguyên trên máy");
    } catch (e) {
      errorToast(e);
    }
  }

  async function makeDefault(p: string) {
    try {
      await api.saveSettings({ defaultFolder: p });
      await rememberFolder(p);
      toast("Ảnh mới sẽ được lưu vào đây");
    } catch (e) {
      errorToast(e);
    }
  }

  async function sendSelectedToVideo() {
    if (!selectedPaths.length) return;
    try {
      const assets = await Promise.all(selectedPaths.slice(0, 8).map((p) => api.assetFromPath(p)));
      sendToVideo(assets);
      navigate("/video");
    } catch (e) {
      errorToast(e);
    }
  }

  async function sendSelectedToCreate() {
    if (!selectedPaths.length) return;
    try {
      const assets = await Promise.all(selectedPaths.slice(0, 10).map((p) => api.assetFromPath(p)));
      sendToCreate(assets);
      navigate("/");
    } catch (e) {
      errorToast(e);
    }
  }

  function toggleSelectPath(p: string) {
    setSelectedPaths((prev) => (prev.includes(p) ? prev.filter((x) => x !== p) : [...prev, p]));
  }

  async function sendImageToCreate(image: FolderImage) {
    try {
      sendToCreate([await api.assetFromPath(image.path)]);
      navigate("/");
    } catch (e) {
      errorToast(e);
    }
  }

  async function sendImageToVideo(image: FolderImage) {
    try {
      sendToVideo([await api.assetFromPath(image.path)]);
      navigate("/video");
    } catch (e) {
      errorToast(e);
    }
  }

  const lightboxItems: LightboxItem[] = items.map((i) => ({ url: i.url, path: i.path, name: i.name }));
  const openIndex = openPath ? lightboxItems.findIndex((i) => i.path === openPath) : -1;

  async function deleteAt(index: number) {
    const image = items[index];
    if (!image) return;
    const next = items[index + 1] ?? items[index - 1];
    await deleteImage(image.path, {
      onDeleted: () => {
        setItems((prev) => prev.filter((x) => x.path !== image.path));
        setTotal((t) => Math.max(0, t - 1));
        setOpenPath(next ? next.path : null);
        refresh().catch(() => undefined);
      },
      onRestored: () => {
        setReload((n) => n + 1);
        refresh().catch(() => undefined);
      },
    });
  }

  const showingItems = itemsPath === path;
  const filteredItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return items;
    return items.filter((img) => img.name.toLowerCase().includes(q));
  }, [items, search]);

  return (
    <div className={s.page}>
      <aside className={s.sidebar} aria-label="Thư mục">
        <h1 className={s.title}>Thư viện</h1>
        <div className={s.sideLabel}>
          Thư mục
          <IconButton small label="Thêm thư mục" onClick={() => setBrowsing(true)}>
            <Plus size={16} />
          </IconButton>
        </div>
        <div className={s.folderList}>
          {sorted.map((f) => (
            <FolderRow
              key={f.id}
              folder={f}
              selected={f.path === path}
              isDefault={f.path === defaultFolder}
              onSelect={() => {
                setSelectedPaths([]);
                select(f.path);
              }}
              onPin={() => togglePin(f)}
              onRename={() => setRenaming(f)}
              onForget={() => forget(f)}
            />
          ))}
        </div>
        <Button size="sm" variant="ghost" className={s.addFolder} icon={<FolderPlus size={16} />} onClick={() => setBrowsing(true)}>
          Thêm thư mục…
        </Button>
      </aside>

      <section className={s.content}>
        {!path ? (
          loaded ? (
            <Empty
              icon={<FolderIcon size={24} />}
              title="Chưa có thư mục nào"
              text="Thêm thư mục trên máy để duyệt ảnh, hoặc tạo ảnh mới — ảnh sẽ tự động lưu vào thư mục mặc định."
              action={
                <Button variant="primary" icon={<FolderPlus size={16} />} onClick={() => setBrowsing(true)}>
                  Thêm thư mục
                </Button>
              }
            />
          ) : (
            <div className={s.loading}>
              <Spinner />
            </div>
          )
        ) : (
          <>
            <header className={s.head}>
              <div className={s.headText}>
                <h2 className={s.name}>{folder?.name ?? basename(path)}</h2>
                <div className={s.path}>
                  {shortPath(path)}
                  <IconButton
                    small
                    label="Sao chép đường dẫn"
                    onClick={() => navigator.clipboard.writeText(path).then(() => toast("Đã sao chép đường dẫn"))}
                  >
                    <Copy size={13} />
                  </IconButton>
                </div>
              </div>
              <div className={s.headActions}>
                {showingItems && total > 0 && <span className={s.summary}>{total} ảnh</span>}
                {!folder && (
                  <Button size="sm" icon={<Plus size={15} />} onClick={() => addFolder(path)}>
                    Lưu vào danh sách
                  </Button>
                )}
                {path === defaultFolder ? (
                  <span className={s.badge} title="Ảnh mới sẽ tự động lưu vào thư mục này">
                    <Check size={14} aria-hidden="true" /> Mặc định
                  </span>
                ) : (
                  folder?.exists !== false && (
                    <Button size="sm" icon={<FolderCheck size={14} aria-hidden="true" />} onClick={() => makeDefault(path)}>
                      Đặt mặc định
                    </Button>
                  )
                )}
              </div>
            </header>

            {showingItems && items.length > 0 && (
              <div className={s.filterRow}>
                <div className={s.searchWrap}>
                  <Search size={14} className={s.searchIcon} aria-hidden="true" />
                  <input
                    className={cx(inputClass, s.searchInput)}
                    placeholder="Tìm theo tên tệp ảnh…"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </div>
                <Button
                  size="sm"
                  variant={selectMode ? "secondary" : "ghost"}
                  icon={<CheckSquare size={14} aria-hidden="true" />}
                  onClick={() => {
                    setSelectMode((v) => !v);
                    setSelectedPaths([]);
                  }}
                >
                  {selectMode ? "Đang chọn" : "Chọn nhiều"}
                </Button>
                {selectedPaths.length > 0 && (
                  <div className={s.bulkBar}>
                    <Button size="sm" variant="primary" icon={<Clapperboard size={13} aria-hidden="true" />} onClick={() => void sendSelectedToVideo()}>
                      Video ({selectedPaths.length})
                    </Button>
                    <Button size="sm" variant="secondary" icon={<Sparkles size={13} aria-hidden="true" />} onClick={() => void sendSelectedToCreate()}>
                      Tạo ảnh
                    </Button>
                    <Button size="sm" variant="ghost" icon={<X size={13} aria-hidden="true" />} onClick={() => setSelectedPaths([])}>
                      Bỏ chọn
                    </Button>
                  </div>
                )}
              </div>
            )}

            {folder && !folder.exists ? (
              <Empty
                icon={<FolderX size={24} />}
                title="Thư mục không còn tồn tại"
                text="Thư mục đã bị di chuyển, đổi tên hoặc xóa khỏi ổ đĩa."
                action={
                  <Button icon={<X size={15} />} onClick={() => forget(folder)}>
                    Bỏ khỏi danh sách
                  </Button>
                }
              />
            ) : !showingItems ? (
              <div className={s.loading}>
                <Spinner />
              </div>
            ) : filteredItems.length ? (
              <>
                <div className={s.grid}>
                  {filteredItems.map((img) => {
                    const isChecked = selectedPaths.includes(img.path);
                    return (
                      <button
                        key={img.path}
                        type="button"
                        className={cx(s.tile, isChecked && s.tileSelected)}
                        title={img.name}
                        onClick={() => (selectMode ? toggleSelectPath(img.path) : setOpenPath(img.path))}
                      >
                        <img src={img.thumb} alt={img.name} loading="lazy" />
                        {selectMode && (
                          <span className={cx(s.checkBadge, isChecked && s.checkBadgeOn)} aria-hidden="true">
                            {isChecked && <Check size={12} />}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
                {items.length < total && (
                  <Button className={s.loadMore} icon={<ChevronDown size={14} aria-hidden="true" />} onClick={loadMore} loading={loadingMore}>
                    Tải thêm
                  </Button>
                )}
              </>
            ) : (
              <Empty
                icon={<ImageIcon size={24} />}
                title={search.trim() ? "Không tìm thấy ảnh phù hợp" : "Chưa có ảnh nào"}
                text={
                  search.trim()
                    ? "Thử từ khóa khác hoặc xóa bộ lọc tìm kiếm."
                    : path === defaultFolder
                      ? "Ảnh mới từ Tạo ảnh và Quy trình sẽ tự động lưu tại đây."
                      : "Chọn thư mục này trong phần Lưu vào ở Tạo ảnh, hoặc đặt làm mặc định ở trên."
                }
                action={
                  search.trim() ? (
                    <Button onClick={() => setSearch("")}>Xóa tìm kiếm</Button>
                  ) : (
                    <Button variant="primary" icon={<Sparkles size={16} />} onClick={() => navigate("/")}>
                      Tạo ảnh ngay
                    </Button>
                  )
                }
              />
            )}
          </>
        )}
      </section>

      <FolderBrowser
        open={browsing}
        onClose={() => setBrowsing(false)}
        onChoose={addFolder}
        initialPath={path}
        title="Thêm thư mục"
        confirmLabel="Chọn thư mục này"
      />
      <RenameModal folder={renaming} onClose={() => setRenaming(null)} onSave={rename} />
      <Lightbox
        items={lightboxItems}
        index={openIndex >= 0 ? openIndex : null}
        onIndex={(i) => setOpenPath(i === null ? null : lightboxItems[i]?.path ?? null)}
        actions={(item) => {
          const index = items.findIndex((x) => x.path === item.path);
          const image = items[index];
          if (!image) return null;
          return (
            <>
              <Button icon={<ImagePlus size={16} />} onClick={() => sendImageToCreate(image)}>
                Dùng tạo ảnh
              </Button>
              <Button icon={<Clapperboard size={16} />} onClick={() => sendImageToVideo(image)}>
                Tạo video
              </Button>
              <Button icon={<Trash2 size={16} />} onClick={() => deleteAt(index)}>
                Xóa
              </Button>
            </>
          );
        }}
      />
    </div>
  );
}

interface FolderRowProps {
  folder: Folder;
  selected: boolean;
  isDefault: boolean;
  onSelect: () => void;
  onPin: () => void;
  onRename: () => void;
  onForget: () => void;
}

function FolderRow({ folder, selected, isDefault, onSelect, onPin, onRename, onForget }: FolderRowProps) {
  const pop = usePopover();
  const meta = !folder.exists ? "Không tìm thấy trên đĩa" : `${isDefault ? "Mặc định · " : ""}${folder.count} ảnh`;
  return (
    <div
      className={cx(s.folder, selected && s.selected)}
      role="button"
      tabIndex={0}
      aria-current={selected ? "true" : undefined}
      title={folder.path}
      onClick={onSelect}
      onKeyDown={(e) => e.key === "Enter" && e.target === e.currentTarget && onSelect()}
    >
      <div className={s.cover}>{folder.cover ? <img src={folder.cover} alt="" /> : <FolderIcon size={18} />}</div>
      <div className={s.folderText}>
        <div className={s.folderName}>
          <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{folder.name}</span>
          {folder.pinned && <Star size={12} fill="currentColor" className={s.pinIcon} aria-label="Đã ghim" />}
        </div>
        <div className={cx(s.folderMeta, !folder.exists && s.missing)}>{meta}</div>
      </div>
      <IconButton
        ref={pop.anchor}
        small
        label="Tùy chọn thư mục"
        className={s.more}
        onClick={(e) => {
          e.stopPropagation();
          pop.toggle();
        }}
      >
        <MoreHorizontal size={16} />
      </IconButton>
      <Popover anchor={pop.anchor} open={pop.open} onClose={pop.close} placement="bottom-end">
        {/* The popover is portalled, but React still bubbles its clicks to this row. */}
        <div onClick={(e) => e.stopPropagation()}>
          <Menu
            onDone={pop.close}
            items={[
              { label: folder.pinned ? "Bỏ ghim" : "Ghim lên đầu", icon: <Star size={16} />, onSelect: onPin },
              { label: "Đổi tên nhãn", icon: <Pencil size={16} />, onSelect: onRename },
              { label: "Bỏ khỏi danh sách", icon: <X size={16} />, onSelect: onForget, danger: true, separatorBefore: true },
            ]}
          />
        </div>
      </Popover>
    </div>
  );
}

function RenameModal({ folder, onClose, onSave }: { folder: Folder | null; onClose: () => void; onSave: (f: Folder, name: string) => void }) {
  const [name, setName] = useState("");
  useEffect(() => setName(folder?.name ?? ""), [folder]);
  const submit = () => folder && name.trim() && onSave(folder, name.trim());
  return (
    <Modal
      open={!!folder}
      onClose={onClose}
      title="Đổi tên nhãn"
      footer={
        <>
          <Button onClick={onClose}>Hủy</Button>
          <Button variant="primary" disabled={!name.trim()} onClick={submit}>
            Lưu
          </Button>
        </>
      }
    >
      <Field label="Tên hiển thị trong app" hint="Tên thư mục thật trên ổ đĩa không thay đổi.">
        <input
          className={inputClass}
          value={name}
          autoFocus
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && submit()}
        />
      </Field>
    </Modal>
  );
}
