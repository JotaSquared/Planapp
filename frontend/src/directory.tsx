import { useState, useEffect } from "react";
import { ChevronRight, Users } from "lucide-react";
import { api } from "./edge";
import { run } from "./controller";

type Person = {
  id: string;
  year: number;
  first_name: string;
  last_name: string;
  room: string | null;
  status: string;
  document?: string;
};
type Room = { id: string | null; label: string; year: number };
type DirectoryData = { rooms: Room[]; students: Person[] };
const normalize = (s: string) =>
  s
    .trim()
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
const matches = (s: Person, q: string) =>
  [
    s.last_name + " " + s.first_name,
    s.first_name + " " + s.last_name,
    s.document ?? "",
  ].some((v) => normalize(v).includes(normalize(q)));

export function Directory({
  create,
  enroll,
  revision,
  activeYear,
}: {
  create: (room: string) => void;
  enroll: (id: string, name: string) => void;
  revision: number;
  activeYear?: number;
}) {
  const [data, setData] = useState<DirectoryData>();
  const [year, choose] = useState<number>();
  const [all, toggle] = useState(false);
  const [room, select] = useState("");
  const [query, search] = useState("");
  const [status, filter] = useState("");
  const [byRoom, limit] = useState("");
  const [detail, find] = useState("");
  useEffect(() => {
    run(async () => {
      const result = await api<DirectoryData>("students");
      setData(result);
      choose((y) => y ?? result.rooms[0]?.year);
    });
  }, [revision]);
  if (!data) return <p>Consultando directorio…</p>;
  if (!data.students.length && !data.rooms.some((r) => r.id))
    return (
      <>
        <p className="card">Aún no hay estudiantes registrados.</p>
        {activeYear && (
          <button className="primary" onClick={() => create("")}>
            Crear estudiante
          </button>
        )}
      </>
    );
  if (!year) return <p>No hay años académicos disponibles.</p>;
  const rooms = data.rooms.filter((r) => r.year === year && r.id);
  const current = rooms.find((r) => r.id === room);
  const people = data.students
    .filter((s) => s.year === year)
    .sort(
      (a, b) =>
        a.last_name.localeCompare(b.last_name, "es") ||
        a.first_name.localeCompare(b.first_name, "es") ||
        a.id.localeCompare(b.id),
    );
  const groups = new Map<string, Person[]>();
  for (const person of people) {
    if (person.room && person.status === "Matriculado") {
      if (!groups.has(person.room)) groups.set(person.room, []);
      groups.get(person.room)!.push(person);
    }
  }
  const enrolled = (id: string | null) => groups.get(id ?? "") ?? [];
  const cards = rooms
    .map((r) => ({ ...r, group: enrolled(r.id) }))
    .filter((r) => !query.trim() || r.group.some((s) => matches(s, query)));
  const visible = current
    ? enrolled(room).filter((s) => matches(s, detail))
    : people.filter(
        (s) =>
          (!status || s.status === status) &&
          (!byRoom || s.room === byRoom) &&
          matches(s, query),
      );
  const identified = people.some((s) => s.document);
  return (
    <section className="directory stack">
      {year === activeYear && (
        <div>
          <button className="primary" onClick={() => create(room)}>
            Crear estudiante
          </button>
        </div>
      )}
      {current ? (
        <>
          <nav className="filters items-center" aria-label="Ruta">
            <button onClick={() => select("")}>Por salón</button>
            <ChevronRight />
            Salón {current.label}
          </nav>
          <h2>
            Salón {current.label} · {year} · Matriculados ·{" "}
            {enrolled(room).length}
          </h2>
          <input
            type="search"
            placeholder="Buscar en el salón"
            aria-label="Buscar en el salón"
            value={detail}
            onChange={(e) => find(e.target.value)}
          />
        </>
      ) : (
        <>
          <div className="filters">
            {["Por salón", "Todos los estudiantes"].map((label, i) => (
              <button
                key={label}
                className={all === !!i ? "selected" : ""}
                aria-pressed={all === !!i}
                onClick={() => toggle(!!i)}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="filters">
            <select
              aria-label="Año académico"
              value={year}
              onChange={(e) => {
                choose(+e.target.value);
                limit("");
                filter("");
              }}
            >
              {[...new Set(data.rooms.map((r) => r.year))].map((y) => (
                <option key={y} value={y}>
                  Año {y}
                </option>
              ))}
            </select>
            <input
              type="search"
              aria-label="Buscar estudiante"
              placeholder="Buscar estudiante"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
            {all && (
              <>
                <select
                  aria-label="Salón"
                  value={byRoom}
                  onChange={(e) => limit(e.target.value)}
                >
                  <option value="">Todos los salones</option>
                  {rooms.map((r) => (
                    <option key={r.id} value={r.id!}>
                      {r.label}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Estado"
                  value={status}
                  onChange={(e) => filter(e.target.value)}
                >
                  <option value="">Todos los estados</option>
                  {[...new Set(people.map((s) => s.status))].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </>
            )}
          </div>
        </>
      )}
      {current || all ? (
        <>
          {!visible.length ? (
            <p>Sin estudiantes para esta selección.</p>
          ) : (
            <div className="card" role="table" aria-label="Directorio">
              <div role="row" className="person-header">
                {[
                  "N.º",
                  "Apellidos",
                  "Nombres",
                  ...(!current ? ["Salón"] : []),
                  ...(identified ? ["Identificación"] : []),
                  "Estado",
                ].map((h) => (
                  <strong role="columnheader" key={h}>
                    {h}
                  </strong>
                ))}
              </div>
              {visible.map((s, i) => (
                <div className="person" role="row" key={s.id}>
                  <span role="cell">{i + 1}</span>
                  <strong role="cell">{s.last_name}</strong>
                  <span role="cell">{s.first_name}</span>
                  {!current && (
                    <span role="cell">
                      {rooms.find((r) => r.id === s.room)?.label ?? "—"}
                    </span>
                  )}
                  {identified && <span role="cell">{s.document ?? "—"}</span>}
                  <span
                    role="cell"
                    className={
                      "pill " + (s.status === "Matriculado" ? "green" : "amber")
                    }
                  >
                    {s.status}
                  </span>
                  {s.status === "Sin matrícula" && year === activeYear && (
                    <button
                      onClick={() =>
                        enroll(s.id, s.first_name + " " + s.last_name)
                      }
                    >
                      Matricular
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </>
      ) : (
        <div className="rooms">
          {!cards.length && (
            <p>
              Sin salones para esta búsqueda. Consulta también Todos los
              estudiantes.
            </p>
          )}
          {cards.map((r) => (
            <button
              key={r.id}
              className="card subject text-left"
              onClick={() => {
                select(r.id!);
                find(query);
              }}
            >
              <h2>Salón {r.label}</h2>
              <span className="flex gap-2">
                <Users />
                {r.group.length}{" "}
                {r.group.length === 1
                  ? "estudiante matriculado"
                  : "estudiantes matriculados"}
              </span>
              <span className="room-link">
                Ver estudiantes <ChevronRight />
              </span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
