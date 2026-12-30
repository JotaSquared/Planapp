import { Activities } from "./activities";
import React, { useState, useEffect } from "react";
import { Settings2, CloudOff, RefreshCw } from "lucide-react";
import { Book, Cell, compute, parse, stats, same } from "./domain";
import { trusted } from "./edge";
import { change, reloadConfiguration, run, send, snapshot, warn } from "./controller";

function reveal(input: HTMLInputElement) {
  const wrap = input.closest(".gridwrap")!;
  const tr = input.closest("tr")!;
  const rect = input.getBoundingClientRect();
  const bounds = wrap.getBoundingClientRect();
  const fixed = Array.from(tr.cells).filter(
    (td) => getComputedStyle(td).position === "sticky",
  );
  const left =
    fixed
      .filter((td) => td.cellIndex < 3)
      .at(-1)
      ?.getBoundingClientRect().right ?? bounds.left;
  const right =
    fixed.find((td) => td.classList.contains("final"))?.getBoundingClientRect()
      .left ?? bounds.right;
  const top = wrap.querySelector("thead th")!.getBoundingClientRect().bottom;
  wrap.scrollLeft +=
    Math.min(0, rect.left - left) + Math.max(0, rect.right - right);
  wrap.scrollTop +=
    Math.min(0, rect.top - top) + Math.max(0, rect.bottom - bounds.bottom);
}

