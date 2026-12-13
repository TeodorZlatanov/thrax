import { vi } from "vitest";

import type { FeedSocket } from "./yamcsFeed";

type Sent = { type: string; id?: number; options: Record<string, unknown> };

/** A WebSocket to Yamcs that a test answers for. */
export class FakeSocket implements FeedSocket {
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  closed = false;
  readonly sent: Sent[] = [];
  private nextCall = 100;
  readonly url: string;

  constructor(url = "") {
    this.url = url;
  }

  send(text: string): void {
    this.sent.push(JSON.parse(text) as Sent);
  }

  close(): void {
    this.closed = true;
  }

  /** The requests of one type, oldest first. */
  requests(type: string): Sent[] {
    return this.sent.filter((each) => each.type === type);
  }

  say(message: object): void {
    this.onmessage?.({ data: JSON.stringify(message) });
  }

  /** Accept a subscription, as Yamcs does, and return the call its data will carry. */
  accept(request: Sent): number {
    this.nextCall += 1;
    this.say({ type: "reply", call: this.nextCall, data: { replyTo: request.id } });
    return this.nextCall;
  }

  refuse(request: Sent): void {
    const exception = { code: 404, type: "NotFoundException", msg: "No such instance" };
    this.say({ type: "reply", data: { replyTo: request.id, exception } });
  }

  /** Open, and accept every subscription asked for so far. */
  open(): void {
    this.onopen?.();
    for (const request of this.sent) if (request.type !== "cancel") this.accept(request);
  }

  /** The once-a-second time message. */
  tick(): void {
    this.say({ type: "time", call: 1, data: { value: "2026-10-30T04:05:33.000Z" } });
  }

  /** Yamcs or the proxy ends the connection. */
  drop(): void {
    this.onclose?.();
  }
}

/** Put `FakeSocket` in the browser's place; returns every socket opened, oldest first. */
export function stubSockets(): FakeSocket[] {
  const sockets: FakeSocket[] = [];
  vi.stubGlobal(
    "WebSocket",
    class extends FakeSocket {
      constructor(url: string) {
        super(url);
        sockets.push(this);
      }
    },
  );
  return sockets;
}
