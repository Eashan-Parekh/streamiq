import { useEffect, useState } from "react";
import { useLoad } from "../hooks/useLoad";
import { api } from "../services/api";
import { Banner, Button, Card, StatusDot } from "./ui";

/** Twitch connection setup. Credentials are only ever entered into .env, never here. */
export function TwitchPanel({ hideWhenConnected = false }: { hideWhenConnected?: boolean }) {
  const { data, error, reload, loading } = useLoad(api.twitch, []);
  const [actionError, setActionError] = useState<string | null>(null);
  const pending = data?.device?.status === "pending";

  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(() => void reload(), 3000);
    return () => clearInterval(timer);
  }, [pending, reload]);

  const act = async (action: () => Promise<unknown>) => {
    try { await action(); setActionError(null); } catch (e) { setActionError((e as Error).message); }
    await reload();
  };

  if (hideWhenConnected && (!data || data.connected)) return null;
  return (
    <Card title="Twitch connection" aside={data && <StatusDot state={data.connected ? "connected" : "disconnected"} label={data.connected ? `Signed in as ${data.login}` : "Not connected"} />}>
      <div className="space-y-3 text-sm">
        {(error || actionError) && <Banner>{error || actionError}</Banner>}
        {data && !data.connected && data.error && <Banner tone="warn">{data.error}</Banner>}
        {data?.connected && data.missing_scopes.length > 0 && !pending && (
          <Banner tone="warn">
            Chat works, but this login is missing <code>{data.missing_scopes.join(", ")}</code>. Click <b>Reconnect Twitch</b> to authorize it.
            {!data.client_id_configured && " Add TWITCH_CLIENT_ID to .env first."}
          </Banner>
        )}
        {data?.connected && (
          <p className="text-soft">
            Token source: {data.token_source === "env" ? ".env (TWITCH_ACCESS_TOKEN)" : "Twitch device login"} · scopes: {data.scopes.join(", ")}
            {data.expires_at ? ` · current token expires ${new Date(data.expires_at * 1000).toLocaleString()}` : ""}
          </p>
        )}
        {data && !data.connected && !data.client_id_configured && (
          <ol className="list-decimal space-y-1.5 pl-5 text-soft">
            <li>Open <a className="text-accent underline" href="https://dev.twitch.tv/console/apps" target="_blank" rel="noreferrer">dev.twitch.tv/console/apps</a> and sign in.</li>
            <li>Find your existing application and click <b>Manage</b>. Copy its <b>Client ID</b>. Note the <b>Client Type</b>.</li>
            <li>In the project folder, copy <code>.env.example</code> to <code>.env</code> and set <code>TWITCH_CLIENT_ID</code>.</li>
            <li>Only if the Client Type is <b>Confidential</b>: set <code>TWITCH_CLIENT_SECRET</code> too. <b>New Secret</b> replaces the old one, so create one only if you no longer have it.</li>
            <li>Restart StreamIQ, then click <b>Connect Twitch</b> here.</li>
          </ol>
        )}
        {pending && data?.device && (
          <div className="rounded-lg border border-accent/40 bg-accent/10 p-4">
            <p>Open <a className="font-medium text-accent underline" href={data.device.verification_uri} target="_blank" rel="noreferrer">the Twitch activation page</a> and approve these permissions: <code>{data.requested_scopes.join(", ")}</code> (read chat, and create clips as you).</p>
            <p className="mt-2 text-xs text-mute">Code</p>
            <p className="font-mono text-2xl tracking-widest">{data.device.user_code}</p>
            <p className="mt-1 text-xs text-mute">Waiting for approval…</p>
          </div>
        )}
        {data?.device?.status === "failed" && <Banner>{data.device.error}</Banner>}
        <div className="flex gap-2">
          {data && !pending && (
            <Button variant={!data.connected || data.missing_scopes.length ? "primary" : "secondary"}
              disabled={!data.client_id_configured || loading} onClick={() => void act(api.deviceStart)}>
              {data.token_source ? "Reconnect Twitch" : "Connect Twitch"}
            </Button>
          )}
          <Button variant="ghost" disabled={loading} onClick={() => void reload()}>{loading ? "Checking…" : "Check again"}</Button>
          {data?.token_source === "device_login" && <Button variant="danger" onClick={() => void act(api.forgetToken)}>Forget saved token</Button>}
        </div>
      </div>
    </Card>
  );
}
