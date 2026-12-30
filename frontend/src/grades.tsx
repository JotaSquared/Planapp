import { useState } from "react";
import { BookOpen, Check, ChevronRight } from "lucide-react";
import { Book, groupRooms, RoomRow, stats } from "./domain";
import { Reports } from "./reports";

export function Progress({
  status,
  pct,
}: {
  status: string;
  pct: number | null;
}) {
  return (
    <span className="progress-info">
      <span>
        {pct === 100 && status !== "Configuración parcial" && <Check />}
        {status}
        {pct !== null && (status === "Configuración parcial" ? " · Avance de notas " : " · ") + pct.toLocaleString("es-CO") + " %"}
      </span>
      {pct !== null && <progress aria-label={status} value={pct} max={100} />}
    </span>
  );
}

export function BookButton({
  book,
  open,
  admin = false,
}: {
  book: Book;
  open: () => void;
  admin?: boolean;
}) {
  const info = stats(book);
  return (
    <button
      className={
        "listbutton " +
        (info.complete ? "complete" : info.pct === null ? "inactive" : "")
      }
      onClick={open}
    >
      <BookOpen />
      <span className="text-left">
        <span>
          {book.subject} · {book.label}
        </span>
        {admin && book.teacher_name && <small>{book.teacher_name}</small>}
        {info.left > 0 && (
          <small>
            {info.left} {info.left === 1 ? "pendiente" : "pendientes"}
          </small>
        )}
      </span>
      <Progress {...info} />
      <ChevronRight />
    </button>
  );
}

export function AdminGrades({
  rows,
  books,
  open,
}: {
  rows: RoomRow[];
  books: Book[];
  open: (id: string) => void;
}) {
  const groups = groupRooms(rows, books);
  const [year, setYear] = useState(groups[0]?.year);
  const annual = groups.filter((g) => g.year === year);
  const [period, setPeriod] = useState(annual[0]?.number);
  const [query, search] = useState("");
  const [key, select] = useState("");
  const [subject, find] = useState("");
  const [status, filter] = useState("");
  const room = groups.find((g) => g.key === key);
  if (!groups.length) return <p>Sin salones con periodo disponible.</p>;
  if (room) {
    const visible = room.subjects.filter(
      ({ row, progress }) =>
        row.subject?.toLowerCase().includes(subject.trim().toLowerCase()) &&
        (!status || status === (progress?.status ?? "Sin planilla")),
    );
    return (
      <>
        <nav aria-label="Ruta" className="flex items-center gap-2">
          <button onClick={() => select("")}>Calificaciones</button>
          <ChevronRight /> Salón {room.label}
        </nav>
        <Reports room={room.room} year={year} period={period} open={open}>
          <div className="filters">
            <input
              type="search"
              aria-label="Buscar asignatura"
              placeholder="Buscar asignatura"
              value={subject}
              onChange={(e) => find(e.target.value)}
            />
            <select
              aria-label="Estado de avance"
              value={status}
              onChange={(e) => filter(e.target.value)}
            >
              <option value="">Todos los estados</option>
              {[
                "Completa",
                "En progreso",
                "Configuración parcial",
                "Sin configurar",
                "Sin estudiantes",
                "Sin planilla",
              ].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </div>
          <div className="card">
            {!visible.length && (
              <p>
                {room.subjects.length
                  ? "Sin coincidencias."
                  : "Sin asignaturas."}
              </p>
            )}
            {visible.map(({ row, book }) =>
              book ? (
                <BookButton
                  key={book.id}
                  book={book}
                  admin
                  open={() => open(book.id)}
                />
              ) : (
                <p className="line" key={row.subject_id}>
                  {row.subject} · {row.teacher_name} · Sin planilla
                </p>
              ),
            )}
          </div>
        </Reports>
      </>
    );
  }
  const visible = annual.filter(
    (g) =>
      g.number === period &&
      g.label.toLowerCase().includes(query.trim().toLowerCase()),
  );
  return (
    <>
      <h2>Salones</h2>
      <div className="filters">
        <select
          aria-label="Año académico"
          value={year}
          onChange={(e) => {
            const next = Number(e.target.value);
            setYear(next);
            setPeriod(groups.find((g) => g.year === next)!.number);
          }}
        >
          {[...new Set(groups.map((g) => g.year))].map((y) => (
            <option key={y} value={y}>
              Año {y}
            </option>
          ))}
        </select>
        <select
          aria-label="Periodo"
          value={period}
          onChange={(e) => setPeriod(+e.target.value)}
        >
          {[...new Set(annual.map((g) => g.number))].map((n) => (
            <option key={n} value={n}>
              Periodo {n}
            </option>
          ))}
        </select>
        <input
          type="search"
          aria-label="Buscar salón"
          placeholder="Buscar salón"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
      </div>
      {!visible.length && <p>Sin salones para estos filtros.</p>}
      <div className="rooms">
        {visible.map((g) => (
          <button
            key={g.key}
            className={
              "card subject text-left " +
              (g.pct === 100 ? "complete" : g.pct === null ? "inactive" : "")
            }
            onClick={() => {
              find("");
              filter("");
              select(g.key);
            }}
          >
            <h2>Salón {g.label}</h2>
            <span>
              {g.students} {g.students === 1 ? "estudiante" : "estudiantes"} ·{" "}
              {g.subjects.length}{" "}
              {g.subjects.length === 1 ? "asignatura" : "asignaturas"}
            </span>
            {g.subjects.length > 0 && (
              <span>
                Asignaturas completas · {g.done} de {g.subjects.length}
              </span>
            )}
            <Progress
              status={
                g.pct === null
                  ? "Sin asignaturas"
                  : g.pct === 100
                    ? "Completo"
                    : !g.students
                      ? "Sin estudiantes"
                      : "En progreso"
              }
              pct={g.pct}
            />
            <span>
              Estudiantes · {g.completed}{" "}
              {g.completed === 1 ? "completo" : "completos"} ·{" "}
              {g.students - g.completed}{" "}
              {g.students - g.completed === 1 ? "pendiente" : "pendientes"}
            </span>
            <span className="room-link">
              Ver calificaciones <ChevronRight />
            </span>
          </button>
        ))}
      </div>
    </>
  );
}
