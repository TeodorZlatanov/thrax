import { useEffect, useMemo, useRef, useState } from "react";

import type { MissionAddresses } from "../mission/missionAddresses";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { LOST_AFTER_MS } from "../polling/usePoll";
import { yamcsFeed } from "./yamcsFeed";
import { askThrax } from "../session/askThrax";

const READ_AGAIN_AFTER_MS = 1000;

/** A mission's instance in Yamcs, which is all that a Yamcs address depends on. */
export type YamcsInstance = Pick<MissionAddresses, "yamcsInstance">;

/** A record Yamcs keeps, such as the command history: where to read it, and what changes it. */
export type YamcsRecord<T> = {
  /** Where the whole record is read. */
  url: (instance: YamcsInstance) => string;
  /** Check the whole record; throws on a bad shape. */
  parse: (body: unknown) => T;
  /** The subscription that announces its changes. */
  subscription: (instance: YamcsInstance) => { topic: string; options: object };
  /**
   * The record after one announced change; throws on one it can't read. A change announced while
   * the record was being read may already be in it, so applying one twice must change nothing.
   * Returning the same object says nothing changed, and nothing is drawn again.
   */
  change: (record: T, data: unknown) => T;
};

/** A record as far as it is known. */
export type KnownRecord<T> = {
  /** Null until it is first read; kept, though out of date, while `lost`. */
  latest: T | null;
  /** Yamcs can't be heard, or hasn't been read since, so `latest` may be out of date. */
  lost: boolean;
};

/**
 * Read `record` each time its subscription starts, and change it as Yamcs announces each change,
 * calling `show` with what is new. Returns the function that stops it.
 */
function follow<T>(
  record: YamcsRecord<T>,
  instance: YamcsInstance,
  show: (changed: Partial<KnownRecord<T>>) => void,
): () => void {
  let latest: T | null = null;
  /** The changes announced while the record is being read, in order. */
  let announcedWhileReading: unknown[] = [];
  let reading: AbortController | null = null;
  let readAgain: ReturnType<typeof setTimeout> | undefined;
  let unreadTimer: ReturnType<typeof setTimeout> | undefined;

  const stopReading = () => {
    reading?.abort();
    reading = null;
    clearTimeout(readAgain);
  };
  const read = async () => {
    stopReading();
    const current = new AbortController();
    reading = current;
    announcedWhileReading = [];
    unreadTimer ??= setTimeout(() => show({ lost: true }), LOST_AFTER_MS);
    try {
      const signal = AbortSignal.any([current.signal, AbortSignal.timeout(LOST_AFTER_MS)]);
      const response = await askThrax(record.url(instance), { signal });
      if (!response.ok) throw new Error(`Yamcs answered ${response.status}`);
      const body: unknown = await response.json();
      if (current.signal.aborted) return;
      latest = announcedWhileReading.reduce(record.change, record.parse(body));
      reading = null;
      clearTimeout(unreadTimer);
      unreadTimer = undefined;
      show({ latest, lost: false });
    } catch {
      // Until a read succeeds, `unreadTimer` says the record is lost.
      if (!current.signal.aborted) {
        readAgain = setTimeout(() => void read(), READ_AGAIN_AFTER_MS);
      }
    }
  };
  const hear = (data: unknown) => {
    if (reading !== null) announcedWhileReading.push(data);
    if (latest === null) return;
    try {
      const changed = record.change(latest, data);
      if (changed === latest) return;
      latest = changed;
      show({ latest });
    } catch {
      // A change that can't be read is still in the whole record.
      if (reading === null) void read();
    }
  };

  const { topic, options } = record.subscription(instance);
  const unsubscribe = yamcsFeed.subscribe(topic, options, {
    onStart: () => void read(),
    onData: hear,
    onLost: (isLost) => {
      // Hearing Yamcs again isn't enough: the record is lost until the read that follows.
      if (!isLost) return;
      stopReading();
      show({ lost: true });
    },
  });
  return () => {
    unsubscribe();
    stopReading();
    clearTimeout(unreadTimer);
  };
}

/** Whose record it is, and the Yamcs instance that keeps it. */
export type RecordOwner = Pick<MissionAddresses, "yamcsInstance" | "mission">;

const UNREAD: KnownRecord<never> = { latest: null, lost: false };

/**
 * The same record of several missions' Yamcs instances, kept up by the Yamcs feed, by mission.
 * `record` must be a constant, such as one defined at module level.
 */
export function useYamcsRecords<T>(
  record: YamcsRecord<T>,
  owners: readonly RecordOwner[],
): ReadonlyMap<string, KnownRecord<T>> {
  // Every Scenario run has the same instance, so the mission says whose record this is.
  const [known, setKnown] = useState<ReadonlyMap<string, KnownRecord<T>>>(new Map());
  const wanted = owners.map((each) => `${each.mission} ${each.yamcsInstance}`).join("\n");
  const followed = useRef(new Map<string, () => void>());
  useEffect(() => {
    const running = followed.current;
    const now = new Set(wanted.split("\n"));
    // One that joins or leaves doesn't interrupt the others.
    for (const [owner, stop] of running) if (!now.has(owner)) stop();
    for (const owner of now) {
      if (running.has(owner)) continue;
      const [mission, yamcsInstance] = owner.split(" ");
      const stop = follow(record, { yamcsInstance }, (changed) =>
        setKnown((previous) =>
          new Map(previous).set(mission, { ...(previous.get(mission) ?? UNREAD), ...changed }),
        ),
      );
      running.set(owner, () => {
        stop();
        running.delete(owner);
        setKnown((previous) => {
          const left = new Map(previous);
          left.delete(mission);
          return left;
        });
      });
    }
  }, [record, wanted]);
  useEffect(() => {
    const running = followed.current;
    return () => {
      for (const stop of running.values()) stop();
    };
  }, []);
  return known;
}

/**
 * A record of the mission's Yamcs, kept up by the Yamcs feed. `record` must be a constant, such
 * as one defined at module level.
 */
export function useYamcsRecord<T>(record: YamcsRecord<T>): KnownRecord<T> {
  const { yamcsInstance, mission } = useMissionAddresses();
  const owners = useMemo(() => [{ yamcsInstance, mission }], [yamcsInstance, mission]);
  return useYamcsRecords(record, owners).get(mission) ?? UNREAD;
}
