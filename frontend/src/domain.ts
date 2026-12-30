import Decimal from "decimal.js";
export type Activity = {
  id: string;
  name: string;
  goal: string;
  weight: string;
  draft: boolean;
};
export type Student = {
  id: string;
  last_name: string;
  first_name: string;
  complete?: boolean;
};
export type Cell = {
  activity: string;
  enrollment: string;
  value: string | null;
  version: number;
  id?: string;
  changed?: string;
};
export type Edit = Cell & {
  history?: { value: string | null; when: string }[];
  book: string;
  operation: string;
  when: string;
  error?: string;
};
export type Book = {
  id: string;
  room: string;
  subject: string;
  label: string;
  year: number;
  number: number;
  cutoff: string;
  editable: boolean;
  minimum: string;
  maximum: string;
  pass: string;
  teacher_name: string;
  students: Student[];
  activities: Activity[];
  scores: Cell[];
};
export type RoomRow = Pick<Book, "room" | "year" | "number" | "label"> & {
  students: number;
  subject_id: string | null;
  subject: string | null;
  teacher_name: string | null;
  book: string | null;
};
export type Data = {
  counts?: {
    students: number;
    teachers: number;
    classrooms: number;
    subjects: number;
    vacancies: number;
  };
  rooms?: RoomRow[];
  user: {
    id: string;
    org: string;
    name: string;
    school: string;
    role: string;
    testing?: boolean;
    setup?: string;
  };
  books: Book[];
};
export const same = (a: Cell, b: Cell) =>
  a.activity === b.activity && a.enrollment === b.enrollment;
export function parse(raw: string, min: number, max: number, manual = true) {
  const text = raw.trim().replace(",", ".");
  if (!/^-?\d+(\.\d{1,2})?$/.test(text))
    throw Error("Ingresa una nota con hasta dos decimales.");
  let v = new Decimal(text);
  if (manual && /^\d{2}$/.test(text) && v.gt(max)) v = v.div(10);
  if (v.lt(min) || v.gt(max))
    throw Error("La nota debe estar entre " + min + " y " + max + ".");
  return v.toFixed(2);
}
export function compute(
  acts: Activity[],
  cells: Cell[],
  threshold: number,
  closed = false,
) {
  const saved = acts.filter((a) => !a.draft);
  const { complete } = weightSummary(saved.map((a) => String(a.weight)));
  let total = new Decimal(0), n = 0;
  for (const a of saved) {
    const val = cells.find((x) => x.activity === a.id)?.value;
    if (val != null && val !== "") {
      n++;
      if (complete) total = total.add(new Decimal(val).mul(a.weight));
    }
  }
  if (!complete) return {
    value: "", n, status: saved.length ? "Configuración parcial" : "Sin configurar",
  };
  const value = total.div(100).toFixed(2, Decimal.ROUND_HALF_UP);
  return {
    value: n ? value : "",
    n,
    status: !n
      ? "Sin notas"
      : n < saved.length && !closed
          ? "Incompleta"
          : Number(value) >= threshold
            ? "Aprobada"
            : "Reprobada",
  };
}
export function percent(done: number, expected: number) {
  if (!expected) return null;
  return done === expected
    ? 100
    : Math.min(99.9, Math.round((1000 * done) / expected) / 10);
}
export function stats(b: Book) {
  const saved = b.activities.filter((a) => !a.draft);
  const activities = new Set(saved.map((a) => a.id));
  const students = new Set(b.students.map((s) => s.id));
  const weights = weightSummary(saved.map((a) => String(a.weight)));
  const configured = weights.complete;
  const partial = saved.length > 0 && !configured;
  const expected = students.size * activities.size;
  const done = expected
    ? new Set(
        b.scores
          .filter(
            (c) =>
              c.value != null &&
              c.value !== "" &&
              students.has(c.enrollment) &&
              activities.has(c.activity),
          )
          .map((c) => c.enrollment + "/" + c.activity),
      ).size
    : 0;
  const complete = configured && expected > 0 && done === expected;
  return {
    configured,
    partial,
    weights,
    complete,
    status: partial ? "Configuración parcial" : !configured
      ? "Sin configurar"
      : !students.size
        ? "Sin estudiantes"
        : complete
          ? "Completa"
          : "En progreso",
    done,
    expected,
    left: expected - done,
    pct: percent(done, expected),
  };
}
export function groupRooms(rows: RoomRow[], books: Book[]) {
  const byId = new Map(books.map((b) => [b.id, b]));
  const groups = new Map<string, Map<string | null, RoomRow>>();
  for (const row of rows) {
    const key = [row.room, row.year, row.number].join("/");
    if (!groups.has(key)) groups.set(key, new Map());
    groups.get(key)!.set(row.subject_id, row);
  }
  return Array.from(groups, ([key, entries]) => {
    const [first] = entries.values();
    const { label, year, number, students } = first;
    const subjects = Array.from(entries.values())
      .filter((r) => r.subject_id)
      .map((r) => {
        const b = r.book && byId.get(r.book);
        const book =
          b && b.room === r.room && b.year === year && b.number === number
            ? b
            : undefined;
        return { row: r, book, progress: book && stats(book) };
      });
    const done = subjects.filter(
      (s) => s.progress?.complete && s.book?.students.length === students,
    ).length;
    const pct = percent(done, subjects.length);
    // El tablero administrativo recibe el resultado central por matrícula.
    const counts = new Map<string, number>();
    for (const { book, progress } of subjects) {
      if (!book || !progress?.configured) continue;
      for (const student of book.students) {
        if (student.complete)
          counts.set(student.id, (counts.get(student.id) ?? 0) + 1);
      }
    }
    const completed = [...counts.values()].filter(
      (n) => n === subjects.length,
    ).length;
    return {
      completed,
      key,
      room: first.room,
      label,
      year,
      number,
      students,
      subjects,
      done,
      pct,
    };
  });
}
export function overlay(b: Book, queue: Edit[]): Book {
  const edits = queue.filter((x) => x.book === b.id);
  return {
    ...b,
    scores: [
      ...edits,
      ...b.scores.filter((s) => !edits.some((e) => same(e, s))),
    ],
  };
}

export function weight(raw: string) {
  const value = raw.trim().replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(value)) return null;
  const n = new Decimal(value);
  return n.gt(0) && n.lte(100) ? n : null;
}

export function weightSummary(values: string[]) {
  let total = new Decimal(0);
  let valid = true;
  for (const v of values) {
    const n = weight(v);
    if (n) total = total.plus(n);
    else if (v.trim()) valid = false;
  }
  const remaining = new Decimal(100).minus(total);
  return {
    total,
    remaining,
    valid,
    applicable: valid && total.gt(0) && remaining.gte(0) && values.every((v) => !!v.trim()),
    complete: valid && remaining.isZero() && values.every((v) => !!v.trim()),
  };
}

export function equalWeights(count: number) {
  if (count < 1 || count > 10000) return [];
  const units = Math.floor(10000 / count);
  const extra = 10000 % count;
  return Array.from({ length: count }, (_, i) =>
    new Decimal(units + (i >= count - extra ? 1 : 0)).div(100).toFixed(2),
  );
}
