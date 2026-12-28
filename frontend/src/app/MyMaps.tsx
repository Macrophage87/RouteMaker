/**
 * The rider's saved layers in Plan's Layers (lib/mapViews.ts; the owner, 2026-12-26: "with the options to set your own"):
 * Save layer settings, which keeps them as the ride type's default (2026-12-27: "allow the user to save those defaults for
 * the specific ride type") or under a name, Reset, and Edit saved layers' list with Rename and Delete, as own ride types
 * are saved and removed (SaveOwnRideType.tsx, RideTypePopup.tsx MyRides). Loaded on first use. Every action is a button
 * with an edge, none a link ("People think blue underlines are external links").
 */
import { useEffect, useId, useRef, useState, type RefObject } from "react";
import { Icon } from "../Icon.tsx";
import { t } from "../lib/i18n.ts";
import { MAPS_MAX, MAP_NAME_MAX, MINE, builtInLayers, maps, rideLayers, sameLayers, savedView, type Layers, type MyMap, type ViewId } from "../lib/mapViews.ts";
import { ownName } from "../lib/ownRideTypes.ts";
import { planScoped } from "../lib/planScope.ts";
import { presetLabel, presetSaid, type PresetId } from "../lib/presets.ts";
import { mapNamed, viewNameTaken, withMap, withRideLayers } from "../lib/savedLayers.ts";
import type { MapViews } from "./useMapViews.ts";
import "./myMaps.css";

/** "Use for Bikeshare + ...": words with the ride type's name in them, its emoji kept from a screen reader (lib/presetName.ts). */
const WithRide = planScoped(function WithRide({ preset, words }: { preset: PresetId; words: (name: string) => string }) {
  const [shown, said] = [words(presetLabel(preset)), words(presetSaid(preset))];
  if (shown === said) return shown;
  return (
    <>
      <span aria-hidden="true">{shown}</span>
      <span className="visually-hidden">{said}</span>
    </>
  );
});

/** One name box with its button and Cancel; `problem` says in a line why a name cannot be used. `focus`: it is what opened. */
const NameForm = planScoped(function NameForm({ label, start = "", focus = true, submit, problem, onName, onCancel }: { label?: string; start?: string; focus?: boolean; submit: (name: string) => string; problem: (name: string) => string | null; onName: (name: string) => void; onCancel: () => void }) {
  const [name, setName] = useState(start);
  const [said, setSaid] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  useEffect(() => {
    if (!focus) return;
    input.current?.focus();
    input.current?.select();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, as it opens
  }, []);
  return (
    <form
      className="map-name"
      onSubmit={(event) => {
        event.preventDefault();
        const kept = ownName(name);
        if (!kept) return;
        const why = problem(kept);
        if (why === null) return onName(kept);
        setSaid(why);
        input.current?.focus();
      }}
    >
      <label htmlFor={id}>{label ?? t("Name")}</label>
      <input
        id={id}
        ref={input}
        type="text"
        value={name}
        maxLength={MAP_NAME_MAX}
        autoComplete="off"
        aria-invalid={said !== ""}
        aria-describedby={`${id}-said`}
        onChange={(event) => {
          setName(event.target.value);
          setSaid("");
        }}
      />
      <p id={`${id}-said`} className="hint" role="status">
        {said}
      </p>
      <div className="closure-choices">
        <button type="submit" className={focus ? "primary" : "secondary"} disabled={!ownName(name)}>
          {submit(ownName(name))}
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          {t("Cancel")}
        </button>
      </div>
    </form>
  );
});

/** Save layer settings' name box: `onDone` gets the set saved, or null for Cancel. */
const SaveNamed = planScoped(function SaveNamed({ layers, onDone }: { layers: Layers; onDone: (map: MyMap | null) => void }) {
  const saved = maps.useNow();
  const taken = t("That name is taken.");
  const full = t("Save up to {max}. Delete one first.", { max: MAPS_MAX });
  return (
    <NameForm
      label={t("Or save under a name")}
      focus={false}
      submit={(name) => {
        const same = mapNamed(saved, name);
        return same ? t("Replace {name}", { name: same.name }) : t("Save");
      }}
      problem={(name) => (viewNameTaken(name) ? taken : saved.length >= MAPS_MAX && !mapNamed(saved, name) ? full : null)}
      onName={(name) => {
        const list = withMap(saved, name, layers);
        maps.set(list);
        onDone(mapNamed(list, name)!);
      }}
      onCancel={() => onDone(null)}
    />
  );
});

