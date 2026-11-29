import { useEffect, useState } from "react";
import { api } from "../services/api";
import type { Candidate, Clip } from "../types";
import { Button } from "./ui";

// Must match MAX_AGE_SECONDS in backend/app/services/clips.py (the server enforces it).
const MAX_AGE_SECONDS = 45;
const secondsLeft = (peak: number) => Math.max(0, Math.ceil(MAX_AGE_SECONDS - (Date.now() / 1000 - peak)));

/** Publishes a Twitch clip for a live detection. Two clicks, because it is public. */
export function ClipButton({ candidate }: { candidate: Candidate }) {
  const [created, setCreated] = useState<Clip | null>(null);
  const [left, setLeft] = useState(() => secondsLeft(candidate.peak));
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const clip = candidate.clip ?? created;

  useEffect(() => {
    setLeft(secondsLeft(candidate.peak));
    const timer = setInterval(() => setLeft(secondsLeft(candidate.peak)), 1000);
    return () => clearInterval(timer);
  }, [candidate.peak]);

  if (!candidate.live) return null;

  const create = async () => {
    setBusy(true); setError(null);
    try { setCreated(await api.createClip(candidate.candidate_id)); }
    catch (e) { setError((e as Error).message); }
    setBusy(false); setConfirming(false);
  };
  const link = (href: string | null, label: string) =>
    href && <a className="text-accent underline" href={href} target="_blank" rel="noreferrer">{label}</a>;
  const canTry = left > 0 && (!clip || clip.status === "failed");

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-soft">
      {clip?.status === "processing" && <span>Twitch is processing the clip… {link(clip.edit_url, "Edit on Twitch")}</span>}
      {clip?.status === "ready" && <span>✓ Clip created. {clip.url && link(clip.url, "Watch")} · {link(clip.edit_url, "Edit on Twitch")}</span>}
      {clip?.status === "unconfirmed" && <span>Clip requested, but not confirmed. {link(clip.edit_url, "Check on Twitch")}</span>}
      {clip?.status === "failed" && <span className="text-bad">{clip.error ?? "Twitch did not produce the clip."}</span>}
      {canTry && !confirming && (
        <>
          <Button className="h-7 text-xs" onClick={() => setConfirming(true)}>Create Twitch clip</Button>
          <span className="text-mute tabular-nums">{left}s left</span>
        </>
      )}
      {canTry && confirming && (
        <>
          <Button variant="primary" className="h-7 text-xs" disabled={busy} onClick={() => void create()}>
            {busy ? "Creating…" : "Publish clip on Twitch"}
          </Button>
          <Button variant="ghost" className="h-7 text-xs" disabled={busy} onClick={() => setConfirming(false)}>Cancel</Button>
          <span className="text-mute tabular-nums">Public, under your account · {left}s left</span>
        </>
      )}
      {!clip && left === 0 && <span className="text-mute">Too late to clip live. Use the VOD.</span>}
      {error && <span role="alert" className="text-bad">{error}</span>}
    </div>
  );
}
