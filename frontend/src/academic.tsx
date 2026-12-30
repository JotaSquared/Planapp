import { useState, useEffect, useRef, FormEvent } from "react";
import {
  Plus,
  ArrowLeft,
  Copy,
  Users,
  School,
  ChevronRight,
} from "lucide-react";
import { api, Failure } from "./edge";
import { run, reloadConfiguration, snapshot, warn } from "./controller";
import { Directory } from "./directory";

type Named = { id: string; name: string };
type Teacher = Named & {
  assigned: boolean;
  active: boolean;
  login: string;
  given_names?: string;
  surnames?: string;
  kind?: string;
  document?: string;
};
type Subject = Named & {
  active: boolean;
  abbreviation?: string;
  description?: string;
  grades: string[];
};
type Room = {
  id: string;
  grade?: string;
  label: string;
  capacity?: number;
  students: number;
};
type Course = { room: string; teacher: string | null; subject: string };
type Catalog = {
  available: boolean;
  year: number;
  levels: string[];
  grades: (Named & { level?: number })[];
  teachers: Teacher[];
  subjects: Subject[];
  rooms: Room[];
  courses: Course[];
};
type Task = {
  path: string;
  title: string;
  teacher?: Teacher;
  room?: Room;
  subject?: Subject;
  student?: string;
};
type Result = {
  id: string;
  name: string;
  code: string;
  teacher_name: string;
  login: string;
  temporary?: string;
};
const clean = (s: string) =>
  s
    .trim()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
const dateCO = () =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Bogota" }).format(
    new Date(),
  );
const distinct = (a: string[]) => new Set(a).size;
function letterAt(n: number): string {
  return (n > 26 ? letterAt(Math.floor((n - 1) / 26)) : "") +
    String.fromCharCode(65 + ((n - 1) % 26));
}

