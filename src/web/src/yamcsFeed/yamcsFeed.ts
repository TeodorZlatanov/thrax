import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import { isRecord } from "../telemetry/yamcsApi";

/** What the feed uses of a browser's WebSocket; a test stands in for it. */
export type FeedSocket = {
  onopen: (() => void) | null;
  onclose: (() => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  send: (text: string) => void;
  close: () => void;
};

/** Who hears a subscription. */
export type FeedListener = {
  /**
   * Yamcs accepted the subscription, at first or after a reconnect. Nothing that changed before
   * this is heard, however short the interruption.
   */
  onStart?: () => void;
  /** Each message's data, unchecked. After a reconnect Yamcs starts the subscription over. */
  onData: (data: unknown) => void;
  /** True once nothing can be heard for `SILENT_AFTER_MS`, false when it can again. */
  onLost: (lost: boolean) => void;
};

type Subscription = {
  topic: string;
  options: object;
  listener: FeedListener;
  /** The id of the newest request, until Yamcs accepts it. */
  requestId: number | null;
  /** What its messages carry, once accepted. */
  call: number | null;
  /** The last moment it could have heard something, while it isn't accepted. */
  waitingSinceMs: number;
  lost: boolean;
};

/**
 * How long Yamcs may be silent. It ticks every real second, also while a Scenario run is paused,
 * so silence is the link's and never the spacecraft's. With `CHECK_EVERY_MS` on top, a loss shows
 * within the 3 seconds the polled endpoints take.
 */
const SILENT_AFTER_MS = 2500;
const CHECK_EVERY_MS = 500;
const TRY_AGAIN_AFTER_MS = 1000;
/** How long the socket outlives its last listener, so that changing screens keeps it. */
const CLOSE_AFTER_MS = 2000;

/** The instance whose time is the heartbeat; the Live Mission's is always there. */
const HEARTBEAT = { instance: LIVE_ADDRESSES.yamcsInstance, processor: "realtime" };

/**
 * Yamcs's changes over one WebSocket: opened for the first listener, kept alive while anyone
 * listens, and closed after the last. It is the only place the web app opens one.
 */
export class YamcsFeed {
  private readonly connect: () => FeedSocket;
  private socket: FeedSocket | null = null;
  private open = false;
  private lastHeardMs = 0;
  private lastRequestId = 0;
  /** The id of the newest request for the heartbeat, until Yamcs accepts it. */
  private heartbeatRequestId: number | null = null;
  private readonly subscriptions = new Set<Subscription>();
  /** Requests whose listener left before Yamcs accepted them. */
  private readonly abandoned = new Set<number>();
  private checks: ReturnType<typeof setInterval> | undefined;
  private reconnect: ReturnType<typeof setTimeout> | undefined;
  private closing: ReturnType<typeof setTimeout> | undefined;

  constructor(connect: () => FeedSocket) {
    this.connect = connect;
  }

  /** Hear `topic` until the returned function is called. */
  subscribe(topic: string, options: object, listener: FeedListener): () => void {
    const subscription: Subscription = {
      topic,
      options,
      listener,
      requestId: null,
      call: null,
      waitingSinceMs: Date.now(),
      lost: false,
    };
    this.subscriptions.add(subscription);
    clearTimeout(this.closing);
    if (this.checks === undefined) this.start();
    else if (this.open) this.request(subscription);
    return () => this.unsubscribe(subscription);
  }

  private start(): void {
    this.lastHeardMs = Date.now();
    this.checks = setInterval(() => this.check(), CHECK_EVERY_MS);
    this.connectNow();
  }

  private stop(): void {
    clearInterval(this.checks);
    clearTimeout(this.reconnect);
    this.checks = undefined;
    this.leaveSocket();
  }

  private unsubscribe(subscription: Subscription): void {
    if (!this.subscriptions.delete(subscription)) return;
    if (subscription.call !== null) this.cancel(subscription.call);
    else if (subscription.requestId !== null) this.abandoned.add(subscription.requestId);
    if (this.subscriptions.size === 0) {
      this.closing = setTimeout(() => this.stop(), CLOSE_AFTER_MS);
    }
  }

  private connectNow(): void {
    const socket = this.connect();
    this.socket = socket;
    this.lastHeardMs = Date.now();
    // A socket already left may still say something; only the current one counts.
    socket.onopen = () => {
      if (this.socket !== socket) return;
      this.open = true;
      this.requestHeartbeat();
      for (const subscription of this.subscriptions) this.request(subscription);
    };
    socket.onclose = () => {
      if (this.socket === socket) this.tryAgain();
    };
    socket.onmessage = (event) => {
      if (this.socket === socket) this.hear(event.data);
    };
  }

  private leaveSocket(): void {
    const socket = this.socket;
    this.socket = null;
    this.open = false;
    this.abandoned.clear();
    for (const subscription of this.subscriptions) {
      if (subscription.call !== null) subscription.waitingSinceMs = this.lastHeardMs;
      subscription.call = null;
      subscription.requestId = null;
    }
    socket?.close();
  }

  private tryAgain(): void {
    this.leaveSocket();
    clearTimeout(this.reconnect);
    this.reconnect = setTimeout(() => this.connectNow(), TRY_AGAIN_AFTER_MS);
  }

  private nextRequestId(): number {
    this.lastRequestId += 1;
    return this.lastRequestId;
  }

  private send(message: object): void {
    this.socket?.send(JSON.stringify(message));
  }

  private requestHeartbeat(): void {
    this.heartbeatRequestId = this.nextRequestId();
    this.send({ type: "time", id: this.heartbeatRequestId, options: HEARTBEAT });
  }

  private request(subscription: Subscription): void {
    subscription.requestId = this.nextRequestId();
    this.send({
      type: subscription.topic,
      id: subscription.requestId,
      options: subscription.options,
    });
  }

  private cancel(call: number): void {
    if (this.open) this.send({ type: "cancel", options: { call } });
  }

  private hear(text: unknown): void {
    let message: unknown;
    try {
      message = JSON.parse(String(text));
    } catch {
      // Not Yamcs speaking, so not a sign of life either: if it goes on, the feed is lost.
      return;
    }
    if (!isRecord(message)) return;
    this.lastHeardMs = Date.now();
    if (message.type === "reply") this.hearReply(message);
    else {
      for (const subscription of this.subscriptions) {
        if (subscription.call !== null && subscription.call === message.call) {
          subscription.listener.onData(message.data);
        }
      }
    }
  }

  private hearReply(message: Record<string, unknown>): void {
    if (!isRecord(message.data)) return;
    const { replyTo, exception } = message.data;
    if (typeof replyTo !== "number") return;
    if (this.abandoned.delete(replyTo)) {
      if (typeof message.call === "number") this.cancel(message.call);
      return;
    }
    const accepted = exception === undefined && typeof message.call === "number";
    if (replyTo === this.heartbeatRequestId) {
      this.heartbeatRequestId = null;
      if (!accepted) this.later(() => this.requestHeartbeat());
      return;
    }
    const subscription = [...this.subscriptions].find((each) => each.requestId === replyTo);
    if (subscription === undefined) return;
    subscription.requestId = null;
    if (accepted) {
      subscription.call = message.call as number;
      this.setLost(subscription, false);
      subscription.listener.onStart?.();
      return;
    }
    this.later(() => {
      if (this.subscriptions.has(subscription)) this.request(subscription);
    });
  }

  /**
   * Ask again in a moment, on the same socket. Yamcs answers before each of its instances is
   * ready, so a refusal is taken as "not yet": until it is accepted, the listener is told it is
   * lost.
   */
  private later(ask: () => void): void {
    const socket = this.socket;
    setTimeout(() => {
      if (this.socket === socket && this.open) ask();
    }, TRY_AGAIN_AFTER_MS);
  }

  private check(): void {
    const now = Date.now();
    for (const subscription of this.subscriptions) {
      const since = subscription.call === null ? subscription.waitingSinceMs : this.lastHeardMs;
      if (now - since >= SILENT_AFTER_MS) this.setLost(subscription, true);
    }
    if (this.socket !== null && now - this.lastHeardMs >= SILENT_AFTER_MS) this.tryAgain();
  }

  private setLost(subscription: Subscription, lost: boolean): void {
    if (subscription.lost === lost) return;
    subscription.lost = lost;
    subscription.listener.onLost(lost);
  }
}

/** The tab's one feed, through the proxy that served the page. */
export const yamcsFeed = new YamcsFeed(() => {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  // A WebSocket's handlers take events the feed has no use for, so its type is wider.
  return new WebSocket(`${scheme}://${location.host}/yamcs/api/websocket`) as FeedSocket;
});
