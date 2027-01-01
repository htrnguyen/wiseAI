// Hands images (and optionally a prompt or aspect) between Create, Library, and Video screens.
import { create } from "zustand";
import type { Asset, Video3DAspect } from "./api";

interface Handoff {
  images: Asset[];
  prompt: string | null;
  seq: number;
}

export const useHandoff = create<Handoff>(() => ({ images: [], prompt: null, seq: 0 }));

/** Queue images for Create; navigate to "/" afterwards. */
export function sendToCreate(images: Asset[], prompt: string | null = null) {
  useHandoff.setState((s) => ({ images, prompt, seq: s.seq + 1 }));
}

/** Create calls this once to take what was handed over. */
export function takeHandoff(): { images: Asset[]; prompt: string | null } {
  const { images, prompt } = useHandoff.getState();
  useHandoff.setState({ images: [], prompt: null });
  return { images, prompt };
}

interface VideoHandoff {
  images: Asset[];
  prompt: string | null;
  aspect: Video3DAspect | null;
  seq: number;
}

export const useVideoHandoff = create<VideoHandoff>(() => ({ images: [], prompt: null, aspect: null, seq: 0 }));

/** Queue images (and optional brief/aspect) for Video Studio; navigate to "/video3d" afterwards. */
export function sendToVideo(images: Asset[], prompt: string | null = null, aspect: Video3DAspect | null = null) {
  useVideoHandoff.setState((s) => ({ images, prompt, aspect, seq: s.seq + 1 }));
}

/** Video3D calls this once to take what was handed over. */
export function takeVideoHandoff(): { images: Asset[]; prompt: string | null; aspect: Video3DAspect | null } {
  const { images, prompt, aspect } = useVideoHandoff.getState();
  useVideoHandoff.setState({ images: [], prompt: null, aspect: null });
  return { images, prompt, aspect };
}
