/**
 * A pmtiles file read by byte range, each range under its own address (`?bytes=`, which the server ignores). Chromium
 * keeps one cache entry per address and lets one request at a time use it, the rest waiting up to 20 s: under the
 * file's one address the base map's tiles came one after another, and one request that never answered left the whole
 * map blank behind it (the owner, 2027-01-02: "Tile drawing is very slow now"). The browser still keeps each range
 * and asks whether it changed.
 */
import { EtagMismatch, FetchSource, type RangeResponse } from "pmtiles";

/**
 * With nothing received for this long a request is cut, and fails, so that the map asks again (lib/baseMapRetry.ts).
 * A slow one that still receives is left alone. As long as a stress tile's (stressProtocol.ts, REQUEST_TIMEOUT_MS):
 * at 10 s a weak signal's requests, sharing it with the app's other downloads, were cut and sent again (measured
 * 2027-01-02, 12 and 25 KB/s). Our default.
 */
export const SILENCE_MS = 20_000;

export class RangeSource extends FetchSource {
  override async getBytes(offset: number, length: number, signal?: AbortSignal, etag?: string): Promise<RangeResponse> {
    const range = `${offset}-${offset + length - 1}`;
    const request = new AbortController();
    const cancel = () => request.abort(signal?.reason);
    let timer: ReturnType<typeof setTimeout> | undefined;
    const heard = () => {
      clearTimeout(timer);
      // Not an AbortError, which MapLibre takes for its own cancel and never asks again.
      timer = setTimeout(() => request.abort(new DOMException("timed out", "TimeoutError")), SILENCE_MS);
    };
    if (signal?.aborted) cancel();
    else signal?.addEventListener("abort", cancel, { once: true });
    heard();
    try {
      const answer = await fetch(`${this.url}?bytes=${range}`, {
        signal: request.signal,
        headers: { range: `bytes=${range}` },
        cache: this.chromeWindowsNoCache ? "no-store" : undefined,
      });
      const tag = answer.headers.get("ETag");
      const strong = tag && !tag.startsWith("W/") ? tag : undefined;
      // The file was replaced: pmtiles reads its header again, then the tile.
      if (answer.status === 416 || (etag && strong && strong !== etag)) throw new EtagMismatch(`the file changed from ${etag}`);
      // A 200 is the whole file.
      if (answer.status !== 206 || !answer.body) throw new Error(`Bad response code: ${answer.status}`);
      const data = new Uint8Array(length);
      let got = 0;
      for (const reader = answer.body.getReader(); ; ) {
        const { done, value } = await reader.read();
        if (done) break;
        heard();
        data.set(value, got);
        got += value.length;
      }
      return {
        data: got === length ? data.buffer : data.buffer.slice(0, got),
        etag: strong,
        cacheControl: answer.headers.get("Cache-Control") ?? undefined,
        expires: answer.headers.get("Expires") ?? undefined,
      };
    } catch (error) {
      // What is left of an answer not read is not downloaded.
      request.abort();
      throw error;
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", cancel);
    }
  }
}
