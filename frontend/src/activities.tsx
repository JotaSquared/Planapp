import { useEffect, useState, useRef } from "react";
import { Calculator, Pencil, Trash2, X, Plus } from "lucide-react";
import { Activity, Book, weight, weightSummary, equalWeights } from "./domain";
import { api } from "./edge";
import { run, reloadConfiguration, snapshot } from "./controller";

type Item = Activity & { protected: boolean };
type Weights = Record<string, string>;
type Editor = {
  revision: number;
  activities: Item[];
  draft: null | { weights: Record<string, string | null>; remove: string[] };
};
type Review = {
  review: string;
  changed: number;
  up: number;
  down: number;
  students: {
    id: string;
    first_name: string;
    last_name: string;
    old: string | null;
    new: string | null;
    delta: string | null;
    before: string;
    after: string;
  }[];
};
const fmt = (n: string | null) =>
  n === null ? "No disponible" : Number(n).toFixed(2).replace(".", ",");

export function Activities({ b, close }: { b: Book; close: () => void }) {
  const path = "gradebooks/" + b.id + "/weights";
  const [editor, setEditor] = useState<Editor>();
  const [values, setValues] = useState<Weights>({});
  const [removed, remove] = useState<string[]>([]);
  const [review, show] = useState<Review>();
  const [editing, edit] = useState<Item | null>();
  const [goal, setGoal] = useState("");
  const [notice, tell] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const busy = snapshot().busy;
  const acts = editor?.activities ?? [];
  const included = acts.filter((a) => !removed.includes(a.id));
  const summary = weightSummary(included.map((a) => values[a.id]));
  const current = weightSummary(acts.filter((a) => !a.draft).map((a) => a.weight));
  const suspend = current.complete && !summary.complete;
  const asText = (v: string) => v.replace(".", ",");
  const proposed = Object.fromEntries(
    included.map((a) => [a.id, weight(values[a.id])?.toFixed(2) ?? null]),
  );
  const request = {
    revision: editor?.revision,
    weights: proposed,
    remove: removed,
  };
  async function publish(impact: Review) {
    if (removed.length && !confirm(
      "¿Eliminar estas actividades sin registros? " +
      acts.filter((a) => removed.includes(a.id)).map((a) => a.name).join(", "),
    )) return;
    try {
      await api(path + "/confirm", "POST", {
        ...request, review: impact.review, confirm_removal: removed.length > 0,
      });
    } catch (e) {
      show(undefined);
      throw e;
    }
    await reloadConfiguration();
    close();
  }
  function preview(save: boolean) {
    run(async () => {
      tell("");
      const impact = await api<Review>(path + "/preview", "POST", request);
      if (save && !suspend && !removed.length &&
          !impact.students.some((s) => s.old !== null && s.new !== null)) {
        await publish(impact);
        return;
      }
      show(impact);
      dialog.current?.scrollTo(0, 0);
    });
  }
  async function read(keep = false) {
    const next = await api<Editor>(path);
    if (keep && editor && next.revision !== editor.revision + 1)
      throw Error(
        "La configuración cambió en otro equipo. Vuelve a abrir el editor.",
      );
    setEditor(next);
    const saved = next.draft?.weights ?? {};
    setValues((old) =>
      Object.fromEntries(
        next.activities.map((a) => [
          a.id,
          keep && a.id in old
            ? old[a.id]
            : a.id in saved
              ? (saved[a.id] ?? "")
              : a.weight,
        ]),
      ),
    );
    remove((old) =>
      (keep ? old : (next.draft?.remove ?? [])).filter((id) =>
        next.activities.some((a) => a.id === id),
      ),
    );
  }
  useEffect(() => {
    dialog.current?.showModal();
    run(() => read());
  }, []);
  function prepare(a: Item | null) {
    tell("");
    edit(a);
    setGoal(a?.goal ?? "");
  }
  function update(next: Weights) {
    setValues(next);
    tell("");
  }
  function back() {
    if (review) show(undefined);
    else if (editing !== undefined) edit(undefined);
    else close();
  }
  function remainingFor(id: string) {
    const other = weightSummary(
      included.filter((a) => a.id !== id).map((a) => values[a.id]),
    );
    return other.valid ? other.remaining : null;
  }
  return (
    <dialog
      ref={dialog}
      className="activity-dialog"
      aria-label="Gestionar actividades"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) back();
      }}
    >
      <div className="stack">
        <div className="row">
          <div>
            <small>
              {b.subject} · {b.label} · Periodo {b.number}
            </small>
            <h2>
              {review
                ? "Impacto de la ponderación"
                : editing === undefined
                  ? "Gestionar actividades"
                  : editing
                    ? "Editar actividad"
                    : "Nueva actividad"}
            </h2>
          </div>
          <button aria-label="Cerrar" disabled={busy} onClick={back}>
            <X />
          </button>
        </div>
        {snapshot().error && <p className="notice">{snapshot().error}</p>}
        {notice && (
          <p role="status" className="notice">
            {notice}
          </p>
        )}
        {!editor ? (
          <p>Consultando configuración…</p>
        ) : review ? (
          <>
            {suspend && (
              <p role="alert" className="notice">
                Las actividades suman el {asText(summary.total.toString())} %. Las definitivas dejarán de
                estar disponibles hasta completar nuevamente el 100 %. Las calificaciones registradas se conservarán.
              </p>
            )}
            <Impact data={review} />
            <div className="filters justify-end">
              <button disabled={busy} onClick={back}>
                Cancelar
              </button>
              <button
                className="primary"
                disabled={busy}
                onClick={() => run(() => publish(review))}
              >
                {suspend || !summary.complete ? "Guardar cambios" : "Confirmar y recalcular"}
              </button>
            </div>
          </>
        ) : editing !== undefined ? (
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              const name = String(form.get("name")).trim();
              const amount = editing
                ? editing.weight
                : String(form.get("weight"));
              if (!weight(amount) || !name || !goal.trim()) {
                tell("Revisa el nombre, el porcentaje y el logro.");
                return;
              }
              if (
                acts.some(
                  (a) =>
                    a.id !== editing?.id &&
                    a.name.toLowerCase() === name.toLowerCase(),
                )
              ) {
                tell("Ese nombre ya existe en la planilla.");
                return;
              }
              run(async () => {
                await api(
                  editing ? "activities/" + editing.id : "activities",
                  editing ? "PATCH" : "POST",
                  {
                    book: b.id,
                    name,
                    weight: amount,
                    goal,
                    revision: editor.revision,
                  },
                );
                edit(undefined);
                await read(true);
                await reloadConfiguration();
                tell(
                  editing
                    ? "Texto actualizado."
                    : "Actividad añadida como borrador.",
                );
              });
            }}
          >
            <label>
              Nombre
              <input
                name="name"
                autoFocus
                required
                maxLength={100}
                defaultValue={editing?.name}
              />
            </label>
            {editing ? (
              <p>
                Porcentaje {editing.weight} % · Modifícalo en la distribución
                completa.
              </p>
            ) : (
              <label>
                Porcentaje
                <input
                  name="weight"
                  inputMode="decimal"
                  required
                  placeholder="Ej. 25,50"
                />
              </label>
            )}
            <label>
              Logro evaluado
              <textarea
                rows={6}
                required
                maxLength={1000}
                value={goal}
                onChange={(e) => setGoal(e.target.value)}
              />
              <small className="text-right">{goal.length} / 1000</small>
            </label>
            <div className="filters justify-end">
              <button type="button" onClick={back}>
                Cancelar
              </button>
              <button className="primary" disabled={busy}>
                {editing ? "Guardar cambios" : "Añadir borrador"}
              </button>
            </div>
          </form>
        ) : (
          <>
            <div className="filters">
              <button disabled={busy} onClick={() => prepare(null)}>
                <Plus />
                Nueva actividad
              </button>
              <button
                disabled={busy || !included.length || included.length > 10000}
                onClick={() => {
                  if (
                    included.some((a) => values[a.id]) &&
                    !confirm(
                      "¿Reemplazar los porcentajes propuestos por una distribución equitativa?",
                    )
                  )
                    return;
                  const amounts = equalWeights(included.length);
                  update({
                    ...values,
                    ...Object.fromEntries(
                      included.map((a, i) => [a.id, amounts[i]]),
                    ),
                  });
                }}
              >
                Distribuir equitativamente
              </button>
            </div>
            <small>
              {editor.draft ? "Hay una revisión guardada. " : ""}Los porcentajes
              propuestos solo se aplican al guardar actividades. Los cambios de
              texto se guardan por separado.
            </small>
            {!acts.length && (
              <p>Sin configurar. Añade actividades para comenzar.</p>
            )}
            <div>
              {acts.map((a) => {
                const pending = removed.includes(a.id),
                  rest = remainingFor(a.id);
                return (
                  <div className="weight-line" key={a.id}>
                    <div>
                      <strong>{a.name}</strong>
                      <small>
                        {a.draft
                          ? "Borrador"
                          : "Anterior · " + asText(a.weight) + " %"}
                      </small>
                      <details>
                        <summary>Logro evaluado</summary>
                        <p className="whitespace-pre-wrap">
                          {a.goal || "Sin descripción"}
                        </p>
                      </details>
                    </div>
                    {pending ? (
                      <button
                        onClick={() =>
                          remove(removed.filter((id) => id !== a.id))
                        }
                      >
                        Deshacer eliminación
                      </button>
                    ) : (
                      <>
                        <label>
                          Nuevo %
                          <input
                            inputMode="decimal"
                            aria-label={"Porcentaje " + a.name}
                            value={values[a.id]}
                            disabled={busy}
                            aria-invalid={!weight(values[a.id])}
                            onChange={(e) =>
                              update({ ...values, [a.id]: e.target.value })
                            }
                          />
                        </label>
                        <div className="filters">
                          <Recalculate
                            item={a}
                            insufficient={!!rest?.lte(0)}
                            disabled={
                              busy || summary.complete || !rest || rest.lte(0)
                            }
                            onClick={() => {
                              if (rest?.gt(0))
                                update({ ...values, [a.id]: rest.toFixed(2) });
                            }}
                          />
                          <button
                            disabled={busy}
                            aria-label={"Editar " + a.name}
                            onClick={() => prepare(a)}
                          >
                            <Pencil />
                          </button>
                          <button
                            disabled={busy || a.protected}
                            title={
                              a.protected
                                ? "Actividad protegida por registros existentes"
                                : "Eliminar"
                            }
                            aria-label={"Eliminar " + a.name}
                            onClick={() => {
                              if (!a.draft) {
                                remove([...removed, a.id]);
                                tell(
                                  "Eliminación provisional. Reajusta los porcentajes y confirma.",
                                );
                                return;
                              }
                              if (
                                confirm("¿Eliminar el borrador " + a.name + "?")
                              )
                                run(async () => {
                                  await api(
                                    "activities/" +
                                      a.id +
                                      "?revision=" +
                                      editor.revision,
                                    "DELETE",
                                  );
                                  await read(true);
                                  tell("Borrador eliminado.");
                                });
                            }}
                          >
                            <Trash2 />
                          </button>
                        </div>
                      </>
                    )}
                    {!pending && rest?.lte(0) && (
                      <p
                        className="notice weight-warning"
                        id={"warning-" + a.id}
                        role="status"
                      >
                        No es posible recalcular esta actividad porque su
                        porcentaje es insuficiente para compensar el exceso.
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
            <div
              className={
                "weight-total " + (summary.complete ? "green" : "amber")
              }
              aria-live="polite"
            >
              Asignado {asText(summary.total.toFixed(2))} % ·{" "}
              {!summary.valid
                ? "Usa porcentajes positivos de hasta 100 con máximo dos decimales."
                : summary.complete
                  ? "Ponderación completa"
                  : summary.remaining.isNegative()
                    ? "Excede el total en " +
                      asText(summary.remaining.abs().toFixed(2)) +
                      " %"
                    : summary.remaining.isZero()
                      ? "Faltan valores"
                      : "Falta asignar " +
                        asText(summary.remaining.toFixed(2)) +
                        " %"}
            </div>
            <div className="filters justify-end">
              <button disabled={busy} onClick={close}>
                Cancelar
              </button>
              <button
                disabled={busy || !summary.valid || !acts.length}
                onClick={() =>
                  run(async () => {
                    await api(path + "/draft", "PUT", request);
                    await read();
                    tell(
                      "Borrador guardado. La distribución vigente se conserva.",
                    );
                  })
                }
              >
                Guardar borrador
              </button>
              <button disabled={busy || !summary.applicable} onClick={() => preview(false)}>
                Previsualizar impacto
              </button>
              <button className="primary" disabled={busy || !summary.applicable}
                onClick={() => preview(true)}>
                Guardar actividades
              </button>
            </div>
          </>
        )}
      </div>
    </dialog>
  );
}

function Recalculate({
  item,
  disabled,
  insufficient,
  onClick,
}: {
  item: Item;
  disabled: boolean;
  insufficient: boolean;
  onClick: () => void;
}) {
  const [dismissed, dismiss] = useState(false);
  const label = "Recalcular " + item.name;
  const hint = "recalculate-" + item.id;
  const description = insufficient ? hint + " warning-" + item.id : hint;
  return (
    <span
      className="recalculate"
      tabIndex={disabled ? 0 : undefined}
      role={disabled ? "group" : undefined}
      aria-label={disabled ? label : undefined}
      aria-describedby={disabled ? description : undefined}
      onMouseEnter={() => dismiss(false)}
      onFocus={() => dismiss(false)}
      onKeyDown={(event) => {
        if (event.key === "Escape" && !dismissed) {
          event.preventDefault();
          dismiss(true);
        }
      }}
    >
      <button
        type="button"
        disabled={disabled}
        aria-label={label}
        aria-describedby={description}
        onClick={onClick}
      >
        <Calculator aria-hidden="true" /> Recalcular
      </button>
      <span id={hint} role="tooltip" hidden={dismissed}>
        Ajusta el porcentaje de esta actividad para que el total sea del 100 %,
        sin modificar las demás.
      </span>
    </span>
  );
}

function Impact({ data }: { data: Review }) {
  return (
    <>
      <div className="filters">
        <span className="pill">Afectados · {data.changed}</span>
        <span className="pill red">Aprobada → Reprobada · {data.down}</span>
        <span className="pill green">Reprobada → Aprobada · {data.up}</span>
      </div>
      <div className="impact">
        {data.students.map((s) => (
          <div key={s.id} className="impact-line">
            <strong>
              {s.last_name}, {s.first_name}
            </strong>
            <div>
              <small>Anterior</small>
              {fmt(s.old)} · {s.before}
            </div>
            <div
              className={
                s.before === "Aprobada" && s.after === "Reprobada"
                  ? "pill red"
                  : s.before === "Reprobada" && s.after === "Aprobada"
                    ? "pill green"
                    : ""
              }
            >
              <small>Propuesta</small>
              {fmt(s.new)} · {s.after}
            </div>
            <span
              className={
                "pill " +
                (Number(s.delta) > 0
                  ? "green"
                  : Number(s.delta) < 0
                    ? "red"
                    : "")
              }
            >
              {s.delta === null
                ? "Diferencia no disponible"
                : Number(s.delta) === 0
                  ? "Sin variación"
                  : (Number(s.delta) > 0 ? "+" : "") + fmt(s.delta)}
            </span>
          </div>
        ))}
      </div>
    </>
  );
}
