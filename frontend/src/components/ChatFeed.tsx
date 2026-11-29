import { ArrowDown, MessageSquare } from "lucide-react";
import { memo, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useLive, type FeedMessage } from "../hooks/useLive";
import { clock } from "../services/format";
import { Button, Empty, Panel } from "./ui";

// Rows never change once received, so each renders (and fades in) only once.
const Row = memo(function Row({ message: m }: { message: FeedMessage }) {
  return (
    <li className="flex animate-fade gap-2 px-3 py-px hover:bg-raised/60">
      <span className="num shrink-0 text-[11px] leading-5 text-mute">{clock(m.ts)}</span>
      <span className="line-clamp-3 min-w-0 break-words" title={m.text.length > 160 ? m.text : undefined}>
        <span className="font-semibold" style={{ color: m.color ? `color-mix(in srgb, ${m.color} 60%, white)` : "var(--color-accent)" }}>{m.username}</span>
        <span className="ml-1.5 text-soft">{m.text}</span>
      </span>
    </li>
  );
});

export function ChatFeed({ connected }: { connected: boolean }) {
  const messages = useLive((s) => s.messages);
  const box = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const [paused, setPaused] = useState(false);
  useLayoutEffect(() => { if (pinned.current && box.current) box.current.scrollTop = box.current.scrollHeight; }, [messages]);
  useEffect(() => { if (!messages.length) { pinned.current = true; setPaused(false); } }, [messages.length]);
  const jump = () => { pinned.current = true; setPaused(false); box.current?.scrollTo({ top: box.current.scrollHeight, behavior: "smooth" }); };
  return (
    <Panel flush title="Live chat" aside={<span className="num">{messages.length ? `latest ${messages.length}` : ""}</span>} className="flex flex-col">
      <div className="relative">
        <div ref={box} tabIndex={0} aria-label="Chat messages" className="h-[30rem] overflow-y-auto py-1.5 text-[13px] leading-5 xl:h-[calc(100vh-17rem)] xl:min-h-[26rem]"
          onScroll={(e) => {
            const el = e.currentTarget;
            const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 32;
            // A smooth jump passes through positions above the bottom; only user scrolling up should unpin.
            if (atBottom) { pinned.current = true; setPaused(false); }
          }}
          onWheel={(e) => { if (e.deltaY < 0) { pinned.current = false; setPaused(true); } }}
          onTouchMove={() => { pinned.current = false; setPaused(true); }}
          onPointerDown={() => { pinned.current = false; setPaused(true); }}
          onKeyDown={(e) => { if (["ArrowUp", "PageUp", "Home"].includes(e.key)) { pinned.current = false; setPaused(true); } }}>
          {messages.length ? <ul>{messages.map((m) => <Row key={m.key} message={m} />)}</ul>
            : <Empty icon={MessageSquare} title={connected ? "Waiting for messages" : "Not connected"}>{connected ? "Quiet or offline channels may send nothing." : "Connect to a channel to read its chat."}</Empty>}
        </div>
        {paused && messages.length > 0 && <Button size="sm" icon={ArrowDown} onClick={jump} className="absolute bottom-2 left-1/2 -translate-x-1/2 animate-enter shadow-lg">Jump to latest</Button>}
      </div>
    </Panel>
  );
}
