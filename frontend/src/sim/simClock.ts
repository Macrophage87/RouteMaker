/**
 * The simulated ride's own clock: the page's Date goes on from where it is set, jumps on by the time a skip leaves out,
 * and stands still while the ride is paused, so timetables, countdowns and the age of a fix all agree. The page's own is
 * put back at the end. Animation (performance.now) is left alone.
 */
const PageDate = Date;

/** Within this of the real time, what the server says of now still fits (our default, unmeasured). */
const FITS_MS = 30_000;
/** Timers this often or oftener only redraw a time: run once after a skip, as they would have. None of them asks the server. */
const REDRAWS_MS = 15_000;

type Every = typeof setInterval;

export class SimClock {
  private offsetMs = 0;
  private stoppedAt: number | null = null;
  private readonly timers = new Map<unknown, { run: () => void; ms: number }>();

  now(): number {
    return this.stoppedAt ?? PageDate.now() + this.offsetMs;
  }

  /** Moved on (or back). */
  shift(ms: number): void {
    if (this.stoppedAt !== null) this.stoppedAt += ms;
    else this.offsetMs += ms;
  }

  set(at: number): void {
    this.shift(at - this.now());
  }

  stop(): void {
    this.stoppedAt ??= this.now();
  }

  go(): void {
    if (this.stoppedAt === null) return;
    this.offsetMs = this.stoppedAt - PageDate.now();
    this.stoppedAt = null;
  }

  /** Whether it is no longer the real time, so what is live now is not live here. */
  get moved(): boolean {
    return Math.abs(this.now() - PageDate.now()) > FITS_MS;
  }

  /** Date as this clock has it: every other use of it as ever. */
  readonly Date: DateConstructor = new Proxy(PageDate, {
    construct: (target, args, as): Date => Reflect.construct(target, args.length ? args : [this.now()], as === this.Date ? target : as),
    apply: () => new PageDate(this.now()).toString(),
    get: (target, name) => (name === "now" ? () => this.now() : Reflect.get(target, name)),
  });

  /** setInterval and clearInterval in the page's place, their timers kept for `catchUp`. */
  intervals(every: Every, clear: typeof clearInterval): { every: Every; clear: typeof clearInterval } {
    return {
      every: ((run: (...args: unknown[]) => void, ms?: number, ...args: unknown[]) => {
        const id = every(run, ms, ...args);
        this.timers.set(id, { run: () => run(...args), ms: ms ?? 0 });
        return id;
      }) as unknown as Every,
      clear: ((id: Parameters<typeof clearInterval>[0]) => {
        this.timers.delete(id);
        clear(id);
      }) as typeof clearInterval,
    };
  }

  /** After a skip of `ms`: what redraws a time by its own timer does so now, not up to 15 s later. */
  catchUp(ms: number): void {
    for (const [id, timer] of [...this.timers]) {
      if (timer.ms <= Math.min(ms, REDRAWS_MS)) setTimeout(() => this.timers.has(id) && timer.run(), 0);
    }
  }
}
