import { useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { Activity as ActivityIcon, Sparkles, Square, Trash2, Workflow, X } from "lucide-react";
import { api, type RunSummary } from "../lib/api";
import { useLive, usePreview } from "../lib/events";
import { duration, timeAgo } from "../lib/format";
import { stepLabel } from "../components/media/ImageCard";
import { isActive, primeRun, runAgain as startAgain, runAgainLabel } from "../components/media/RunResults";
import { Button, Empty, IconButton, cx, toast } from "../components/ui";
import s from "./activity.module.css";

const errorToast = (e: unknown) => toast((e as Error).message, { tone: "error" });

/** "Generating image 2 of 5 · Step 12 of 28", "In queue", "Done · 5 images", "Failed — reason". */
function statusLine(run: RunSummary): { text: string; tone: "running" | "failed" | "done" | "normal" } {
  switch (run.status) {
    case "queued":
      return { text: "Đang xếp hàng", tone: "running" };
    case "running": {
      if (!run.current) return { text: `Đã xong ${run.done} ảnh · đang chuẩn bị bước kế…`, tone: "running" };
      if (run.current.nodeType === "promptPlan") return { text: "Đang lập kế hoạch prompt…", tone: "running" };
      const step = stepLabel(run.current.step, run.current.steps);
      if (run.total > 1) return { text: `Đang tạo ảnh ${Math.min(run.done + 1, run.total)}/${run.total} · ${step}`, tone: "running" };
      return { text: `Đang tạo · ${step}`, tone: "running" };
    }
    case "done":
      return { text: `Hoàn thành · ${run.done || run.outputs.length} ảnh`, tone: "done" };
    case "failed":
      return { text: `Thất bại${run.error ? ` — ${run.error}` : ""}`, tone: "failed" };
    default:
      return { text: run.done ? `Đã hủy · xong ${run.done} ảnh` : "Đã hủy", tone: "normal" };
  }
}

function forgetRun(id: string) {
  useLive.setState((st) => {
    const runs = { ...st.runs };
    delete runs[id];
    return { runs };
  });
}

/** Every run, running or finished, with live progress. Click one to see it node by node. */
export function Activity() {
  const navigate = useNavigate();
  const runsMap = useLive((st) => st.runs);
  const { running, recent } = useMemo(() => {
    const all = Object.values(runsMap);
    return {
      // What the engine works on first comes first.
      running: all
        .filter((r) => isActive(r.status))
        .sort((a, b) => Number(b.status === "running") - Number(a.status === "running") || a.createdAt - b.createdAt),
      recent: all.filter((r) => !isActive(r.status)).sort((a, b) => (b.finishedAt ?? b.createdAt) - (a.finishedAt ?? a.createdAt)),
    };
  }, [runsMap]);

  async function clearFinished() {
    try {
      const { deleted } = await api.clearFinishedRuns();
      useLive.setState((st) => {
        const runs = { ...st.runs };
        for (const [id, r] of Object.entries(runs)) {
          if (!isActive(r.status)) delete runs[id];
        }
        return { runs };
      });
      toast(`Đã xóa ${deleted} lượt đã xong`);
    } catch (e) {
      errorToast(e);
    }
  }

  return (
    <div className={s.page}>
      <div className={s.column}>
        <h1 className={s.title}>Hoạt động</h1>
        {!running.length && !recent.length ? (
          <Empty
            icon={<ActivityIcon size={24} />}
            title="Chưa có lượt chạy nào"
            text="Mọi lượt tạo ảnh và quy trình đều hiển thị tiến độ trực tiếp tại đây, kể cả khi chạy nền."
            action={
              <Button variant="primary" icon={<Sparkles size={16} />} onClick={() => navigate("/")}>
                Tạo ảnh ngay
              </Button>
            }
          />
        ) : (
          <>
            {running.length > 0 && (
              <section className={s.section} aria-label="Đang chạy">
                <h2 className={s.sectionTitle}>
                  Đang chạy <span className={s.count}>{running.length}</span>
                </h2>
                <div className={s.list}>
                  {running.map((r) => (
                    <RunRow key={r.id} run={r} />
                  ))}
                </div>
              </section>
            )}
            {recent.length > 0 && (
              <section className={s.section} aria-label="Gần đây">
                <div className={s.sectionHead}>
                  <h2 className={s.sectionTitle}>Gần đây</h2>
                  <Button size="sm" variant="ghost" icon={<Trash2 size={14} />} onClick={() => void clearFinished()}>
                    Xóa đã xong
                  </Button>
                </div>
                <div className={s.list}>
                  {recent.map((r) => (
                    <RunRow key={r.id} run={r} />
                  ))}
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function RunRow({ run }: { run: RunSummary }) {
  const navigate = useNavigate();
  const active = isActive(run.status);
  const preview = usePreview(run.status === "running" ? run.id : undefined, run.current?.nodeId);
  const status = statusLine(run);
  const thumbs = run.outputs.slice(-3).map((o) => o.thumb);
  if (preview && thumbs.length < 3) thumbs.push(preview);
  const KindIcon = run.kind === "workflow" ? Workflow : Sparkles;
  // Runs of the same workflow are told apart by their number.
  const name = run.kind === "workflow" && run.number ? `${run.name} · Run ${run.number}` : run.name;
  const open = () => navigate(`/runs/${run.id}`);

  async function cancel() {
    try {
      await api.cancelRun(run.id);
      toast("Đã hủy");
    } catch (e) {
      errorToast(e);
    }
  }

  const again = runAgainLabel(run);
  async function runAgain() {
    try {
      const runId = await startAgain(run);
      await primeRun(runId);
      toast(run.status === "done" ? "Đang chạy lại" : "Đang thử lại", {
        action: { label: "Mở", onClick: () => navigate(`/runs/${runId}`) },
      });
    } catch (e) {
      errorToast(e);
    }
  }

  async function remove() {
    try {
      await api.deleteRun(run.id);
      forgetRun(run.id);
    } catch (e) {
      errorToast(e);
    }
  }

  const time = active
    ? run.startedAt
      ? `Bắt đầu ${timeAgo(run.startedAt)}`
      : `Thêm ${timeAgo(run.createdAt)}`
    : `${timeAgo(run.finishedAt ?? run.createdAt)}${run.finishedAt && run.startedAt ? ` · mất ${duration(run.finishedAt - run.startedAt)}` : ""}`;

  return (
    <div
      className={s.row}
      role="link"
      tabIndex={0}
      aria-label={`Open ${name}`}
      onClick={open}
      onKeyDown={(e) => e.key === "Enter" && e.target === e.currentTarget && open()}
    >
      <div className={s.stack} aria-hidden>
        {thumbs.length ? (
          thumbs.map((src, i) => (
            <div key={`${src.slice(-40)}-${i}`} className={`${s.stackImage} checker`} style={{ left: i * 10, zIndex: i }}>
              <img src={src} alt="" />
            </div>
          ))
        ) : (
          <div className={s.stackIcon}>
            <KindIcon size={20} />
          </div>
        )}
      </div>

      <div className={s.main}>
        <div className={s.name} title={name}>
          <span className={s.kind} title={run.kind === "workflow" ? "Workflow" : "Create"}>
            <KindIcon size={14} />
          </span>
          {name}
        </div>
        <div
          className={cx(
            s.statusLine,
            status.tone === "running" && s.running,
            status.tone === "failed" && s.failed,
            status.tone === "done" && s.done,
          )}
          title={status.text}
        >
          {status.text}
        </div>
        {active && (
          <div className={s.bar} role="progressbar" aria-valuenow={Math.round(run.progress * 100)}>
            <div
              className={cx(s.barFill, run.status === "queued" && s.barQueued)}
              style={run.status === "queued" ? undefined : { width: `${Math.max(3, run.progress * 100)}%` }}
            />
          </div>
        )}
      </div>

      <div className={s.time}>{time}</div>

      <div className={s.actions} onClick={(e) => e.stopPropagation()}>
        {active ? (
          <IconButton label="Cancel" onClick={cancel}>
            <Square size={15} />
          </IconButton>
        ) : (
          <>
            <IconButton label={again.label} title={again.title} onClick={runAgain}>
              <again.Icon size={16} />
            </IconButton>
            <IconButton label="Remove from history (images stay in their folder)" onClick={remove}>
              <X size={16} />
            </IconButton>
          </>
        )}
      </div>
    </div>
  );
}
