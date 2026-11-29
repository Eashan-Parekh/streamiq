export type Timing = "absolute" | "relative";

export interface Point { ts: number; rate: number | null; unique: number; baseline: number | null; score: number | null }

export interface Excerpt { ts: number; time: string; username: string; text: string }

export interface Candidate {
  candidate_id: string; analysis_id?: string; channel: string | null; timing: Timing;
  start: number; peak: number; end: number; event_start: number; event_end: number; duration_seconds: number;
  score: number; reasons: string[]; message_count: number; unique_chatters: number;
  excerpts: Excerpt[]; component_scores: Record<string, number>;
  metrics: { window: Record<string, unknown>; baseline: Record<string, number>; elevated_seconds: number; instant_score: number; threshold: number };
  final: boolean;
  live?: boolean; clip?: Clip;
}

export interface Clip {
  id: string | null; edit_url: string | null; url: string | null; error?: string; title?: string | null; created_at: number;
  status: "processing" | "ready" | "failed" | "unconfirmed";
}

export interface MonitorConfig { channels: string[]; enabled: boolean; auto_clip: boolean; clip_threshold: number; max_concurrent: number }

export interface MonitorStatus {
  config: MonitorConfig; error: string | null; checked_at: number | null; active: number;
  channels: {
    channel: string; state: string; live: boolean; error: string | null; messages_per_second: number | null; activity: string | null;
    score: number | null; message_count: number | null; candidate_count: number | null; analysis_id: string | null;
  }[];
}

export interface Summary {
  message_count: number; unique_chatters: number; span_seconds: number; scored_seconds: number;
  candidate_count: number; threshold: number; warnings: string[];
  segments: { start_label: string; end_label: string; messages: number; scored_seconds: number }[];
}

export interface Analysis {
  id: string; session_id: string; source: "live" | "offline"; channel: string | null; source_name: string | null;
  timing: Timing; summary: Summary; timeline: Point[]; created_at: string; settings: DetectionSettings;
}

export interface ImportReport {
  total_records: number; imported: number; skipped: number; duplicates: number; timing: string;
  skip_reasons: Record<string, number>; issues: { record: number; reason: string; sample: string }[]; warnings: string[];
}

export interface Session {
  id: string; kind: "live" | "import"; status: string; channel: string | null; source_name: string | null;
  timing: Timing; message_count: number; first_ts: number | null; created_at: string;
  latest_analysis_id: string | null; candidate_count: number; import_report: ImportReport;
}

export interface ImportResponse { session: Session | null; report: ImportReport; already_imported: boolean }

export interface Job { id: string; status: "queued" | "running" | "completed" | "failed"; progress: number; analysis_id: string | null; error: string | null }

export interface Recording {
  session_id: string; analysis_id: string; started_at: number; message_count: number; unique_chatters: number;
  candidate_count: number; jsonl_path: string; txt_path: string;
}

export type ConnectionState = "disconnected" | "connecting" | "connected" | "reconnecting" | "error";

export interface LiveStats {
  state: ConnectionState; channel: string | null; capturing: boolean; messages_seen: number; messages_per_second: number;
  unique_chatters_window: number; window_seconds: number | null; activity: string; warmup_seconds_left: number | null;
  baseline_rate: number | null; score: number; threshold: number | null; signals: Record<string, number>;
  top: { emote?: string | null; emote_users?: number; phrase?: string | null; phrase_users?: number };
  reconnects: number; malformed: number; recording: Recording | null; last_recording: Recording | null;
}

export interface LiveMessage { id: string | null; ts: number; time: string; username: string; text: string; emotes: string[]; color: string | null }

export interface TwitchStatus {
  client_id_configured: boolean; client_secret_configured: boolean; token_source: "device_login" | "env" | null;
  requested_scopes: string[]; missing_scopes: string[]; connected: boolean; login: string | null; scopes: string[]; expires_at: number | null; error: string | null;
  device: { status: "pending" | "authorized" | "failed"; user_code: string; verification_uri: string; error: string | null } | null;
}

export type Weights = Record<"velocity" | "participation" | "emotes" | "reactions" | "persistence", number>;

export interface DetectionSettings {
  sensitivity: number; window_seconds: number; step_seconds: number; baseline_seconds: number; min_history_seconds: number;
  recent_seconds: number; context_before_seconds: number; context_after_seconds: number; merge_gap_seconds: number;
  min_messages: number; min_unique_users: number; max_messages_per_user: number; min_signals: number;
  persistence_full_seconds: number; gap_reset_seconds: number; max_excerpts: number; weights: Weights;
}
