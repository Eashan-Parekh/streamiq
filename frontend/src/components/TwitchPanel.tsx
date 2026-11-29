import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { useLoad } from "../hooks/useLoad";
import { usePoll } from "../hooks/usePoll";
import { toast } from "../hooks/useToast";
import { api } from "../services/api";
import { Banner, Button, ConfirmDialog, Panel, StatusDot } from "./ui";

/** Twitch connection setup. Credentials are only ever entered into .env, never here. */
export function TwitchPanel({ hideWhenConnected = false }: { hideWhenConnected?: boolean }) {
  const { data, error, reload, loading } = useLoad(api.twitch, []);
  const [actionError, setActionError] = useState<string | null>(null);
  const [forgetting, setForgetting] = useState(false);
  const pending = data?.device?.status === "pending";
  usePoll(reload, 3000, pending);

  const act = async (action: () => Promise<unknown>, done?: string) => {
    try { await action(); setActionError(null); if (done) toast(done); } catch (e) { setActionError((e as Error).message); }
    await reload();
  };

  if (hideWhenConnected && (!data || data.connected)) return null;
  const external = "text-accent hover:underline";
  return (
    <Panel title="Twitch connection" aside={data && <StatusDot state={data.connected ? "connected" : "disconnected"} label={data.connected ? `Signed in as ${data.login}` : "Not connected"} />}>
      <div className="space-y-3">
        {(error || actionError) && <Banner>{error || actionError}</Banner>}
        {!data && !error && <p className="text-mute">Checking the Twitch login…</p>}
        {data && !data.connected && data.error && <Banner tone="warn">{data.error}</Banner>}
        {data?.connected && data.missing_scopes.length > 0 && !pending && (
          <Banner tone="warn">
            Chat works, but this login is missing <code className="num">{data.missing_scopes.join(", ")}</code>. Click <b>Reconnect Twitch</b> to authorize it.
            {!data.client_id_configured && " Add TWITCH_CLIENT_ID to .env first."}
          </Banner>
        )}
        {data?.connected && (
          <dl className="grid grid-cols-[auto_1fr] gap-x-5 gap-y-1 text-xs">
            <dt className="text-mute">Login method</dt><dd>{data.token_source === "env" ? ".env (TWITCH_ACCESS_TOKEN)" : "Twitch device login"}</dd>
            <dt className="text-mute">Permissions</dt><dd className="num">{data.scopes.join(", ")}</dd>
            {data.expires_at && <><dt className="text-mute">Current token expires</dt><dd className="num">{new Date(data.expires_at * 1000).toLocaleString()}</dd></>}
          </dl>
        )}
        {data && !data.connected && !data.client_id_configured && (
          <ol className="list-decimal space-y-1 pl-5 text-soft">
            <li>Open <a className={external} href="https://dev.twitch.tv/console/apps" target="_blank" rel="noreferrer">dev.twitch.tv/console/apps</a> and sign in.</li>
            <li>Find or register your application, click <b>Manage</b> and copy its <b>Client ID</b>. Note the <b>Client Type</b>.</li>
            <li>In the project folder, copy <code className="num">.env.example</code> to <code className="num">.env</code> and set <code className="num">TWITCH_CLIENT_ID</code>.</li>
            <li>Only if the type is <b>Confidential</b>: set <code className="num">TWITCH_CLIENT_SECRET</code> too. <b>New Secret</b> replaces the old one.</li>
            <li>Restart StreamIQ, then click <b>Connect Twitch</b> here.</li>
          </ol>
        )}
        {pending && data?.device && (
          <div className="animate-enter rounded-md border border-accent/40 bg-accent/5 p-3.5">
            <p>Open <a className={external} href={data.device.verification_uri} target="_blank" rel="noreferrer">the Twitch activation page</a> and approve: <code className="num">{data.requested_scopes.join(", ")}</code> (read chat, and create clips as you).</p>
            <p className="mt-2 text-xs text-mute">Code</p>
            <p className="num text-2xl tracking-[0.25em]">{data.device.user_code}</p>
            <p className="mt-1 text-xs text-mute">Waiting for approval…</p>
          </div>
        )}
        {data?.device?.status === "failed" && <Banner>{data.device.error}</Banner>}
        <div className="flex flex-wrap gap-2">
          {data && !pending && (
            <Button variant={!data.connected || data.missing_scopes.length ? "primary" : "secondary"} disabled={!data.client_id_configured || loading} onClick={() => void act(api.deviceStart)}>
              {data.token_source ? "Reconnect Twitch" : "Connect Twitch"}
            </Button>
          )}
          <Button variant="ghost" icon={RefreshCw} busy={loading} onClick={() => void reload()}>Check again</Button>
          {data?.token_source === "device_login" && <Button variant="danger" onClick={() => setForgetting(true)}>Forget saved login</Button>}
        </div>
      </div>
      <ConfirmDialog open={forgetting} title="Forget the saved Twitch login?" confirmLabel="Forget login" onClose={() => setForgetting(false)}
        onConfirm={() => void act(api.forgetToken, "Saved login removed.")}>
        StreamIQ deletes its cached token. You will need to approve a new code before capturing or clipping again.
      </ConfirmDialog>
    </Panel>
  );
}