function Editor({
  data: d,
  task: t,
  save,
  cancel,
}: {
  data: Catalog;
  task: Task;
  save: (body: object, next: string) => void;
  cancel: () => void;
}) {
  const teacher = t.path === "teachers",
    student = t.path === "students",
    subject = t.path === "subjects",
    room = t.path === "rooms",
    assign = t.path === "assignments";
  const [names, setNames] = useState(t.teacher?.given_names || "");
  const [last, setLast] = useState(t.teacher?.surnames || "");
  const [custom, login] = useState<string>();
  const eligible = d.rooms.filter((r) =>
    r.grade && (!r.capacity || r.students < r.capacity) && d.available);
  const destinations = d.grades.filter((g) => eligible.some((r) => r.grade === g.id));
  const origin = eligible.find((r) => r.id === t.room?.id);
  const [grade, choose] = useState(t.room ? origin?.grade || "" :
    (destinations.length === 1 ? destinations[0].id : ""));
  const [level, setLevel] = useState("");
  const [chosen, setLetter] = useState("");
  const matching = d.grades.filter((g) => g.level === Number(level));
  const taken = new Set(d.rooms.map((r) => r.label.trim().toUpperCase()));
  const letters = level && room && !t.room
    ? Array.from({length: taken.size + 52}, (_, i) => letterAt(i + 1))
        .filter((l) => !taken.has(level + l))
    : [];
  const letter = chosen || letters[0] || "";
  const options = eligible.filter((r) => r.grade === grade);
  const initial = options.find((r) => r.id === t.room?.id) ??
    (options.length === 1 ? options[0] : undefined);
  const blocked = snapshot().busy || ((student || !!t.student) && !options.length) ||
    (room && (!level || matching.length > 1));
  const [grades, select] = useState<string[]>([]);
  const [person, who] = useState(t.teacher?.id || "");
  const [item, what] = useState(t.subject?.id || "");
  const stem = clean(
    (names.trim()[0] || "") + (last.trim().split(/\s+/)[0] || ""),
  )
    .replace(/[^a-z0-9]/g, "")
    .slice(0, 55);
  let suggestion = stem,
    i = 2;
  while (d.teachers.some((x) => x.login === suggestion))
    suggestion = stem + i++;
  const affected = d.rooms.filter((r) => r.grade && grades.includes(r.grade));
  const choices = assign ? d.rooms.filter((r) =>
    d.courses.some((c) => c.room === r.id && c.subject === item && !c.teacher),
  ) : [];
  const peers = d.rooms.filter((r) => matching.length === 1 && r.grade === matching[0].id);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const next =
      (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") || "";
    const obj = Object.fromEntries(f);
    const rooms = f.getAll("rooms");
    let body: object = {};
    if (teacher || student) {
      body = {
        given_names: names,
        surnames: last,
        kind: obj.kind,
        document: obj.document,
      };
      if (teacher)
        body = {
          ...body,
          login: t.teacher?.login ?? custom ?? "",
          teacher: t.teacher?.id,
        };
      else body = { ...body, room: obj.room };
    } else if (t.student) body = { room: obj.room, student: t.student };
    else if (room)
      body = {
        room: t.room?.id,
        level: Number(level),
        letter: t.room ? undefined : letter,
        capacity: obj.capacity ? Number(obj.capacity) : null,
      };
    else if (assign) {
      body = {
        teacher: person || null,
        rooms: person ? rooms : [],
        subject: item || null,
      };
    } else if (subject) {
      body = {
        subject: t.subject?.id,
        grades,
        name: obj.name || "",
        description: obj.description || "",
        abbreviation: obj.abbreviation || "",
      };
    }
    if (
      (assign || subject || t.room || obj.room || t.teacher) &&
      !confirm(
        "¿Confirmas la operación «" + t.title + "» con los datos indicados?",
      )
    )
      return;
    save(body, next);
  }
  return (
    <form className="card stack" onSubmit={submit}>
      <div className="row">
        <h2>{t.title}</h2>
        {!subject && <button type="button" onClick={cancel}>
          <ArrowLeft />
          Volver
        </button>}
      </div>
      {(student || teacher) && (
        <>
          <div className="grid md:grid-cols-2 gap-4">
            <label>
              Nombres
              <input
                required
                maxLength={100}
                value={names}
                name="given_names"
                onChange={(e) => setNames(e.target.value)}
              />
            </label>
            <label>
              Apellidos
              <input
                required
                maxLength={100}
                value={last}
                name="surnames"
                onChange={(e) => setLast(e.target.value)}
              />
            </label>
            <label>
              Tipo de documento
              <select name="kind" defaultValue={t.teacher?.kind || undefined}>
                {(student
                  ? ["TI", "RC", "CC", "CE", "PA", "PPT", "OT"]
                  : ["CC", "CE", "PA", "PPT", "OT"]
                ).map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
            <label>
              Número de documento
              <input
                name="document"
                required
                maxLength={64}
                pattern="[A-Za-z0-9]+"
                defaultValue={t.teacher?.document || ""}
              />
            </label>
          </div>
          {teacher ? (
            <>
              <label>
                Usuario
                <input
                  name="login"
                  readOnly={!!t.teacher}
                  value={t.teacher?.login ?? custom ?? suggestion}
                  maxLength={64}
                  onChange={(e) => login(e.target.value)}
                />
              </label>
              {!t.teacher && (
                <small>
                  Personaliza el usuario o deja la sugerencia. El sistema
                  resolverá coincidencias al guardar.
                </small>
              )}
            </>
          ) : null}
        </>
      )}
      {room && (
        <>
          <label>
            Grado
            <select required name="level" value={level} onChange={(e) => {
              setLevel(e.target.value);
              setLetter("");
            }}>
              <option value="">Selecciona el grado</option>
              {d.levels.map((name, i) => (
                <option key={name} value={i + 1}>{name}</option>
              ))}
            </select>
          </label>
          {matching.length > 1 && <p role="alert">Hay varios grados equivalentes. Revisa los grados existentes.</p>}
          {!t.room && (
            <>
              <label>
                Letra
                <select required name="letter" disabled={!level} value={letter}
                  onChange={(e) => setLetter(e.target.value)}>
                  {letters.map((l) => <option key={l}>{l}</option>)}
                </select>
              </label>
              <label>
                Código del salón
                <input readOnly value={level + letter} />
              </label>
            </>
          )}
          <label>
            Capacidad máxima (opcional)
            <input type="number" step={1} min={1} name="capacity" />
          </label>
          {t.room && (
            <p>
              Conservarás los registros actuales. Las materias del salón y del
              grado se compartirán desde el periodo abierto. Salones afectados ·{" "}
              {[t.room, ...peers].map((x) => x.label).join(", ")}
            </p>
          )}
          {matching.length === 1 && (
            <p>
              Materias del grado ·{" "}
              {d.subjects
                .filter((s) => s.grades.includes(matching[0].id))
                .map((s) => s.name)
                .join(", ") || "Sin materias"}
            </p>
          )}
        </>
      )}
      {(t.student || student) && (
        <>
          <label>
            Grado
            <select required name="grade" value={grade} onChange={(e) => choose(e.target.value)}>
              <option value="">Selecciona el grado</option>
              {destinations.map((g) => (
                <option key={g.id} value={g.id}>{g.name}</option>
              ))}
            </select>
          </label>
          <label>
            Salón
            <select key={grade} name="room" required disabled={!options.length}
              defaultValue={initial?.id || ""}>
              <option value="">Selecciona el salón</option>
              {options.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.label}{r.capacity ? " · Cupos " + (r.capacity - r.students) : ""}
                </option>
              ))}
            </select>
          </label>
          {student && t.room && !origin && (
            <p role="alert">El salón {t.room.label} requiere un grado confirmado y cupos disponibles.</p>
          )}
          {!eligible.length && <p role="alert">No hay salones disponibles. Crea un salón o confirma su grado en Salones y verifica los cupos.</p>}
          {eligible.length > 0 && grade && !options.length && <p role="alert">Sin cupos en este grado. Elige otro grado.</p>}
          <p>
            Matrícula · {d.year} · {dateCO().split("-").reverse().join("/")}
          </p>
        </>
      )}
      {subject && (
        <>
          {!t.subject && (
            <>
              <div className="grid md:grid-cols-2 gap-4">
                <label>
                  Nombre de la asignatura
                  <input name="name" required maxLength={100} />
                </label>
                <label>
                  Abreviatura
                  <input
                    name="abbreviation"
                    required
                    pattern="[A-Za-z0-9]{2,10}"
                    maxLength={10}
                  />
                </label>
              </div>
              <label>
                Descripción (opcional)
                <input name="description" maxLength={1000} />
              </label>
            </>
          )}
          <fieldset>
            <legend>¿En qué grados se enseña esta asignatura?</legend>
            <div className="filters">
              {d.grades
                .filter((g) => !t.subject?.grades.includes(g.id))
                .map((g) => (
                  <label key={g.id}>
                    <input
                      type="checkbox"
                      checked={grades.includes(g.id)}
                      onChange={(e) =>
                        select(
                          e.target.checked
                            ? [...grades, g.id]
                            : grades.filter((i) => i !== g.id),
                        )
                      }
                    />{" "}
                    {g.name}
                  </label>
                ))}
            </div>
            <p className="grade-help">La asignatura se incluirá en todos los salones de los grados seleccionados.</p>
          </fieldset>
          <div aria-live="polite" className="included">
            <strong>Salones incluidos</strong>
            <p>{affected.map((r) => r.label).join(", ") ||
              "Ninguno. La asignatura quedará en el catálogo sin salones."}</p>
          </div>
          {d.rooms.some((r) => !r.grade) && (
            <p>
              Vincula los salones sin grado desde Salones antes de incluirlos en
              el plan.
            </p>
          )}
        </>
      )}
      {assign && (
        <label>
          Asignatura
          <select
            required
            value={item}
            onChange={(e) => what(e.target.value)}
          >
            {!item && <option value="">Selecciona una asignatura</option>}
            {d.subjects
              .filter((s) => s.active)
              .map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
          </select>
        </label>
      )}
      {assign && (
        <>
          <label>
            Profesor responsable
            <select
              required
              value={person}
              onChange={(e) => who(e.target.value)}
            >
              <option value="">
                Selecciona un docente
              </option>
              {d.teachers
                .filter((x) => x.active)
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name} · {x.login}
                  </option>
                ))}
            </select>
          </label>
          {person && (
            <fieldset key={item}>
              <legend>Salones del profesor</legend>
              <div className="filters">
                {choices.map((r) => (
                  <label key={r.id}>
                    <input
                      type="checkbox"
                      name="rooms"
                      value={r.id}
                    />{" "}
                    {r.label}
                  </label>
                ))}
                {!choices.length && (
                  <p>Sin vacantes para esta asignatura.</p>
                )}
              </div>
            </fieldset>
          )}
        </>
      )}
      <div className="filters">
        <button type="button" onClick={cancel}>
          Cancelar
        </button>
        <button className="primary" disabled={blocked}>
          {student || t.student ? "Matricular" : subject && !t.subject ? "Crear asignatura" : "Guardar"}
        </button>
        {teacher && !t.teacher && (
          <button value="assign" disabled={snapshot().busy}>
            Guardar y asignar materias
          </button>
        )}
        {student && (
          <button value="again" disabled={blocked}>
            Guardar y crear otro
          </button>
        )}
      </div>
    </form>
  );
}

