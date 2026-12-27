/**
 * Go's Bikeshare options, lettered as on the map (lib/bikeshareOptions.ts): each is the dock where the bike is taken
 * and the total, then a line for the walk and one for the ride. Where all that end at a dock return to one it is said once,
 * above them (the owner, 2026-12-24: less wordy, the riding time and distance, lines and not paragraphs).
 */
import { useId } from "react";
import type { BikeshareOption, BikesharePlan } from "./lib/api.ts";
import { Icon } from "./Icon.tsx";
import { bikeshareNotes, linkParts, liveMapOf } from "./lib/bikeshare.ts";
import { optionFacts, sharedEnd } from "./lib/bikeshareOptions.ts";
import { t } from "./lib/i18n.ts";
import { placeLetter } from "./lib/letteredPlaces.ts";
import { rideWord } from "./lib/transit.ts";

/** A sentence of the API's words, its e-bike page address as a real link. */
export function Words({ text }: { text: string }) {
  return (
    <>
      {linkParts(text).map((part, index) =>
        part.href ? (
          <a key={index} href={part.href} target="_blank" rel="noopener noreferrer">
            {part.text}
          </a>
        ) : (
          <span key={index}>{part.text}</span>
        ),
      )}
    </>
  );
}

/** What changes the choice, a line each: never behind a tap. */
export function BikeshareNotes({ plan }: { plan: BikesharePlan }) {
  const { shown } = bikeshareNotes(plan);
  const system = liveMapOf(plan);
  if (shown.length === 0) return null;
  return (
    <ul className="bikeshare-notes" role="list" aria-label={t("Notes on this plan")}>
      {shown.map((note) => (
        <li key={note}>
          <Words text={note} />
        </li>
      ))}
      {system?.live_map && (
        <li>
          <a href={system.live_map} target="_blank" rel="noopener noreferrer" aria-label={t("{service} Live map", { service: system.name })}>
            {t("Live map")}
          </a>
        </li>
      )}
    </ul>
  );
}

/** Said, not shown: the pause between two figures. */
const Pause = ({ mark = ", " }: { mark?: string }) => <span className="visually-hidden">{mark}</span>;

export function BikeshareOptions({ options, plan }: { options: { list: BikeshareOption[]; picked: number; onPick: (index: number) => void }; plan: BikesharePlan }) {
  const headingId = useId();
  const rows = options.list.map((option, index) => optionFacts(option, plan, index === options.picked));
  const shared: string[] | undefined = rows[sharedEnd(options.list, options.picked)]?.end;
  return (
    <div className="go-bike-options" role="group" aria-labelledby={headingId}>
      <h3 id={headingId} className="go-bike-options-title">
        <Icon name="bikeshare" size={18} />
        {t("Bikeshare options")}
      </h3>
      {shared?.map((line, i) => (i === 0 ? <p key={line}><strong>{line}</strong></p> : <p key={line}>{line}</p>))}
      <ul role="list" className="go-bike-option-list">
        {options.list.map((option, index) => {
          const row = rows[index];
          const picked = index === options.picked;
          return (
            <li key={`${option.pickup_station}>${option.dropoff_station}>${option.ending}`} className="lettered-row">
              <button type="button" className="go-bike-option" aria-pressed={picked} onClick={() => options.onPick(index)}>
                <span className="place-letter" aria-hidden="true">
                  <span>{placeLetter(index)}</span>
                </span>
                <span className="visually-hidden">{`${placeLetter(index)}: `}</span>
                <span className="bike-facts">
                  <strong className="bike-name">{row.name}</strong>
                  <Pause />
                  <span className="bike-total">
                    <strong>
                      <bdi>{row.total}</bdi>
                    </strong>
                    {/* The button is pressed: a screen reader has that already. */}
                    {picked && (
                      <span className="planned" aria-hidden="true">
                        {t("Planned")}
                      </span>
                    )}
                    {row.estimated && (
                      <>
                        <Pause />
                        <span className="hint">{t("estimate")}</span>
                      </>
                    )}
                  </span>
                  <Pause mark=". " />
                  {row.walk && (
                    <span className="bike-line">
                      <span>{t("Walk")}</span> <bdi>{row.walk}</bdi>
                      {row.bikes && (
                        <>
                          <Pause /> <bdi>{row.bikes}</bdi>
                        </>
                      )}
                    </span>
                  )}
                  {!row.walk && row.bikes && <span className="bike-line">{row.bikes}</span>}
                  <Pause mark=". " />
                  <span className="bike-line">
                    <span>{rideWord()}</span> <bdi>{row.ride}</bdi>
                    <Pause /> <bdi>{row.distance}</bdi>
                  </span>
                  {(!shared || option.ending !== "dock") &&
                    row.end.map((line) => (
                      <span key={line} className="bike-end">
                        <Pause mark=". " />
                        {line}
                      </span>
                    ))}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