/** Edit saved layers: each with Rename and Delete, and Undo for the last deleted. `toGroup` focuses the views' buttons. */
const EditMaps = planScoped(function EditMaps({ chosen, choose, toGroup }: { chosen: ViewId; choose: (view: ViewId) => void; toGroup: () => void }) {
  const saved = maps.useNow();
  const [naming, setNaming] = useState<string | null>(null);
  const [deleted, setDeleted] = useState<{ map: MyMap; at: number; chosen: boolean } | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const taken = t("That name is taken.");
  const focusOn = (id: string, act: "rename" | "delete") => requestAnimationFrame(() => list.current?.querySelector<HTMLElement>(`[data-map="${id}"] [data-act="${act}"]`)?.focus());
  const remove = (map: MyMap, at: number) => {
    const left = saved.filter((one) => one !== map);
    setDeleted({ map, at, chosen: chosen === savedView(map.id) });
    maps.set(left);
    // The row goes: the focus to the next one's Delete, else the one before's, else the views.
    const next = left[Math.min(at, left.length - 1)];
    if (next) focusOn(next.id, "delete");
    else requestAnimationFrame(toGroup);
  };
  const undo = () => {
    if (!deleted) return;
    const { map, at } = deleted;
    setDeleted(null);
    if (saved.length < MAPS_MAX && !mapNamed(saved, map.name)) {
      maps.set([...saved.slice(0, at), map, ...saved.slice(at)]);
      if (deleted.chosen) choose(savedView(map.id));
    }
    focusOn(map.id, "delete");
  };
  return (
    <div className="map-edit">
      {/* Always in the page, so it is heard. */}
      <p className="hint" role="status">
        {deleted && (
          <>
            {t("Deleted {name}.", { name: deleted.map.name })}{" "}
            <button type="button" className="secondary" onClick={undo}>
              {t("Undo")}
            </button>
          </>
        )}
      </p>
      <ul ref={list}>
        {saved.map((map, at) => (
          <li key={map.id} data-map={map.id}>
            {naming === map.id ? (
              <NameForm
                start={map.name}
                submit={() => t("Save")}
                problem={(name) => (viewNameTaken(name) || (mapNamed(saved, name) ?? map) !== map ? taken : null)}
                onName={(name) => {
                  maps.set(saved.map((one) => (one === map ? { ...map, name } : one)));
                  setNaming(null);
                  focusOn(map.id, "rename");
                }}
                onCancel={() => {
                  setNaming(null);
                  focusOn(map.id, "rename");
                }}
              />
            ) : (
              <>
                <span>{map.name}</span>
                <button type="button" className="secondary" data-act="rename" aria-label={t("Rename {name}", { name: map.name })} onClick={() => setNaming(map.id)}>
                  {t("Rename")}
                </button>
                <button type="button" className="secondary" data-act="delete" aria-label={t("Delete {name}", { name: map.name })} onClick={() => remove(map, at)}>
                  {t("Delete")}
                </button>
              </>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
});

/**
 * Under the views in Plan: Save layer settings while the layers are not the ride type's default, Reset where that default
 * is the rider's own, Edit saved layers while there are any, and what each opens.
 */
export const PlanMaps = planScoped(function PlanMaps({ views, open, choose, group }: { views: MapViews; open: boolean; choose: (view: ViewId, quiet?: boolean) => void; group: RefObject<HTMLElement | null> }) {
  const { chosen, saved, rides, layers, preset, bikeshare } = views;
  const [form, setForm] = useState<"save" | "edit" | null>(null);
  const [said, setSaid] = useState<{ reset: boolean } | null>(null);
  const saveRef = useRef<HTMLButtonElement>(null);
  const firstRef = useRef<HTMLButtonElement>(null);
  const canSave = !sameLayers(layers, builtInLayers("standard", preset, rides), bikeshare);
  const saving = form === "save" && canSave;
  // The sheet closed, or nothing left to save: a form left open goes.
  useEffect(() => {
    if (!open || chosen !== "standard") setSaid(null);
    if (!open || !canSave) setForm((was) => (open && was === "edit" ? was : null));
  }, [open, canSave, chosen]);
  useEffect(() => setSaid(null), [preset]);
  useEffect(() => {
    if (saving) firstRef.current?.focus();
  }, [saving]);
  const editing = form === "edit";
  // The button pressed goes: the focus to the view now chosen.
  const toChosen = () => requestAnimationFrame(() => group.current?.querySelector<HTMLElement>('[aria-pressed="true"]')?.focus());
  /** These layers as the ride type's default, or null for ours. */
  const setDefault = (next: Layers | null) => {
    rideLayers.set(withRideLayers(rides, preset, next, bikeshare));
    setForm(null);
    choose("standard", true);
    setSaid({ reset: next === null });
    toChosen();
  };
  /** The name box goes: the focus to the saved set's button, or back to Save layer settings. */
  const done = (map: MyMap | null) => {
    setForm(null);
    if (!map) return void requestAnimationFrame(() => saveRef.current?.focus());
    choose(savedView(map.id));
    toChosen();
  };
  const reset = chosen === "standard" && rides[preset] !== undefined;
  return (
    <>
      {/* Always in the page, so it is heard. */}
      <p className="hint map-said" role="status">
        {said && <WithRide preset={preset} words={(name) => (said.reset ? t("{name} is reset.", { name }) : t("Saved for {name}.", { name }))} />}
      </p>
      {(canSave || reset || saved.length > 0 || editing) && (
        <div className="map-view-actions">
          {canSave && !saving && (
            <button type="button" ref={saveRef} className="secondary" onClick={() => setForm("save")}>
              <Icon name="save" size={20} />
              {t("Save layer settings")}
            </button>
          )}
          {reset && (
            <button type="button" className="secondary" onClick={() => setDefault(null)}>
              <WithRide preset={preset} words={(name) => t("Reset {name}", { name })} />
            </button>
          )}
          {(saved.length > 0 || editing) && (
            <button type="button" className="secondary" aria-expanded={editing} onClick={() => setForm(editing ? null : "edit")}>
              {t("Edit saved layers")}
            </button>
          )}
        </div>
      )}
      {saving && (
        <div className="map-save">
          <button type="button" ref={firstRef} className="primary" onClick={() => setDefault(layers)}>
            <WithRide preset={preset} words={(name) => t("Use for {name}", { name })} />
          </button>
          {chosen === MINE ? (
            <SaveNamed layers={layers} onDone={done} />
          ) : (
            <button type="button" className="secondary" onClick={() => done(null)}>
              {t("Cancel")}
            </button>
          )}
        </div>
      )}
      {editing && <EditMaps chosen={chosen} choose={choose} toGroup={() => group.current?.focus()} />}
    </>
  );
});
