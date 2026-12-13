import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FakeSocket } from "./fakeSocket";
import { YamcsFeed } from "./yamcsFeed";

const MODE = { instance: "thrax", processor: "realtime", id: [{ name: "/BALKAN2/OBC_MODE" }] };

let sockets: FakeSocket[];
let feed: YamcsFeed;

beforeEach(() => {
  vi.useFakeTimers();
  sockets = [];
  feed = new YamcsFeed(() => {
    const socket = new FakeSocket();
    sockets.push(socket);
    return socket;
  });
});
afterEach(() => vi.useRealTimers());

function subscribe(options: object = MODE) {
  const heard: unknown[] = [];
  const lost: boolean[] = [];
  const stop = feed.subscribe("parameters", options, {
    onData: (data) => heard.push(data),
    onLost: (isLost) => lost.push(isLost),
  });
  return { heard, lost, stop };
}

/** Tick once a second, as Yamcs does, for `seconds`. */
function ticking(socket: FakeSocket, seconds: number) {
  for (let second = 0; second < seconds; second++) {
    socket.tick();
    vi.advanceTimersByTime(1000);
  }
}

describe("the Yamcs feed", () => {
  it("opens one socket however many listen, and hands each its own data", () => {
    const first = subscribe();
    const second = subscribe({ ...MODE, instance: "thrax-scenario" });
    expect(sockets).toHaveLength(1);
    const [socket] = sockets;
    socket.onopen?.();
    const [one, two] = socket.requests("parameters");
    const [firstCall, secondCall] = [socket.accept(one), socket.accept(two)];

    socket.say({ type: "parameters", call: secondCall, data: { values: ["run"] } });
    socket.say({ type: "parameters", call: firstCall, data: { values: ["live"] } });

    expect(first.heard).toEqual([{ values: ["live"] }]);
    expect(second.heard).toEqual([{ values: ["run"] }]);
  });

  it("tells a listener each time it starts over, also after a break too short to show", () => {
    const onStart = vi.fn();
    const onLost = vi.fn();
    feed.subscribe("commands", { instance: "thrax" }, { onStart, onData: () => {}, onLost });
    expect(onStart).not.toHaveBeenCalled();
    sockets[0].open();
    expect(onStart).toHaveBeenCalledTimes(1);

    sockets[0].drop();
    vi.advanceTimersByTime(1000);
    sockets[1].open();

    expect(onStart).toHaveBeenCalledTimes(2);
    expect(onLost).not.toHaveBeenCalled();
  });

  it("subscribes at once on a socket already open", () => {
    subscribe();
    sockets[0].open();

    subscribe({ ...MODE, instance: "thrax-scenario" });

    expect(sockets).toHaveLength(1);
    expect(sockets[0].requests("parameters")).toHaveLength(2);
  });

  it("is never lost while Yamcs ticks, however long the spacecraft is quiet", () => {
    const { lost } = subscribe();
    sockets[0].open();

    ticking(sockets[0], 600);

    expect(lost).toEqual([]);
  });

  it("is lost within 3 seconds of Yamcs falling silent, and tries a new socket", () => {
    const { lost } = subscribe();
    sockets[0].open();
    ticking(sockets[0], 5);
    sockets[0].tick();

    vi.advanceTimersByTime(2000);
    expect(lost).toEqual([]);
    vi.advanceTimersByTime(1000);

    expect(lost).toEqual([true]);
    expect(sockets[0].closed).toBe(true);
    vi.advanceTimersByTime(1000);
    expect(sockets).toHaveLength(2);
  });

  it("subscribes again after a drop, and is back with the first accepted subscription", () => {
    const { heard, lost } = subscribe();
    sockets[0].open();
    ticking(sockets[0], 2);
    sockets[0].drop();
    // Yamcs is down: each try is closed at once, as by the proxy's 502.
    for (let second = 0; second < 5; second++) {
      vi.advanceTimersByTime(1000);
      sockets.at(-1)?.drop();
    }
    expect(lost).toEqual([true]);

    vi.advanceTimersByTime(1000);
    const socket = sockets.at(-1);
    socket?.onopen?.();
    const call = socket?.accept(socket.requests("parameters")[0]);
    socket?.say({ type: "parameters", call, data: { values: ["new"] } });

    expect(lost).toEqual([true, false]);
    expect(heard).toEqual([{ values: ["new"] }]);
  });

  it("doesn't call a short drop lost", () => {
    const { lost } = subscribe();
    sockets[0].open();
    ticking(sockets[0], 2);
    sockets[0].drop();

    vi.advanceTimersByTime(1000);
    sockets[1].open();
    ticking(sockets[1], 3);

    expect(lost).toEqual([]);
  });

  it("asks again for a subscription Yamcs isn't ready for, lost until it is", () => {
    const { lost } = subscribe();
    const [socket] = sockets;
    socket.onopen?.();
    socket.accept(socket.requests("time")[0]);
    for (let second = 0; second < 4; second++) {
      socket.refuse(socket.requests("parameters").at(-1)!);
      socket.tick();
      vi.advanceTimersByTime(1000);
    }
    expect(socket.requests("parameters").length).toBeGreaterThanOrEqual(4);
    expect(lost).toEqual([true]);

    socket.accept(socket.requests("parameters").at(-1)!);

    expect(lost).toEqual([true, false]);
    expect(sockets).toHaveLength(1);
  });

  it("asks again for the heartbeat too, or a quiet spacecraft would look like a lost link", () => {
    const { lost } = subscribe();
    const [socket] = sockets;
    socket.onopen?.();
    socket.refuse(socket.requests("time")[0]);
    socket.accept(socket.requests("parameters")[0]);
    vi.advanceTimersByTime(1000);
    expect(socket.requests("time")).toHaveLength(2);

    socket.accept(socket.requests("time")[1]);
    ticking(socket, 10);

    expect(lost).toEqual([]);
    expect(sockets).toHaveLength(1);
  });

  it("cancels a subscription no one listens to, and closes the socket after the last", () => {
    const first = subscribe();
    const second = subscribe();
    const [socket] = sockets;
    socket.onopen?.();
    const [one, two] = socket.requests("parameters");
    const firstCall = socket.accept(one);
    socket.accept(two);

    first.stop();
    socket.say({ type: "parameters", call: firstCall, data: { values: ["late"] } });

    expect(socket.requests("cancel").map((each) => each.options)).toEqual([{ call: firstCall }]);
    expect(first.heard).toEqual([]);
    expect(socket.closed).toBe(false);

    second.stop();
    vi.advanceTimersByTime(5000);
    expect(socket.closed).toBe(true);
    expect(sockets).toHaveLength(1);
  });

  it("keeps the socket from one screen to the next", () => {
    const first = subscribe();
    sockets[0].open();

    first.stop();
    subscribe();
    ticking(sockets[0], 6);

    expect(sockets).toHaveLength(1);
    expect(sockets[0].closed).toBe(false);
  });

  it("cancels a subscription stopped before Yamcs accepted it", () => {
    subscribe();
    const second = subscribe();
    const [socket] = sockets;
    socket.onopen?.();
    const request = socket.requests("parameters")[1];
    second.stop();

    const call = socket.accept(request);

    expect(socket.requests("cancel").map((each) => each.options)).toEqual([{ call }]);
  });

  it("passes over a message it can't read", () => {
    const { heard } = subscribe();
    const [socket] = sockets;
    socket.onopen?.();
    const call = socket.accept(socket.requests("parameters")[0]);

    socket.onmessage?.({ data: "<html>" });
    socket.onmessage?.({ data: "null" });
    socket.say({ type: "parameters", call, data: { values: ["good"] } });

    expect(heard).toEqual([{ values: ["good"] }]);
  });
});
