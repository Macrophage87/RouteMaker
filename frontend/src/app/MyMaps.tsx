/**
 * The rider's saved maps in Plan's Layers (lib/mapViews.ts; the owner, 2026-12-26: "with the options to set your own"):
 * Save layer settings's name box, and Edit my maps' list with Rename and Delete, as own ride types are saved and removed
 * (SaveOwnRideType.tsx, RideTypePopup.tsx MyRides). Loaded on first use.
 */
import { useEffect, useId, useRef, useState, type RefObject } from "react";
import { Icon } from "../Icon.tsx";
import { t } from "../lib/i18n.ts";
import { MAPS_MAX, MAP_NAME_MAX, MINE, mapNamed, ownName, savedView, setMaps, useMaps, viewNameTaken, withMap, type Layers, type MyMap, type ViewId } from "../lib/mapViews.ts";
import { planScoped } from "../lib/planScope.ts";
import type { MapViews } from "./useMapViews.ts";
import "./myMaps.css";

/** One name box with its button and Cancel; `problem` says in a line why a name cannot be used. */
const NameForm = planScoped(function NameForm({ start = "", submit, problem, onName, onCancel }: { start?: string; submit: (name: string) => string; problem: (name: string) => string | null; onName: (name: string) => void; onCancel: () => void }) {
  const [name, setName] = useState(start);
  const [said, setSaid] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  useEffect(() => {
    input.current?.focus();
    input.current?.select();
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
      <label htmlFor={id}>{t("Name")}</label>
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
        <button type="submit" className="primary" disabled={!ownName(name)}>
          {submit(ownName(name))}
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          {t("Cancel")}
        </button>
      </div>
    </form>
  );
});

/** Save layer settings: `onDone` gets the map saved, or null for Cancel. */
const SaveMap = planScoped(function SaveMap({ layers, onDone }: { layers: Layers; onDone: (map: MyMap | null) => void }) {
  const saved = useMaps();
  const taken = t("That name is taken.");
  const full = t("{max} maps at most. Delete one first.", { max: MAPS_MAX });
  return (
    <NameForm
      submit={(name) => {
        const same = mapNamed(saved, name);
        return same ? t("Replace {name}", { name: same.name }) : t("Save");
      }}
      problem={(name) => (viewNameTaken(name) ? taken : saved.length >= MAPS_MAX && !mapNamed(saved, name) ? full : null)}
      onName={(name) => {
        const list = withMap(saved, name, layers);
        setMaps(list);
        onDone(mapNamed(list, name)!);
      }}
      onCancel={() => onDone(null)}
    />
  );
});

/** Edit my maps: each with Rename and Delete, and Undo for the last deleted. `toGroup` focuses the views' buttons. */
const EditMaps = planScoped(function EditMaps({ chosen, choose, toGroup }: { chosen: ViewId; choose: (view: ViewId) => void; toGroup: () => void }) {
  const saved = useMaps();
  const [naming, setNaming] = useState<string | null>(null);
  const [deleted, setDeleted] = useState<{ map: MyMap; at: number; chosen: boolean } | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const taken = t("That name is taken.");
  const focusOn = (id: string, act: "rename" | "delete") => requestAnimationFrame(() => list.current?.querySelector<HTMLElement>(`[data-map="${id}"] [data-act="${act}"]`)?.focus());
  const remove = (map: MyMap, at: number) => {
    const left = saved.filter((one) => one !== map);
    setDeleted({ map, at, chosen: chosen === savedView(map.id) });
    setMaps(left);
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
      setMaps([...saved.slice(0, at), map, ...saved.slice(at)]);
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
            <button type="button" className="link" onClick={undo}>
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
                  setMaps(saved.map((one) => (one === map ? { ...map, name } : one)));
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
                <button type="button" className="link" data-act="rename" aria-label={t("Rename {name}", { name: map.name })} onClick={() => setNaming(map.id)}>
                  {t("Rename")}
                </button>
                <button type="button" className="link" data-act="delete" aria-label={t("Delete {name}", { name: map.name })} onClick={() => remove(map, at)}>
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

/** Under the views in Plan: Save layer settings while My map is chosen, Edit my maps while there are any, and what each opens. */
export const PlanMaps = planScoped(function PlanMaps({ views, open, choose, group }: { views: MapViews; open: boolean; choose: (view: ViewId) => void; group: RefObject<HTMLElement | null> }) {
  const { chosen, saved, layers } = views;
  const [form, setForm] = useState<"save" | "edit" | null>(null);
  const saveRef = useRef<HTMLButtonElement>(null);
  // The sheet closed: a form left open goes.
  useEffect(() => {
    if (!open) setForm(null);
  }, [open]);
  const saving = chosen === MINE;
  const editing = form === "edit";
  if (!saving && saved.length === 0 && !editing) return null;
  return (
    <>
      <div className="map-view-links">
        {saving && form !== "save" && (
          <button type="button" ref={saveRef} className="secondary" onClick={() => setForm("save")}>
            <Icon name="save" size={20} />
            {t("Save layer settings")}
          </button>
        )}
        {(saved.length > 0 || editing) && (
          <button type="button" className="link" aria-expanded={editing} onClick={() => setForm(editing ? null : "edit")}>
            {t("Edit my maps")}
          </button>
        )}
      </div>
      {saving && form === "save" && (
        <SaveMap
          layers={layers}
          onDone={(map) => {
            setForm(null);
            if (map) choose(savedView(map.id));
            // The form goes: the focus to the saved map's button, or back to Save layer settings.
            requestAnimationFrame(() => (map ? group.current?.querySelector<HTMLElement>('[aria-pressed="true"]') : saveRef.current)?.focus());
          }}
        />
      )}
      {editing && <EditMaps chosen={chosen} choose={choose} toGroup={() => group.current?.focus()} />}
    </>
  );
});