function Input({
  b,
  cell,
  disabled,
  label,
}: {
  b: Book;
  cell: Cell;
  disabled: boolean;
  label: string;
}) {
  const value = cell.value == null ? "" : Number(cell.value).toFixed(2);
  const [draft, set] = useState<string>();
  const [editing, edit] = useState(false);
  const [error, report] = useState("");
  const revision = React.useRef(0);
  const dirty = React.useRef(false);
  const pending = React.useRef(0);
  const acknowledged = React.useRef<Cell | undefined>(undefined);
  const field = React.useRef<HTMLInputElement>(null);
  React.useLayoutEffect(() => {
    // Restaurar la selección tras formatear o cancelar, sin recuperar el foco.
    if (!editing && field.current === document.activeElement)
      field.current?.select();
  }, [editing, draft, value]);

  function update(text: string) {
    revision.current++;
    dirty.current = true;
    report("");
    edit(true);
    set(text);
  }
  function commit() {
    if (!dirty.current) return true;
    let next: string | null;
    try {
      next = draft?.trim() ? parse(draft, +b.minimum, +b.maximum) : null;
    } catch (e) {
      report((e as Error).message);
      warn((e as Error).message);
      return false;
    }
    // Consumir la edición antes de mover el foco. Blur puede llegar en el mismo evento.
    dirty.current = false;
    edit(false);
    const token = revision.current;
    const chained = pending.current > 0;
    pending.current++;
    run(async () => {
      try {
        const base = (chained && acknowledged.current) || cell;
        const old = base.value == null ? null : Number(base.value).toFixed(2);
        if (next !== old) await change(b, base, next);
        const state = snapshot().state;
        const book = state?.data.books.find((x) => x.id === b.id);
        acknowledged.current =
          state?.queue.find((x) => same(x, cell)) ??
          book?.scores.find((x) => same(x, cell));
        if (token === revision.current) set(undefined);
      } catch (e) {
        if (token === revision.current) {
          dirty.current = true;
          report((e as Error).message);
        }
        throw e;
      } finally {
        pending.current--;
      }
    });
    return true;
  }
  return (
    <input
      ref={field}
      aria-label={label}
      aria-invalid={!!error}
      title={error || label}
      className={"cell" + (editing ? " editing" : "")}
      disabled={disabled}
      inputMode="decimal"
      value={draft ?? value}
      onFocus={(e) => {
        e.currentTarget.select();
        reveal(e.currentTarget);
      }}
      onClick={(e) => {
        if (!editing) e.currentTarget.select();
      }}
      onChange={(e) => update(e.target.value)}
      onPaste={(e) => {
        e.preventDefault();
        try {
          update(
            parse(
              e.clipboardData.getData("text"),
              +b.minimum,
              +b.maximum,
              false,
            ),
          );
        } catch {
          warn("Pega una sola nota válida.");
        }
      }}
      onBlur={() => {
        edit(false);
        commit();
      }}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing || e.ctrlKey || e.altKey || e.metaKey)
          return;
        const input = e.currentTarget;
        if (e.key === "Escape") {
          e.preventDefault();
          revision.current++;
          dirty.current = false;
          set(undefined);
          report("");
          edit(false);
          warn("");
          input.select();
          return;
        }
        if (e.key === "F2") {
          e.preventDefault();
          edit(true);
          input.setSelectionRange(input.value.length, input.value.length);
          return;
        }
        const arrow = e.key.startsWith("Arrow");
        if (arrow && editing) return;
        if (!arrow && e.key !== "Tab" && e.key !== "Enter") return;
        if (!commit()) {
          if (e.key !== "Tab") e.preventDefault();
          return;
        }
        edit(false);
        const td = input.closest("td")!;
        const row = input.closest("tr")!;
        const vertical = ["ArrowUp", "ArrowDown", "Enter"].includes(e.key);
        const back = arrow
          ? ["ArrowUp", "ArrowLeft"].includes(e.key)
          : e.shiftKey;
        const step = back ? -1 : 1;
        let target: HTMLInputElement | null | undefined;
        if (e.key === "Tab") {
          const fields = Array.from(
            input
              .closest("tbody")!
              .querySelectorAll<HTMLInputElement>("input.cell:enabled"),
          );
          target = fields[fields.indexOf(input) + step];
          if (!target) return; // Salida nativa por ambos extremos.
        } else {
          const rows = input.closest("tbody")!.rows;
          for (
            let i = (vertical ? row.sectionRowIndex : td.cellIndex) + step;
            i >= 0 && i < (vertical ? rows.length : row.cells.length);
            i += step
          ) {
            const dest = vertical ? rows[i].cells[td.cellIndex] : row.cells[i];
            target =
              dest?.querySelector<HTMLInputElement>("input.cell:enabled");
            if (target) break;
          }
        }
        e.preventDefault();
        if (target) target.focus();
        else input.select();
      }}
    />
  );
}
export function Sheet({ b, teacher }: { b: Book; teacher: boolean }) {
  const [focusedRow, focusRow] = useState("");
  const [query, search] = useState(""),
    [manage, open] = useState(false),
    [only, filter] = useState(false);
  const { online, state: s } = snapshot();
  const n = s!.queue.filter((e) => e.book === b.id).length;
  const locked =
    !teacher ||
    !b.editable ||
    Date.parse(b.cutoff) <= Date.now() ||
    (!online && !trusted());
  const info = stats(b);
  const amount = (v: string) => v.replace(".", ",") + " %";
  const configuration = !b.activities.length ? "Sin configurar" :
    amount(info.weights.total.toString()) + " asignado" +
    (info.partial ? " · " + amount(info.weights.remaining.toString()) + " pendiente" : "");
  const help = "La definitiva estará disponible cuando las actividades sumen el 100 %.";
  useEffect(() => {
    if (teacher && trusted()) localStorage.lastBook = b.id;
    // Una vez por entrada. La copia local puede estar desactualizada.
    if (locked || !online || !navigator.onLine || n || b.activities.length) return;
    let active = true;
    run(async () => {
      if (!active) return;
      await reloadConfiguration();
      const current = snapshot().state?.data.books.find((book) => book.id === b.id);
      if (active && navigator.onLine && current?.editable &&
          Date.parse(current.cutoff) > Date.now() && !current.activities.length) open(true);
    });
    return () => { active = false; };
  }, [b.id]);
  return (
    <>
      <div className="row">
        <h1>
          {b.subject} · {b.label}
        </h1>
        <b>
          {b.year} · Periodo {b.number}
        </b>
      </div>
      {(!online || n > 0) && (
        <div className="notice">
          <CloudOff />
          {n
            ? "Guardado localmente · " +
              n +
              (n === 1
                ? " cambio pendiente de sincronización"
                : " cambios pendientes de sincronización")
            : "Sin conexión · Copia local disponible"}
        </div>
      )}
      <div className="card summary">
        {[
          b.students.length + " estudiantes",
          b.activities.length + " actividades",
          info.left + " pendientes",
          "Avance " +
            (info.pct == null ? "—" : info.pct.toLocaleString("es-CO") + " %"),
        ].map((t) => (
          <b key={t}>{t}</b>
        ))}
        {info.partial && <span className="pill amber">Configuración parcial</span>}
        {info.complete && <span className="pill green">✓ Completa</span>}
      </div>
      <div className="flex flex-wrap gap-3 tools">
        <input
          type="search"
          placeholder="Buscar estudiante"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
        <button
          className={only ? "selected" : ""}
          onClick={() => filter(!only)}
        >
          Solo pendientes
        </button>
        <div className="weight-progress">
          <span>{configuration}</span>
          <progress aria-label="Configuración de actividades" max={100}
            value={info.weights.total.toNumber()} />
        </div>
        {teacher && (
          <>
            <button
              disabled={locked || !online || !!n}
              onClick={() => open(true)}
            >
              <Settings2 />
              Gestionar actividades
            </button>
            <button disabled={!online} onClick={() => run(send)}>
              <RefreshCw />
              Sincronizar ahora
            </button>
          </>
        )}
      </div>
      {!teacher && <p>Consulta administrativa · Solo lectura</p>}
      {info.partial && <small id="final-help">{help}</small>}
      <div className="gridwrap">
        <table>
          <thead>
            <tr>
              <th>N.º</th>
              <th>Apellidos</th>
              <th>Nombres</th>
              {b.activities.map((a) => (
                <th key={a.id} title={a.goal}>
                  {a.name}
                  <small>{+a.weight} %</small>
                </th>
              ))}
              <th className="final" title={info.partial ? help : undefined}
                tabIndex={info.partial ? 0 : undefined}
                aria-describedby={info.partial ? "final-help" : undefined}>Definitiva</th>
              <th>Estado</th>
            </tr>
          </thead>
          <tbody>
            {b.students.map((st, i) => {
              const cells = b.scores.filter((c) => c.enrollment === st.id);
              const { value, status, n } = compute(
                b.activities,
                cells,
                +b.pass,
                !b.editable,
              );
              if (
                !(st.last_name + " " + st.first_name)
                  .toLowerCase()
                  .includes(query.toLowerCase()) ||
                (only && n === b.activities.length && focusedRow !== st.id)
              )
                return null;
              return (
                <tr
                  key={st.id}
                  onFocus={() => {
                    if (only) focusRow(st.id);
                  }}
                  onBlur={() => {
                    if (only) focusRow("");
                  }}
                >
                  <td>{i + 1}</td>
                  <td>{st.last_name}</td>
                  <td>{st.first_name}</td>
                  {b.activities.map((a) => {
                    const c = cells.find((x) => x.activity === a.id) ?? {
                      enrollment: st.id,
                      activity: a.id,
                      version: 0,
                      value: null,
                    };
                    return (
                      <td key={a.id} className="score">
                        <Input
                          b={b}
                          cell={c}
                          disabled={locked}
                          label={st.last_name + " " + a.name}
                        />
                      </td>
                    );
                  })}
                  <td className="final">{info.partial ? "—" : value}</td>
                  <td>
                    <span
                      className={
                        "pill " +
                        (status === "Aprobada"
                          ? "green"
                          : status === "Reprobada"
                            ? "red"
                            : "amber")
                      }
                    >
                      {status}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {manage && online && !locked && !n && (
        <Activities b={b} close={() => open(false)} />
      )}
    </>
  );
}
