/**
 * Stop by stop on the ride screen (Stephen, 2026-11-02): the train or bus taken after the line, its way, the stop to get
 * off at and the stops left (lib/onBoard.ts), once on board (waiting, the line's end words say the boarding): the
 * stops still ahead, the next one marked, the last one "get off". Plain text that changes in place; the next stop
 * and the stop to get off are said through the ride's outputs, never by this card.
 */
import { Fragment, useEffect, useState } from "react";
import { boardingGroups, lineBadge, moreStopsText, onBoardCardRows, onBoardSecondsLeft, onBoardSecondsTo, stopsLeftText, type OnBoardLeg, type OnBoardState } from "./lib/onBoard.ts";
import { liveNextText, type LiveTrain } from "./lib/liveBoarding.ts";
import { arrivalClock } from "./lib/arrival.ts";
import { zoneAt, type Zone } from "./lib/zones.ts";
import { formatDuration } from "./lib/format.ts";
import { formatDurationSpoken } from "./lib/spokenFigures.ts";
import { t } from "./lib/i18n.ts";
import { ridesHidden } from "./lib/nativeShell.ts";
import { arrivalTrains, requestStationTimes, termsSaid, TIMES_TTL_MS } from "./lib/stationTimes.ts";
import { boardingNext, type BoardingNext } from "./lib/transitCard.ts";

export function OnBoardCard({
  leg,
  state,
  stop,
}: {
  leg: OnBoardLeg;
  state: OnBoardState;
  /** The trip ends at a stop, not at the destination: its name (null: none known), for what the time is to. */
  stop?: string | null;
}) {
  const off = leg.stops[leg.stops.length - 1].name;
  // The way, unless it is the stop to get off at ("toward Shady Grove" then "Get off at Shady Grove" says it twice).
  const way = leg.toward && leg.toward !== off ? t("{line} toward {place}", { line: leg.line, place: leg.toward }) : leg.line;
  // The next few stops and the stop to get off, each with its place in the leg, for its time (compact at 320 px).
  const { rows, hidden } = onBoardCardRows(leg, state);
  // The time left kept current between stops (the timetable's run, lib/onBoard.ts onBoardSecondsLeft).
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => window.clearInterval(timer);
  }, []);
  const left = onBoardSecondsLeft(leg, state, now);
  return (
    <div className="onboard">
      <p className="cue-then onboard-way">{way}</p>
      <p className="cue-text">{t("Get off at {name}", { name: off })}</p>
      {/* "3 stops left · 12 min" (Stephen, 2026-11-04: "When on transit, put the approximate time left to arrival"),
          heard as "3 stops left, about 12 minutes". The arrival clock is the stop to get off's row's, not repeated here
          unlabelled beside "Trip ends about" (the UI review, 2026-11-05). */}
      <p className="cue-then onboard-left">
        {stopsLeftText(leg, state)}
        {left !== null && (
          <>
            <span aria-hidden="true"> · {formatDuration(left)}</span>
            <span className="visually-hidden">, {t("about")} {formatDurationSpoken(left)}</span>
          </>
        )}
      </p>
      {/* The whole trip's end, from the plan's times after the stop (the walk, the ride after the train); on a trip with
          stops they go to the next of them, so it is named. */}
      {left !== null && leg.afterS != null && leg.afterS > 0 && stop !== null && (
        <p className="cue-then onboard-trip-end">
          {stop === undefined ? (
            t("Trip ends about {time}", { time: arrivalClock(now, left + leg.afterS) })
          ) : (
            <>
              {t("To {place}", { place: stop })} · <StopClock seconds={left + leg.afterS} nowMs={now} />
            </>
          )}
        </p>
      )}
      {/* With one stop left, the lines above have said it all. */}
      {rows.length > 1 && (
        <ol className="onboard-stops" aria-label={t("Stops ahead")}>
          {rows.map((row, i) => (
            <Fragment key={`${i}-${row.name}`}>
              {row.off && hidden > 0 && (
                <li className="onboard-more">
                  <span aria-hidden="true">…</span>
                  <span className="visually-hidden">{moreStopsText(hidden)}</span>
                </li>
              )}
              <li className={row.next ? "onboard-next" : row.off ? "onboard-off" : undefined}>
                <span className="onboard-name">
                  {row.name}
                  {row.next && !row.off && <span className="onboard-mark"> · {t("next")}</span>}
                  {row.off && <span className="onboard-mark"> · {t("get off")}</span>}
                </span>
                {/* Each stop ahead's clock time (Stephen, 2026-11-04: "the etas for each intermediate station"). */}
                {left !== null && row.index > state.at && <StopClock seconds={onBoardSecondsTo(leg, state, now, row.index) ?? 0} nowMs={now} zone={zoneAt(leg.stops[row.index].point)} />}
              </li>
            </Fragment>
          ))}
        </ol>
      )}
    </div>
  );
}