type Selection = { room: string; teacher: string };

function offerings(data: Catalog, subject: Subject) {
  const courses = new Map(data.courses.filter((c) => c.subject === subject.id)
    .map((c) => [c.room, c]));
  return data.rooms.flatMap((room) => {
    const course = courses.get(room.id);
    const inPlan = room.grade && subject.grades.includes(room.grade);
    if (!course && !inPlan) return [];
    const teacher = data.teachers.find((t) => t.id === course?.teacher);
    const issue = !course ? "Sin asignación registrada" :
      room.grade && !inPlan ? "Fuera del plan" :
      course.teacher && !teacher?.active ? "Titular no disponible" : "";
    return [{ room, teacher, issue,
      grade: data.grades.find((g) => g.id === room.grade)?.name || "Grado por confirmar" }];
  }).sort((a, b) => a.room.label.localeCompare(b.room.label, "es", { numeric: true }));
}

function Coverage({ rows }: { rows: ReturnType<typeof offerings> }) {
  const n = rows.filter((r) => r.teacher?.active).length;
  if (!rows.length) return <span className="pill amber">Sin configurar</span>;
  const complete = n === rows.length;
  return <span className={"pill " + (complete ? "green" : n ? "partial" : "amber")}>
    {n} de {rows.length} · {complete ? "Completa" : n ? "Parcial" : "Pendiente"}
  </span>;
}

