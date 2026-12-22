import { useSize } from "./useSize";

/** Tracks an element's width, for a drawing whose height is fixed. */
export function useWidth<T extends HTMLElement>() {
  const [ref, { width }] = useSize<T>();
  return [ref, width] as const;
}