/** A stop's clock time at the row's end: "5:31 PM", heard as "arriving about 5:31 PM". */
function StopClock({ seconds, nowMs, zone }: { seconds: number; nowMs: number; zone?: Zone }) {
  return (
    <span className="onboard-eta">
      <span className="visually-hidden">{t(", arriving about")} </span>
      {arrivalClock(nowMs, seconds, undefined, zone)}
    </span>
  );
}

/**
 * Waiting to board (Stephen, 2026-11-03: "Make the screen less verbose for transit", "Line, final destination, actual
 * destination, next train", "make it more table or list than a wall of text", "Put the acceptable destination
 * options", "You can use colors to make it compact"): the trains that will do, each as its line's coloured badge and
 * where it is signed to; then the stop to get off, the next departure and the one after it, one row each.
 */
export function BoardingCard({
  leg,
  departure,
  note,
  into = null,
  onWay = false,
  onNext,
}: {
  leg: OnBoardLeg;
  departure: { departs: string; departs_at: string; next?: string | null; next_at?: string | null } | null;
  /** What comes first, short: "Dock at Union Station." */
  note?: string | null;
  /** How long the way in takes, while it lasts. */
  into?: string | null;
  /** Still walking there, the walk above: which train or bus and when, the rest of it once there. */
  onWay?: boolean;
  /** The "Next train" row as shown, for the lock screen's card and the corner window (lib/transitCard.ts). */
  onNext?: (next: BoardingNext | null) => void;
}) {
  const off = leg.stops[leg.stops.length - 1].name;
  // The minutes to a timed departure, kept current.
  const [, setTick] = useState(0);
  const now = Date.now();
  useEffect(() => {
    const timer = window.setInterval(() => setTick((n) => n + 1), 15_000);
    return () => window.clearInterval(timer);
  }, []);
  // The live next trains or buses at the boarding stop, read again every TIMES_TTL_MS while waiting (Stephen,
  // 2026-11-03: "Show the next train though"): WMATA's at a Metro station, else the agency's live arrivals where it
  // publishes them; the plan's times where there are none, and for a commuter train or a ferry.
  const [live, setLive] = useState<{ trains: readonly LiveTrain[]; asOf: string | null; terms?: string | null }>({ trains: [], asOf: null });
  const at = leg.stops[0]?.point;
  useEffect(() => {
    if (leg.commuter || leg.ferry || !at) return;
    const system = leg.system;
    let gone = false;
    // A failed read keeps the last good one, which counts down until it is too old (liveForBoarding).
    const read = () => {
      const asked = new Date().toISOString();
      void requestStationTimes(at, { bus: leg.bus }).then((times) => {
        if (gone || !times) return;
        if (system && system !== "Metro") {
          const trains = arrivalTrains(times, system, leg.bus);
          if (trains.length > 0) setLive({ trains, asOf: asked, terms: times.arrivals?.find((a) => a.system === system)?.rider_terms });
        } else if (!leg.bus && times.live) setLive({ trains: times.live.trains, asOf: times.live.as_of });
      });
    };
    // Hidden, only in the phone app, whose lock screen shows the answer ("Can the lock screen card also show time till
    // next train or bus", the owner, 2026-12-24); in a browser nothing shows it till the page does.
    const shown = () => document.visibilityState !== "hidden" || ridesHidden();
    const readShown = () => {
      if (shown()) read();
    };
    readShown();
    // Just past the cache's life, so each read is a new one.
    const timer = window.setInterval(readShown, TIMES_TTL_MS + 1_000);
    document.addEventListener("visibilitychange", readShown);
    return () => {
      gone = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", readShown);
    };
  }, [leg.bus, leg.commuter, leg.ferry, leg.system, at?.[0], at?.[1]]); // eslint-disable-line react-hooks/exhaustive-deps -- the station's place
  const groups = boardingGroups(leg.trains?.length ? leg.trains : [{ line: leg.line, toward: leg.toward }], off);
  // The next two trains that make the ride, each named by its line; else the plan's times.
  const shown = boardingNext(leg, departure, live, now);
  const [first, second] = shown.live;
  const { next, later, left } = shown;
  const nextKey = shown.first ? `${shown.first.line}|${shown.first.toward ?? ""}|${shown.first.text}` : "";
  useEffect(() => {
    onNext?.(shown.first);
  }, [nextKey]); // eslint-disable-line react-hooks/exhaustive-deps -- reported as it changes
  useEffect(() => () => onNext?.(null), []); // eslint-disable-line react-hooks/exhaustive-deps -- gone with the card
  return (
    <div className="boarding">
      {note && <p className="cue-then boarding-note">{note}</p>}
      {into && !onWay && <p className="cue-then boarding-note">{into}</p>}
      {/* One row per end station, its lines' badges first (Stephen, 2026-11-03: "Like orange/silver new Carrollton,
          blue/silver Downtown Largo"). */}
      <ul className="boarding-trains">
        {groups.map(({ lines, toward }) => (
          <li key={`${lines.join("|")}>${toward ?? ""}`}>
            <LineBadges lines={lines} />
            {toward && (
              <>
                <span className="visually-hidden"> {t("toward")} </span>
                <span className="boarding-toward">{toward}</span>
              </>
            )}
          </li>
        ))}
      </ul>
      <dl className="boarding-rows">
        {/* A bus's or ferry's stop, to check against its sign; gives way to the rack on a small phone's card. */}
        {!onWay && (leg.bus || leg.ferry) && !leg.rack && (
          <>
            <dt>{t("From")}</dt>
            <dd>{leg.stops[0].name}</dd>
          </>
        )}
        {!onWay && (
          <>
            <dt>{t("Get off")}</dt>
            <dd>{off}</dd>
          </>
        )}
        {left && (
          <>
            <dt>{t("May have left")}</dt>
            <dd>{left}</dd>
          </>
        )}
        {first ? (
          <>
            <dt>{leg.bus ? t("Next bus") : t("Next train")}</dt>
            <dd>
              <LiveTrainLine train={first} />
            </dd>
            {second && (
              <>
                <dt>{t("After that")}</dt>
                <dd>
                  <LiveTrainLine train={second} />
                </dd>
              </>
            )}
          </>
        ) : (
          <>
            {next && (
              <>
                <dt>{leg.bus ? t("Next bus") : leg.ferry ? t("Next ferry") : t("Next train")}</dt>
                <dd>{next}</dd>
              </>
            )}
            {later && (
              <>
                <dt>{t("After that")}</dt>
                <dd>{later}</dd>
              </>
            )}
          </>
        )}
        {leg.rack && !onWay && (
          <>
            <dt>{t("Bike")}</dt>
            <dd>{t("Front rack")}</dd>
          </>
        )}
      </dl>
      {/* No link: in the phone app a page of ours would replace the ride. */}
      {first && live.terms && <p className="boarding-terms">{termsSaid()}</p>}
    </div>
  );
}

/** Lines as coloured badges ("Orange"), each read whole by a screen reader ("Orange Line"). */
function LineBadges({ lines }: { lines: readonly string[] }) {
  return (
    <>
      {lines.map((line, i) => {
        const badge = lineBadge(line);
        const short = badge ? line.replace(/ Line$/, "") : line;
        return (
          <span key={line}>
            {/* Compact: a coloured badge says "Orange", its colour the rest; a screen reader hears the full name. */}
            <span className={badge ? "line-badge" : "line-badge line-badge-plain"} style={badge ?? undefined} aria-hidden="true">
              {short}
            </span>
            <span className="visually-hidden">
              {i > 0 ? ", " : ""}
              {line}
            </span>
          </span>
        );
      })}
    </>
  );
}

/**
 * One live train: its line's badge and when ("[Orange] 3 min"). Its end is left out (Stephen, 2026-11-03: "the
 * destinations twice is redundant"): the list above says where the trains go, and every train shown goes the
 * rider's way.
 */
function LiveTrainLine({ train }: { train: { line: string; minutes: number } }) {
  return (
    <span className="boarding-live">
      <LineBadges lines={[train.line]} /> {liveNextText(train.minutes)}
    </span>
  );
}
