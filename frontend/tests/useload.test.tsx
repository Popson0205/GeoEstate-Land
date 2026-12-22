import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useLoad } from "../src/lib/useLoad";

describe("useLoad with a refresh interval", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("picks up new data on its own, without a reload", async () => {
    let n = 1;
    const { result } = renderHook(() => useLoad(async () => ({ n }), [], 5000));
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
    expect(result.current.data).toEqual({ n: 1 });
    n = 2;
    await act(async () => { await vi.advanceTimersByTimeAsync(5100); });
    expect(result.current.data).toEqual({ n: 2 });
  });

  it("keeps what is shown when a refresh fails, and does not poll without an interval", async () => {
    let fail = false, calls = 0;
    const { result, unmount } = renderHook(() => useLoad(async () => { calls++; if (fail) throw new Error("offline"); return "ok"; }, [], 5000));
    await act(async () => { await vi.advanceTimersByTimeAsync(10); });
    fail = true;
    await act(async () => { await vi.advanceTimersByTimeAsync(5100); });
    expect(result.current.data).toBe("ok");
    expect(result.current.error).toBeNull();

    unmount();
    calls = 0;
    renderHook(() => useLoad(async () => { calls++; return 1; }));
    await act(async () => { await vi.advanceTimersByTimeAsync(20000); });
    expect(calls).toBe(1);
  });
});
