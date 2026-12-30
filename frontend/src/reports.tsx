import { useEffect, useRef, useState } from "react";
import {
  FileText,
  Download,
  Lock,
  FileArchive,
  Printer,
  RefreshCw,
} from "lucide-react";
import { api } from "./edge";
import { snapshot, run, send } from "./controller";

type Pending = {
  name: string;
  teacher: string;
  book: string | null;
  configured: boolean;
  done: number;
  activities: { name: string; value: string | null }[];
};
type Student = {
  academic_complete: boolean;
  pending: Pending[];
  document?: string;
  id: string;
  first: string;
  last: string;
  complete: number;
  warnings: string[];
  blocks: string[];
  status: string;
};
type Availability = {
  school: string;
  label: string;
  year: number;
  period: number;
  cutoff: string;
  phase: string;
  status: string;
  draft: boolean;
  notices: string[];
  blocks: string[];
  students: Student[];
  total: number;
  available: number;
  batch_allowed: boolean;
  pending_count: number;
  revision: string;
};
const nameOf = (s: Student) =>
  [s.last, s.first].join(" ").trim() || "Nombre no disponible";
const normalize = (s: string) =>
  s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");

function Details({ student: s, total }: { student: Student; total: number }) {
  return (
    <div className="report-details">
      <strong>{nameOf(s)}</strong>
      <span className={"pill " + (s.blocks.length ? "red" : "amber")}>
        {s.status}
      </span>
      <p>
        {s.complete} de {total} asignaturas completas · Convivencia pendiente
      </p>
      {s.warnings.map((w) => (
        <small key={w}>{w}</small>
      ))}
      {s.blocks.map((w) => (
        <p className="red pill" key={w}>
          {w}
        </p>
      ))}
    </div>
  );
}