function SubjectList({ data, visible, open }: {
  data: Catalog; visible: string[]; open: (id: string) => void;
}) {
  if (!visible.length) return null;
  return (
    <table className="subjects" aria-label="Asignaturas del año">
      <thead><tr>
        <th>Asignatura</th><th>Grados</th><th>Salones</th>
        <th>Docentes asignados</th><th>Acciones</th>
      </tr></thead>
      <tbody>{data.subjects.filter((s) => visible.includes(s.id)).map((s) => {
        const rows = offerings(data, s);
        const grades = data.grades.filter((g) => s.grades.includes(g.id)).map((g) => g.name);
        if (rows.some((r) => !r.room.grade)) grades.push("Por confirmar");
        return <tr key={s.id}>
          <td data-label="Asignatura"><strong>{s.name}</strong>
            <small>{s.abbreviation}{!s.active && " · Inactiva"}</small></td>
          <td data-label="Grados">{grades.join(", ") || "Sin grados"}</td>
          <td data-label="Salones">{rows.length}</td>
          <td data-label="Docentes asignados"><Coverage rows={rows} /></td>
          <td data-label="Acciones">
            <button aria-label={"Gestionar " + s.name} onClick={() => open(s.id)}>Gestionar<ChevronRight /></button>
          </td>
        </tr>;
      })}</tbody>
    </table>
  );
}

