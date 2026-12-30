import { expect, it } from "vitest";
import {
  Book,
  equalWeights,
  weightSummary,
  compute,
  groupRooms,
  overlay,
  parse,
  stats,
} from "./domain";
const calc = (values: (string | null)[]) =>
  compute(
    values.map((_, i) => ({
      id: String(i),
      weight: String(100 / values.length),
      name: "",
      goal: "",
      draft: false,
    })),
    values.map((value, i) => ({
      value,
      activity: String(i),
      enrollment: "a",
      version: 1,
    })),
    3,
  );
it("conserva pesos y redondea al final", () =>
  expect(calc(["4", "4", null, "4.5"])).toMatchObject({
    value: "3.13",
    status: "Incompleta",
  }));
it("distingue cero y ausencia", () => {
  expect(calc([null]).value).toBe("");
  expect(calc(["0"]).value).toBe("0.00");
});

it("cuenta una matrícula solo si completó todas las asignaturas, incluso reprobadas", () => {
  const b = {
    ...sample,
    students: [{ ...sample.students[0], complete: true }],
  };
  const second = { ...b, id: "c" };
  const rows = [b, second].map((x) => ({
    ...x,
    students: 1,
    book: x.id,
    subject_id: x.id,
  }));
  expect(groupRooms(rows, [b, second])[0].completed).toBe(1);
  expect(
    groupRooms(rows, [
      b,
      { ...second, students: [{ ...b.students[0], complete: false }] },
    ])[0].completed,
  ).toBe(0);
});
it("aplica umbral redondeado", () =>
  expect(calc(["2.99", "3"]).status).toBe("Aprobada"));
it("convierte según escala", () => {
  expect(parse("45", 0, 5)).toBe("4.50");
  expect(parse("45", 1, 100)).toBe("45.00");
  expect(() => parse("45", 0, 5, false)).toThrow();
});

const sample: Book = {
  id: "b",
  room: "r",
  label: "7A",
  year: 2026,
  number: 2,
  subject: "Álgebra",
  teacher_name: "Docente",
  minimum: "0",
  maximum: "5",
  pass: "3",
  cutoff: "",
  editable: false,
  students: [{ id: "e", first_name: "A", last_name: "B" }],
  activities: [
    { id: "a", weight: "100", name: "Taller", goal: "", draft: false },
  ],
  scores: [{ activity: "a", enrollment: "e", value: "0", version: 1 }],
};
it("cuenta el cero aunque esté cerrada y excluye notas vacías o ajenas", () => {
  expect(stats(sample)).toMatchObject({ complete: true, pct: 100 });
  const cell = sample.scores[0];
  expect(
    stats({
      ...sample,
      scores: [
        { ...cell, value: null },
        { ...cell, enrollment: "otra" },
      ],
    }).complete,
  ).toBe(false);
  const empty = { ...sample, scores: [] };
  expect(
    stats(overlay(empty, [{ ...cell, book: "b", operation: "1", when: "" }]))
      .complete,
  ).toBe(true);
  expect(stats(empty).complete).toBe(false);
});
it("exige alumnos, actividades confirmadas y peso del 100 %", () => {
  expect(stats({ ...sample, students: [] })).toMatchObject({
    status: "Sin estudiantes",
    pct: null,
    complete: false,
  });
  for (const activities of [
    [],
    [{ ...sample.activities[0], draft: true }],
  ]) {
    expect(stats({ ...sample, activities })).toMatchObject({
      status: "Sin configurar",
      pct: null,
      complete: false,
    });
  }
});
it("no redondea a completa una planilla con 200 de 201 notas y un duplicado", () => {
  const students = Array.from({ length: 201 }, (_, i) => ({
    ...sample.students[0],
    id: String(i),
  }));
  const scores = students
    .slice(1)
    .map((s) => ({ ...sample.scores[0], enrollment: s.id }));
  expect(
    stats({ ...sample, students, scores: [...scores, scores[0]] }),
  ).toMatchObject({ done: 200, complete: false, pct: 99.5 });
});
it("separa salones y periodos, conserva asignaturas sin planilla y no multiplica matrículas", () => {
  const row = { ...sample, students: 1, book: "b", subject_id: "s" };
  const result = groupRooms(
    [
      row,
      row,
      { ...row, subject_id: "s2", book: null },
      { ...row, number: 1 },
      { ...row, room: "otro", subject_id: null, book: null },
      { ...row, year: 2027 },
    ],
    [sample],
  );
  expect(result).toHaveLength(4);
  expect(result[0]).toMatchObject({ done: 1, students: 1, pct: 50 });
  expect(result[1].pct).toBe(0);
  expect(result[2].pct).toBeNull();
  expect(result[3].pct).toBe(0);
});
it("reparte centésimas exactas y conserva el residuo", () => {
  expect(equalWeights(3)).toEqual(["33.33", "33.33", "33.34"]);
  for (const n of [1, 6, 17, 350])
    expect(weightSummary(equalWeights(n)).complete).toBe(true);
});
it("calcula restante, exceso y validez con coma y punto", () => {
  expect(weightSummary(["20,5", "59.50"]).remaining.toString()).toBe("20");
  expect(weightSummary(["80", "30"]).remaining.toString()).toBe("-10");
  for (const x of ["", "0", "-1", "101", "1.000"])
    expect(weightSummary(["100", x]).complete).toBe(false);
  expect(weightSummary(["0,01", "99.99"]).complete).toBe(true);
});

it("separa avance y definitiva incluso con ceros y borradores", () => {
  const a = sample.activities[0], cell = sample.scores[0];
  for (const weight of ["0.01", "10", "99.99"]) {
    const b = {...sample, activities: [{...a, weight}]};
    expect(stats(b)).toMatchObject({pct:100, complete:false, status:"Configuración parcial"});
    expect(compute(b.activities,b.scores,3)).toMatchObject({value:"", n:1});
  }
  const b = {...sample, activities: [{...a, weight:"20"}, {...a, id:"b", weight:"15"},
    {...a, id:"c", weight:"65", draft:true}], scores:[cell,{...cell, activity:"b", value:"4"}]};
  expect(stats(b)).toMatchObject({expected:2, done:2, pct:100, configured:false, complete:false});
  expect(compute(b.activities,b.scores,3,true)).toEqual({value:"", n:2, status:"Configuración parcial"});
  b.activities[2].draft=false;
  expect(compute(b.activities,b.scores,3)).toMatchObject({value:"0.60", status:"Incompleta"});
  expect(stats(b).complete).toBe(false);
});

it("acepta pesos parciales exactos y rechaza exceso, cero y campos incompletos", () => {
  for (const v of [["0,01"],["20","15"],["99.99"],["99.99","0.01"],["100"]])
    expect(weightSummary(v).applicable).toBe(true);
  for (const v of [[],["0"],["-1"],["0.001"],["100.01"],["100","0,01"],["80","35"],["20",""]])
    expect(weightSummary(v).applicable).toBe(false);
});