export function Reports({
  room,
  year,
  period,
  open,
  children,
}: {
  room: string;
  year: number;
  period: number;
  open: (id: string) => void;
  children: React.ReactNode;
}) {
  const path = "reports/" + room + "/" + year + "/" + period;
  const [data, setData] = useState<Availability>();
  const [subjects, setSubjects] = useState(false);
  const [detail, inspect] = useState<{ student: Student; subject: Pending }>();
  const panel = useRef<HTMLDivElement>(null);
  const [batch, setBatch] = useState(false);
  const [query, search] = useState("");
  const [filter, setFilter] = useState("");
  const [id, select] = useState("");
  const [busy, working] = useState("");
  const [error, fail] = useState("");
  const [preview, show] = useState("");
  useEffect(() => {
    if (detail || batch) panel.current?.focus();
  }, [detail, batch]);
  function close() {
    show("");
    select("");
    setBatch(false);
    inspect(undefined);
  }
  const viewer = useRef<HTMLIFrameElement>(null);
  const active = useRef<AbortController | null>(null);
  const { online, state } = snapshot();
  const allowed = online && state?.data.user.role === "admin";
  useEffect(() => {
    if (preview) viewer.current?.scrollIntoView({ block: "center" });
  }, [preview]);
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );
  useEffect(() => {
    if (allowed) void refresh("", false);
    return () => {
      active.current?.abort();
      active.current = null;
    };
  }, [path, allowed]);

  async function refresh(message = "", update = true) {
    if (active.current || !allowed) return;
    const task = (active.current = new AbortController());
    close();
    fail("");
    working("Cargando información…");
    try {
      if (update) await run(send);
      if (task.signal.aborted) return;
      const next = await api<Availability>(path);
      if (task.signal.aborted) return;
      setData(next);
      fail(message);
    } catch {
      if (!task.signal.aborted) {
        setData(undefined);
        fail(
          "No se pudo consultar el salón. Comprueba la conexión y la sesión.",
        );
      }
    } finally {
      if (!task.signal.aborted) {
        working("");
        active.current = null;
      }
    }
  }
  const students = data?.students ?? [];
  const blocked = students.filter((s) => s.blocks.length);
  const visible = students.filter((s) => {
    const text = normalize(query.trim());
    return (
      (normalize(nameOf(s)).includes(text) ||
        normalize(s.first + " " + s.last).includes(text) ||
        normalize(s.document ?? "").includes(text) ||
        s.id === text) &&
      (!filter || (filter === "complete") === s.academic_complete)
    );
  });
  const student = students.find((s) => s.id === id);
  async function generate(
    mode: "preview" | "print" | "individual" | "pdf" | "zip",
    target = student,
  ) {
    if (!allowed || !navigator.onLine || !data || active.current) return;
    const single = mode !== "pdf" && mode !== "zip";
    if (single ? !target || target.blocks.length : !data.batch_allowed) return;
    const partial = !single && blocked.length > 0;
    if (
      partial &&
      !confirm(
        "Se incluirán " +
          data.available +
          " y se excluirán " +
          blocked.length +
          " estudiantes.\n" +
          blocked
            .map((s) => nameOf(s) + " · " + s.blocks.join(" "))
            .join("\n") +
          "\n¿Confirmas la descarga parcial?",
      )
    )
      return;
    const task = (active.current = new AbortController());
    fail("");
    working("Generando archivo…");
    if (mode === "preview") {
      close();
      select(target!.id);
    }
    try {
      const url = single
        ? "/students/" +
          target!.id +
          "/pdf?preview=" +
          (mode !== "individual") +
          "&revision=" +
          data.revision
        : "/batch/" + mode;
      const response = await fetch("/api/v1/" + path + url, {
        method: "POST",
        cache: "no-store",
        headers: { "X-Planapp": "1", "Content-Type": "application/json" },
        body: single
          ? undefined
          : JSON.stringify({
              revision: data.revision,
              confirm_partial: partial,
            }),
        signal: AbortSignal.any([task.signal, AbortSignal.timeout(90000)]),
      });
      if (!response.ok) {
        const reason = (await response.json()).detail;
        if ([404, 409].includes(response.status) && !task.signal.aborted) {
          active.current = null;
          await refresh(reason);
          return;
        }
        throw Error(
          typeof reason === "string" ? reason : "Revisa el salón y la sesión.",
        );
      }
      const blob = await response.blob();
      if (task.signal.aborted || !navigator.onLine) return;
      if (mode === "print") {
        // Solo imprimir la vista si el servidor acaba de confirmar la misma revisión.
        try {
          viewer.current?.contentWindow?.print();
        } catch {
          fail("Descarga el PDF para imprimirlo desde tu equipo.");
        }
        return;
      }
      const href = URL.createObjectURL(blob);
      if (mode === "preview") {
        show(href);
        return;
      }
      working("Preparando descarga…");
      const link = document.createElement("a");
      link.href = href;
      link.download =
        response.headers
          .get("Content-Disposition")
          ?.match(/filename="([^"]+)"/)?.[1] ?? "Boletin.pdf";
      link.click();
      setTimeout(() => URL.revokeObjectURL(href), 1000);
    } catch (e) {
      if (!task.signal.aborted) show("");
      if (!task.signal.aborted)
        fail(
          "Error de generación. " +
            (e instanceof TypeError
              ? "Verifica la conexión."
              : (e as Error).message),
        );
    } finally {
      if (active.current === task) {
        working("");
        active.current = null;
      }
    }
  }
  return (
    <section className="stack reports">
      {busy && <p role="status">{busy}</p>}
      {error && (
        <div role="alert" className="notice">
          {error}
          <button disabled={!!busy} onClick={() => refresh()}>
            Reintentar
          </button>
        </div>
      )}
      {!allowed && (
        <p className="notice">Necesitas conexión y acceso administrativo.</p>
      )}
      {data && allowed && (
        <>
          <div className="card stack report-head">
            <div className="row">
              <div>
                <h2>
                  Salón {data.label} · {year} · Periodo {period}
                </h2>
                <small>
                  Jornada de la mañana · {data.phase} · Corte{" "}
                  {new Date(data.cutoff).toLocaleString("es-CO", {
                    timeZone: "America/Bogota",
                    day: "2-digit",
                    month: "2-digit",
                    year: "numeric",
                    hour: "2-digit",
                    minute: "2-digit",
                  })}{" "}
                  (Colombia)
                </small>
              </div>
              <button
                className="primary"
                disabled={!!busy || !data.batch_allowed}
                onClick={() => {
                  close();
                  setBatch(true);
                }}
              >
                {data.batch_allowed ? <FileArchive /> : <Lock />}Generar
                boletines del salón
              </button>
            </div>
            <div className="row">
              <div className="filters items-center">
                <strong>
                  {students.length}{" "}
                  {students.length === 1 ? "estudiante" : "estudiantes"}
                </strong>
                <span className="pill green">
                  {students.length - data.pending_count}{" "}
                  {students.length - data.pending_count === 1
                    ? "completo"
                    : "completos"}
                </span>
                <span className="pill amber">
                  {data.pending_count}{" "}
                  {data.pending_count === 1 ? "pendiente" : "pendientes"}
                </span>
              </div>
              <button disabled={!!busy} onClick={() => refresh()}>
                <RefreshCw />
                Actualizar datos
              </button>
            </div>
            {data.pending_count > 0 && !data.blocks.length && (
              <p className="notice">
                No es posible generar los boletines del salón. Hay{" "}
                {data.pending_count}{" "}
                {data.pending_count === 1 ? "estudiante" : "estudiantes"} con
                calificaciones pendientes.
              </p>
            )}
            {data.blocks.map((msg) => (
              <p className="notice" key={msg}>
                {msg}
              </p>
            ))}
            {data.phase !== "Abierto" && (
              <small>
                Se muestran las matrículas activas como referencia. No se puede
                confirmar el listado histórico o futuro.
              </small>
            )}
            <small>
              Solo se incluyen datos recibidos por el servidor. Puede haber
              cambios pendientes en equipos desconectados.
            </small>
          </div>
          <div className="filters" role="group" aria-label="Detalle del salón">
            {["Estudiantes", "Asignaturas"].map((label, i) => (
              <button
                key={label}
                aria-pressed={subjects === !!i}
                className={subjects === !!i ? "selected" : ""}
                disabled={!!busy}
                onClick={() => {
                  close();
                  setSubjects(!!i);
                }}
              >
                {label}
              </button>
            ))}
          </div>
          {(batch || preview || detail) && (
            <div ref={panel} tabIndex={-1} className="card stack report-panel">
              <div className="row">
                <h2>
                  {detail
                    ? "Calificaciones pendientes"
                    : batch
                      ? "Boletines del salón"
                      : "Vista previa"}{" "}
                  · {data.label} · {year} · Periodo {period}
                </h2>
                <button disabled={!!busy} onClick={close}>
                  {preview ? "Cerrar vista previa" : "Cerrar"}
                </button>
              </div>
              {detail ? (
                <PendingDetails {...detail} open={open} />
              ) : (
                <>
                  <strong>
                    {data.draft ? "Borrador" : "Definitivo"} · {data.school}
                  </strong>
                  <small>{data.notices.join(" ")}</small>
                  {batch ? (
                    <>
                      <p>
                        {data.available} de {students.length} disponibles ·{" "}
                        {data.status} · {blocked.length} bloqueados
                      </p>
                      {blocked.map((s) => (
                        <Details key={s.id} student={s} total={data.total} />
                      ))}
                      <div className="filters">
                        <button
                          className="primary"
                          disabled={!!busy || !data.batch_allowed}
                          onClick={() => generate("pdf")}
                        >
                          <Download />
                          Descargar PDF conjunto
                        </button>
                        <button
                          disabled={!!busy || !data.batch_allowed}
                          onClick={() => generate("zip")}
                        >
                          <FileArchive />
                          Descargar ZIP
                        </button>
                      </div>
                    </>
                  ) : (
                    student && (
                      <>
                        <strong>{nameOf(student)}</strong>
                        <div className="filters">
                          <button
                            className="primary"
                            disabled={!!busy || !!student.blocks.length}
                            onClick={() => generate("individual")}
                          >
                            <Download />
                            Descargar PDF
                          </button>
                          <button
                            disabled={!!busy}
                            onClick={() => generate("print")}
                          >
                            <Printer />
                            Imprimir
                          </button>
                        </div>
                        <iframe
                          ref={viewer}
                          title="Vista previa del boletín"
                          src={preview + "#toolbar=0"}
                        />
                      </>
                    )
                  )}
                  <small>
                    Información confidencial. Planapp no conserva los archivos
                    generados. La institución debe guardar su copia.
                  </small>
                </>
              )}
            </div>
          )}
          {subjects ? (
            children
          ) : (
            <>
              <div className="filters">
                <input
                  type="search"
                  placeholder="Buscar por nombre, apellido o matrícula"
                  aria-label="Buscar estudiante"
                  disabled={!!busy}
                  value={query}
                  onChange={(e) => {
                    close();
                    search(e.target.value);
                  }}
                />
                <select
                  aria-label="Filtrar estudiantes"
                  disabled={!!busy}
                  value={filter}
                  onChange={(e) => {
                    close();
                    setFilter(e.target.value);
                  }}
                >
                  <option value="">Todos los estudiantes</option>
                  <option value="complete">Completos</option>
                  <option value="pending">Pendientes</option>
                </select>
              </div>
              <div
                className="card roster"
                role="table"
                aria-label="Estudiantes del salón"
              >
                <div role="row" className="roster-header">
                  {[
                    "N.º",
                    "Estudiante",
                    "Materias completas",
                    "Materias pendientes",
                    "Estado",
                    "Boletín",
                  ].map((h) => (
                    <span role="columnheader" key={h}>
                      {h}
                    </span>
                  ))}
                </div>
                {visible.map((s, i) => (
                  <div key={s.id} role="row">
                    <span role="cell">{i + 1}</span>
                    <strong role="cell">{nameOf(s)}</strong>
                    <span role="cell">
                      <span className="mobile-label">
                        Materias completas ·{" "}
                      </span>
                      {s.complete}/{data.total}
                    </span>
                    <div role="cell" className="filters">
                      {s.pending.length
                        ? s.pending.map((p) => (
                            <button
                              className="pill amber"
                              key={p.name}
                              disabled={!!busy}
                              onClick={() => {
                                close();
                                inspect({ student: s, subject: p });
                              }}
                            >
                              {p.name}
                              {!p.configured ? (p.activities.length ? " · Configuración parcial" : " · Sin configurar") : ""}
                            </button>
                          ))
                        : "—"}
                    </div>
                    <span
                      role="cell"
                      className={
                        "pill " + (s.academic_complete ? "green" : "amber")
                      }
                    >
                      {s.academic_complete ? "Completo" : "Pendiente"}
                    </span>
                    <div role="cell" title={s.blocks.join(" ")}>
                      <button
                        disabled={!!busy || !!s.blocks.length}
                        className="primary"
                        aria-describedby={s.blocks.length ? s.id : undefined}
                        onClick={() => generate("preview", s)}
                      >
                        {s.blocks.length ? (
                          <>
                            <Lock />
                            Bloqueado
                          </>
                        ) : (
                          <>
                            <FileText />
                            Generar
                          </>
                        )}
                      </button>
                      {s.blocks.length > 0 && (
                        <small className="sr-only" id={s.id}>
                          {s.blocks.join(" ")}
                        </small>
                      )}
                    </div>
                  </div>
                ))}
              </div>
              {!visible.length && <p>Sin estudiantes para esta selección.</p>}
            </>
          )}
        </>
      )}
    </section>
  );
}

function PendingDetails({
  student,
  subject,
  open,
}: {
  student: Student;
  subject: Pending;
  open: (id: string) => void;
}) {
  return (
    <>
      <div>
        <strong>
          {nameOf(student)} · {subject.name}
        </strong>
        <small>Docente · {subject.teacher}</small>
      </div>
      {!subject.configured && subject.activities.length > 0 && (
        <p className="notice">{subject.name} tiene porcentajes pendientes de configurar.</p>
      )}
      {!subject.activities.length ? (
        <p className="notice">
          Sin configurar. Se requiere una planilla con actividades confirmadas
          al 100 %.
        </p>
      ) : (
        <div>
          {subject.activities.map((a, i) => (
            <div className="row line" key={i}>
              <span>{a.name}</span>
              {a.value == null ? (
                <span className="pill amber">Pendiente</span>
              ) : (
                <strong>{Number(a.value).toFixed(2).replace(".", ",")}</strong>
              )}
            </div>
          ))}
          <p>
            {subject.done} de {subject.activities.length} actividades
            calificadas
          </p>
        </div>
      )}
      {subject.book && (
        <div>
          <button className="primary" onClick={() => open(subject.book!)}>
            Ver planilla
          </button>
        </div>
      )}
    </>
  );
}