function Manage({ data, subject, cancel, link, save, setDirty }: {
  setDirty: (value: boolean) => void;
  data: Catalog; subject: Subject; cancel: () => void; link: () => void;
  save: (assignments: Selection[]) => void;
}) {
  const [selected, setSelected] = useState<Record<string, string>>({});
  const rows = offerings(data, subject);
  const teachers = data.teachers.filter((t) => t.active);
  const editable = subject.active && data.available;
  const changes = rows.filter(({ room, teacher, issue }) =>
    !teacher && !issue && selected[room.id]);
  useEffect(() => {
    setDirty(changes.length > 0);
    return () => setDirty(false);
  }, [changes.length, setDirty]);
  function submit(e: FormEvent) {
    e.preventDefault();
    const review = changes.map(({ room }) => {
      const t = teachers.find((t) => t.id === selected[room.id])!;
      return room.label + " · " + room.students + " estudiantes · " + t.name + " (" + t.login + ")";
    });
    if (changes.length && confirm([
      subject.name + " · " + data.year,
      "Asignaciones nuevas: " + changes.length, ...review,
      "¿Confirmas estas asignaciones? No podrás sustituir al titular.",
    ].join("\n"))) {
      save(changes.map(({ room }) => ({ room: room.id, teacher: selected[room.id] })));
    }
  }
  return (
    <form className="card stack" onSubmit={submit}>
      <div className="row">
        <h2>Gestionar · {subject.name}</h2>
        <Coverage rows={rows} />
      </div>
      {subject.description && <p>{subject.description}</p>}
      <div className="row">
        <strong>Asignaciones · {data.year}</strong>
        {editable && data.grades.some((g) => !subject.grades.includes(g.id)) &&
          <button type="button" onClick={link} disabled={!!changes.length}>Vincular a otro grado</button>}
      </div>
      {!rows.length ? <p>Sin salones. Vincula un grado con salones para asignar docentes.</p> :
        <table className="subjects" aria-label="Docentes por salón">
          <thead><tr>
            <th>Grado</th><th>Salón</th><th>Profesor responsable</th><th>Estado</th>
          </tr></thead>
          <tbody>{rows.map(({ room, grade, teacher, issue }) => (
            <tr key={room.id}>
              <td data-label="Grado">{grade}</td>
              <td data-label="Salón"><strong>{room.label}</strong>
                <small>{room.students} estudiantes</small></td>
              <td className="responsible" data-label="Profesor responsable">
                {teacher ? teacher.name : issue || !editable ? "Sin docente" :
                  <select aria-label={"Profesor responsable de " + room.label}
                    value={selected[room.id] || ""} disabled={!teachers.length}
                    onChange={(e) => setSelected({ ...selected, [room.id]: e.target.value })}>
                    <option value="">{teachers.length ? "Seleccionar docente" : "Sin docentes activos"}</option>
                    {teachers.map((t) => <option key={t.id} value={t.id}>{t.name} · {t.login}</option>)}
                  </select>}
              </td>
              <td data-label="Estado">
                <span className={"pill " + (issue ? "red" : teacher ? "green" : "amber")}>
                  {issue || (teacher ? "Asignado" : "Pendiente")}
                </span>
              </td>
            </tr>
          ))}</tbody>
        </table>}
      {rows.some((r) => r.issue) &&
        <p role="alert">Revisa las filas señaladas. Se conserva la información anterior sin cambios.</p>}
      <div className="filters">
        <button type="button" onClick={cancel}>Cancelar</button>
        <button className="primary" disabled={!changes.length || snapshot().busy}>
          Guardar asignaciones
        </button>
      </div>
    </form>
  );
}

