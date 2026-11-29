import { ExternalLink, Scissors } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "../hooks/useToast";
import { api } from "../services/api";
import type { Candidate, Clip } from "../types";
import { Button } from "./ui";

// Must match MAX_AGE_SECONDS in backend/app/services/clips.py (the server enforces it).
const MAX_AGE_SECONDS = 45;
const secondsLeft = (peak: number) => Math.max(0, Math.ceil(MAX_AGE_SECONDS - (Date.now() / 1000 - peak)));

export function ClipLink({ href, children }: { href: string | null; children: string }) {
  if (!href) return null;
  return <a className="inline-flex items-center gap-1 text-accent hover:underline" href={href} target="_blank" rel="noreferrer">{children}<ExternalLink aria-hidden className="size-3" /></a>;
}

/** Publishes a Twitch clip for a live detection. Two clicks, because it is public. */
export function ClipButton({ candidate }: { candidate: Candidate }) {
  const [created, setCreated] = useState<Clip | null>(null);
  const [left, setLeft] = useState(() => secondsLeft(candidate.peak));
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const clip = candidate.clip ?? created;

  useEffect(() => { setCreated(null); setConfirming(false); setError(null); }, [candidate.candidate_id]);
  useEffect(() => {
    setLeft(secondsLeft(candidate.peak));
    if (secondsLeft(candidate.peak) === 0) return;
    const timer = setInterval(() => setLeft(secondsLeft(candidate.peak)), 1000);
    return () => clearInterval(timer);
  }, [candidate.peak]);

  if (!candidate.live) return null;

  const create = async () => {
    setBusy(true); setError(null);
    try { setCreated(await api.createClip(candidate.candidate_id)); toast("Clip requested. Twitch is processing it."); }
    catch (e) { setError((e as Error).message); }
    setBusy(false); setConfirming(false);
  };
  const canTry = left > 0 && (!clip || clip.status === "failed");

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-soft">
      {clip?.status === "processing" && <><span>Twitch is processing the clip…</span><ClipLink href={clip.edit_url}>Edit on Twitch</ClipLink></>}
      {clip?.status === "ready" && <><span className="text-good">Clip published</span><ClipLink href={clip.url}>Watch</ClipLink><ClipLink href={clip.edit_url}>Edit on Twitch</ClipLink></>}
      {clip?.status === "unconfirmed" && <><span>Requested, not confirmed.</span><ClipLink href={clip.edit_url}>Check on Twitch</ClipLink></>}
      {clip?.status === "failed" && <span className="text-bad">{clip.error ?? "Twitch did not produce the clip."}</span>}
      {canTry && !confirming && (
        <><Button size="sm" icon={Scissors} onClick={() => setConfirming(true)}>Create Twitch clip</Button><span className="num text-mute">{left}s left</span></>
      )}
      {canTry && confirming && (
        <>
          <Button size="sm" variant="primary" busy={busy} onClick={() => void create()}>Publish clip on Twitch</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => setConfirming(false)}>Cancel</Button>
          <span className="text-mute">Public, under your account · <span className="num">{left}s</span></span>
        </>
      )}
      {!clip && left === 0 && <span className="text-mute">Too late to clip live. Use the VOD.</span>}
      {error && <span role="alert" className="text-bad">{error}</span>}
    </div>
  );
}