export function Academic({ page, setDirty }: { page: string; setDirty: (value: boolean) => void }) {
  const [success, notify] = useState(false);
  useEffect(() => {
    if (!success) return;
    const timer = setTimeout(() => notify(false), 4000);
    return () => clearTimeout(timer);
  }, [success]);
  function listAssignments() {
    setDirty(false);
    select("");
    search("");
    limit("");
    notify(true);
  }
  const [d, update] = useState<Catalog>();
  const [task, edit] = useState<Task>();
  const [detail, select] = useState("");
  const [filter, search] = useState("");
  const [state, limit] = useState("");
  const [result, show] = useState<Result>();
  const [after, next] = useState("");
  const [revision, refresh] = useState(0);
  const sending = useRef(false);
  const pending = "academic." + snapshot().state!.data.user.id;
  const pendingAssignments = pending + ".assignments";
  async function reconcile() {
    const op = sessionStorage.getItem(pending);
    if (!op) return false;
    const { confirmed } = await api("academic/operations/" + op);
    if (!confirmed) return false;
    if (page === "Asignaturas" && sessionStorage.getItem(pendingAssignments) === op) {
      await load();
      listAssignments();
      sessionStorage.removeItem(pendingAssignments);
      sessionStorage.removeItem(pending);
      return true;
    }
    sessionStorage.removeItem(pending);
    edit(undefined);
    setDirty(false);
    if (page === "Asignaturas") select(confirmed);
    warn(
      "Operación confirmada. Si faltó la entrega de credenciales, restablece la contraseña desde Docentes.",
    );
    return true;
  }
  async function load() {
    const catalog = await api<Catalog>("academic");
    update(catalog);
    if (page === "Asignaturas") {
      select((id) => catalog.subjects.some((s) => s.id === id) ? id : "");
    }
    refresh((i) => i + 1);
  }
  useEffect(() => {
    run(async () => {
      if (await reconcile()) await reloadConfiguration();
      await load();
    });
  }, []);
  if (!d) return <p>Consultando información…</p>;
  const teachers = page === "Docentes",
    rooms = page === "Salones";
  const path = teachers ? "teachers" : rooms ? "rooms" : "subjects";
  const title = teachers
    ? "Crear docente"
    : rooms
      ? "Crear salón"
      : "Crear asignatura";
  const links = d.courses.filter(
    (c) => (teachers ? c.teacher : rooms ? c.room : c.subject) === detail,
  );
  const staff = d.teachers.find((x) => x.id === detail);
  const course = d.subjects.find((x) => x.id === detail);
  const group = d.rooms.find((x) => x.id === detail);
  const roomName = (id: string) => d.rooms.find((x) => x.id === id)?.label;
  const gradeName = (id?: string) =>
    d.grades.find((x) => x.id === id)?.name || "Grado por confirmar";
  const name = (c: Course) => d.subjects.find((s) => s.id === c.subject)?.name;
  const responsible = (c: Course) =>
    d.teachers.find((x) => x.id === c.teacher)?.name || "Sin docente";
  function save(body: object, follow: string, route = task!.path) {
    if (sending.current) return;
    sending.current = true;
    run(async () => {
      if (await reconcile()) {
        await load();
        await reloadConfiguration();
        return;
      }
      const operation = sessionStorage.getItem(pending) || crypto.randomUUID();
      sessionStorage.setItem(pending, operation);
      if (route === "assignments" && page === "Asignaturas")
        sessionStorage.setItem(pendingAssignments, operation);
      else sessionStorage.removeItem(pendingAssignments);
      let r: Result;
      try {
        const post = (identity_checked?: boolean) =>
          api<Result>("academic/" + route, "POST", { ...body, operation, identity_checked });
        try {
          r = await post();
        } catch (error) {
          if (!(error instanceof Failure && error.status === 409 &&
              error.message.startsWith("El número figura con otro tipo") &&
              confirm(error.message + " ¿Verificaste que son personas distintas?"))) throw error;
          r = await post(true);
        }
      } catch (e) {
        if (e instanceof Failure && e.status < 500) {
          sessionStorage.removeItem(pending);
          sessionStorage.removeItem(pendingAssignments);
        }
        else if (navigator.onLine && (await reconcile())) {
          await load();
          await reloadConfiguration();
          return;
        }
        throw e;
      }
      if (route === "assignments" && page === "Asignaturas") {
        await load();
        sessionStorage.removeItem(pending);
        sessionStorage.removeItem(pendingAssignments);
        listAssignments();
        await reloadConfiguration();
        return;
      }
      sessionStorage.removeItem(pending);
      if (r.temporary) {
        show(r);
        next(follow);
      }
      await load();
      if (route === "subjects") { setDirty(false); select(r.id); }
      if (follow !== "again") edit(undefined);
      else warn("Estudiante guardado. Puedes registrar otro.");
      await reloadConfiguration();
    }).finally(() => (sending.current = false));
  }
  const assign = (teacher?: Teacher) =>
    edit({ path: "assignments", title: "Asignar profesor", teacher });
  const match = (s: string) => clean(s).includes(clean(filter));
  const cards = teachers
    ? d.teachers.map((t) => {
        const assignments = d.courses.filter((c) => c.teacher === t.id);
        return {
          id: t.id,
          label: t.name,
          info: t.login + " · " + (t.active ? "Activo" : "Inactivo"),
          extra:
            distinct(assignments.map((a) => a.subject)) +
            " materias · " +
            distinct(assignments.map((a) => a.room)) +
            " salones",
          active: t.active,
          empty: !assignments.length,
          keywords: t.document || "",
        };
      })
    : rooms
      ? d.rooms.map((r) => ({
          id: r.id,
          label: "Salón " + r.label,
          info: gradeName(r.grade),
          extra:
            r.students +
            " estudiantes" +
            (r.capacity
              ? " · " +
                (r.capacity - r.students) +
                " de " +
                r.capacity +
                " cupos libres"
              : ""),
          active: true,
          empty: false,
          keywords: "",
        }))
      : d.subjects.map((s) => {
          const offerings = d.courses.filter((c) => c.subject === s.id);
          return {
            id: s.id,
            label: s.name,
            info:
              (s.abbreviation || "Sin abreviatura") +
              " · " +
              (s.active ? "Activa" : "Inactiva"),
            extra:
              [
                s.grades.map(gradeName).join(", "),
                offerings
                  .map((c) => roomName(c.room))
                  .sort()
                  .join(", "),
                [...new Set(offerings.map(responsible))].join(", "),
              ]
                .filter(Boolean)
                .join(" · ") || "Solo catálogo",
            active: s.active,
            empty: !offerings.some((c) => c.teacher),
            keywords: "",
          };
        });
  const visible = cards.filter(
    (x) =>
      match([x.label, x.info, x.extra, x.keywords].join(" ")) &&
      (!state ||
        (state === "empty" ? x.empty : x.active === (state === "active"))),
  );
  const Icon = teachers ? Users : School;
  const home = !task && !result;
  return (
    <div className="academic stack" onChangeCapture={() => {
      if (task?.path === "subjects") setDirty(true);
    }}>
      {success && <div role="status" className="pill green self-start">Asignaciones guardadas correctamente.</div>}
      {!d.available && (
        <p className="notice">
          Sin periodo disponible para configurar el año académico.
        </p>
      )}
      {result ? (
        <section className="card stack">
          <h2>Credenciales del docente</h2>
          <p>
            Entrega confidencial de uso único. La contraseña vence en siete
            días. Al cerrar no podrá volver a consultarse.
          </p>
          <dl>
            {[
              ["Institución", result.name],
              ["Código", result.code],
              ["Docente", result.teacher_name],
              ["Usuario", result.login],
              ["Contraseña temporal", result.temporary],
            ].map(([label, value]) => (
              <div className="line" key={label}>
                <dt>{label}</dt>
                <dd>
                  <b>{value}</b>
                </dd>
              </div>
            ))}
          </dl>
          <div className="filters">
            <button
              onClick={() =>
                run(async () => {
                  await navigator.clipboard.writeText(
                    [
                      result.name,
                      result.code,
                      result.teacher_name,
                      result.login,
                      result.temporary,
                    ].join("\n"),
                  );
                  warn(
                    "Credenciales copiadas. Limpia el portapapeles tras la entrega.",
                  );
                })
              }
            >
              <Copy />
              Copiar credenciales
            </button>
            <button
              className="primary"
              disabled={snapshot().busy}
              onClick={() => {
                show(undefined);
                if (after === "assign")
                  assign(d.teachers.find((x) => x.id === result.id));
              }}
            >
              {after === "assign" ? "Continuar a asignación" : "Cerrar entrega"}
            </button>
          </div>
        </section>
      ) : task ? (
        <Editor
          data={d}
          task={task}
          key={revision}
          save={save}
          cancel={() => { setDirty(false); edit(undefined); }}
        />
      ) : null}
      {page === "Estudiantes" ? (
        <div hidden={!home}>
          <Directory
            revision={revision}
            activeYear={d.available ? d.year : undefined}
            create={(id) =>
              edit({
                title: "Crear estudiante",
                path: "students",
                room: d.rooms.find((x) => x.id === id),
              })
            }
            enroll={(id, n) =>
              edit({
                student: id,
                title: "Matricular a " + n,
                path: "enrollments",
              })
            }
          />
        </div>
      ) : (
        home &&
        (!detail ? (
          <>
            <div className="filters">
              <input
                type="search"
                aria-label={"Buscar en " + page}
                placeholder={"Buscar en " + page}
                value={filter}
                onChange={(e) => search(e.target.value)}
              />
              {!rooms && (
                <select
                  aria-label="Estado"
                  value={state}
                  onChange={(e) => limit(e.target.value)}
                >
                  <option value="">Todos los estados</option>
                  <option value="active">En actividad</option>
                  <option value="inactive">Inactivos</option>
                  <option value="empty">Sin asignaciones</option>
                </select>
              )}
              <button
                className="primary"
                disabled={!teachers && !d.available}
                onClick={() => edit({ title, path })}
              >
                <Plus />
                {title}
              </button>
            </div>
            {path === "subjects" ? (
              <SubjectList data={d} visible={visible.map((x) => x.id)} open={select} />
            ) : <div className="rooms">
              {visible.map((x) => (
                <button
                  key={x.id}
                  className="card subject text-left"
                  onClick={() => select(x.id)}
                >
                  <Icon />
                  <h2>{x.label}</h2>
                  <p>{x.info}</p>
                  <p>{x.extra}</p>
                  <span className="room-link">
                    Ver detalle
                    <ChevronRight />
                  </span>
                </button>
              ))}
            </div>}
            {!visible.length && (
              <p className="card">No hay registros para mostrar.</p>
            )}
          </>
        ) : course ? (
          <Manage key={course.id} data={d} subject={course} setDirty={setDirty}
            cancel={() => select("")}
            link={() => edit({ title: "Vincular " + course.name, path, subject: course })}
            save={(assignments) => save({ subject: course.id, assignments }, "", "assignments")}
          />
        ) : (
          <>
            <div>
              <button onClick={() => select("")}>
                <ArrowLeft />
                Volver a {page}
              </button>
            </div>
            <section className="card stack">
              <h2>{staff?.name || group?.label}</h2>
              {staff && (
                <>
                  <p>
                    {staff.login} · {staff.active ? "Activo" : "Inactivo"} ·{" "}
                    {staff.kind} {staff.document}
                  </p>
                  <div className="filters">
                    <button
                      onClick={() =>
                        edit({ title: "Editar docente", path, teacher: staff })
                      }
                    >
                      Editar información
                    </button>
                    {staff.active && (
                      <>
                        <button
                          disabled={!d.available}
                          onClick={() => assign(staff)}
                        >
                          Asignar materias
                        </button>
                        <button
                          onClick={() => {
                            if (
                              confirm(
                                "¿Restablecer la contraseña de " +
                                  staff.name +
                                  " e invalidar su sesión?",
                              )
                            )
                              save({}, "", "teachers/" + detail + "/reset");
                          }}
                        >
                          Restablecer contraseña
                        </button>
                      </>
                    )}
                    {staff.active && staff.assigned && (
                      <p>No puedes desactivar al docente con asignaciones activas.</p>
                    )}
                    <button disabled={staff.active && staff.assigned}
                      onClick={() => {
                        if (
                          confirm(
                            staff.active
                              ? "¿Desactivar a " +
                                  staff.name +
                                  "? Perderá acceso. Se conservan notas e historial."
                              : "¿Reactivar con clave temporal y sin recuperar asignaciones automáticamente?",
                          )
                        )
                          save(
                            {},
                            "",
                            "teachers/" +
                              detail +
                              (staff.active ? "/disable" : "/enable"),
                          );
                      }}
                    >
                      {staff.active ? "Desactivar" : "Reactivar"}
                    </button>
                  </div>
                </>
              )}
              {group && (
                <>
                  <p>
                    {gradeName(group.grade)} · {group.students} estudiantes ·
                    Capacidad {group.capacity || "sin límite definido"}
                  </p>
                  {!group.grade && d.available && (
                    <button
                      onClick={() =>
                        edit({
                          path,
                          title: "Confirmar grado de " + group.label,
                          room: group,
                        })
                      }
                    >
                      Vincular grado
                    </button>
                  )}
                </>
              )}
              <h2>Asignaciones · {d.year}</h2>
              {!links.length && <p>Sin asignaciones.</p>}
              {links.map((c) => (
                <div className="line row" key={c.room + c.subject}>
                  <span>
                    {name(c)} · {roomName(c.room)} · {responsible(c)}
                  </span>
                </div>
              ))}
            </section>
          </>
        ))
      )}
    </div>
  );
}
