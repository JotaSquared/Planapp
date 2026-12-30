import {
  api,
  authorize,
  Failure,
  lock,
  restore,
  save,
  State,
  stored,
  trusted,
  valid,
} from "./edge";
import { Book, Cell, Data, Edit, same } from "./domain";
export type View = {
  activation?: boolean;
  state?: State;
  online: boolean;
  busy: boolean;
  error: string;
};
let view: View = { online: navigator.onLine, busy: false, error: "" };
const listeners = new Set<() => void>();
export const subscribe = (f: () => void) => {
  listeners.add(f);
  return () => {
    listeners.delete(f);
  };
};
export const snapshot = () => view;
function set(v: Partial<View>) {
  view = { ...view, ...v };
  listeners.forEach((f) => f());
}
export const warn = (error: string) => set({ error });
let jobs = Promise.resolve();
export function run(task: () => Promise<void>) {
  jobs = jobs.then(async () => {
    set({ busy: true, error: "" });
    try {
      await task();
    } catch (e) {
      if (e instanceof Failure && e.status === 401) {
        await lock();
        set({ state: undefined, activation: false });
      }
      if (!navigator.onLine || e instanceof TypeError) set({ online: false });
      warn(
        e instanceof TypeError
          ? "Servicio no disponible. Verifica la conexión."
          : String((e as Error).message),
      );
    } finally {
      set({ busy: false });
    }
  });
  return jobs;
}
async function commit(s: State) {
  await save(s);
  set({ state: s });
}
async function refresh(queue: Edit[], id: string) {
  const data = await api<Data>("dashboard");
  if (data.user.id !== id) throw Error("La cuenta cambió. Vuelve a ingresar.");
  await commit({ data, queue, last: new Date().toISOString() });
  set({ online: true });
}
const pendingLogout = "planapp.logout";
async function finishLogout() {
  if (!localStorage.getItem(pendingLogout)) return;
  await api("auth/logout", "POST");
  localStorage.removeItem(pendingLogout);
}
export async function login(body: unknown) {
  await lock();
  await finishLogout();
  const { role, id, activation } = await api("auth/login", "POST", body);
  if (activation) return set({ activation: true });
  await openAccount(role, id);
}
async function openAccount(role: string, id: string) {
  let old: State | undefined;
  if (
    role === "teacher" &&
    ((await stored(id)) ||
      confirm(
        "¿Es un equipo de confianza? Aceptar habilita copias cifradas para calificar sin Internet. Cancelar permite trabajar solo en línea.",
      ))
  ) {
    await authorize(id);
    old = await restore();
  }
  await refresh(old?.queue || [], id);
  if (old?.queue.length) await send();
}
export async function activate(password: string) {
  const { id, role } = await api("auth/activate", "POST", { password });
  set({ activation: false });
  await openAccount(role, id);
}
export async function logout() {
  if (
    view.state?.queue.length &&
    !confirm(
      "Hay cambios pendientes. ¿Salir y conservarlos cifrados en este equipo?",
    )
  )
    return;
  await lock();
  set({ state: undefined, activation: false });
  localStorage.setItem(pendingLogout, "1");
  if (navigator.onLine) await finishLogout();
  else warn("Sesión local cerrada. Reconecta este equipo para completar el cierre en el servidor.");
}
async function batch(edits: Edit[]) {
  const out = await api<
    { operation: string; score?: Cell; error?: string; status?: number }[]
  >("sync", "POST", edits);
  const failed = edits.flatMap((e) => {
    const item = out.find((x) => x.operation === e.operation);
    return item?.score
      ? []
      : [{ ...e, error: item?.error || "Falta confirmación" }];
  });
  return { failed, accepted: out.flatMap((x) => (x.score ? [x.score] : [])) };
}
function apply(state: State, accepted: Cell[], queue: Edit[]): State {
  return {
    ...state,
    queue,
    last: new Date().toISOString(),
    data: {
      ...state.data,
      books: state.data.books.map((book) => {
        const changes = accepted.filter((c) =>
          book.activities.some((a) => a.id === c.activity),
        );
        if (!changes.length) return book;
        return {
          ...book,
          scores: [
            ...book.scores.filter((c) => !changes.some((a) => same(c, a))),
            ...changes,
          ],
        };
      }),
    },
  };
}
export async function reloadConfiguration() {
  const s = view.state;
  if (s) await refresh(s.queue, s.data.user.id);
}
export async function send() {
  const s = view.state;
  if (!s || !navigator.onLine) return;
  const me = s.data.user;

  let q = s.queue;
  const pending = q.filter((e) => !e.error).slice(0, 500);
  if (pending.length) {
    const { failed, accepted } = await batch(pending);
    q = [...q.filter((e) => !pending.includes(e)), ...failed];
    await commit(apply(s, accepted, q));
    if (!failed.length) {
      set({ online: true });
      return;
    }
  }
  await refresh(q, me.id);
}
export async function change(b: Book, cell: Cell, value: string | null) {
  const s = view.state!;
  if (!b.editable || Date.parse(b.cutoff) <= Date.now())
    throw Error("Periodo cerrado");
  if (!s) throw Error("La sesión ya no está disponible.");
  const prev = s.queue.find((e) => same(e, cell));
  if (prev?.error)
    throw Error("Revisa el conflicto antes de cambiar esta nota.");
  const x: Edit = {
    book: b.id,
    activity: cell.activity,
    enrollment: cell.enrollment,
    value,
    version: prev?.version ?? cell.version,
    operation: crypto.randomUUID(),
    when: new Date().toISOString(),
    history: prev
      ? [...(prev.history || []), { value: prev.value, when: prev.when }]
      : [],
  };
  if (value === null) {
    if (!navigator.onLine || prev || !cell.id)
      throw Error("Sincroniza antes de borrar.");
    if (!confirm("¿Borrar esta calificación?")) return;
    await api(
      "scores/" +
        cell.id +
        "?version=" +
        cell.version +
        "&operation=" +
        x.operation,
      "DELETE",
    );
    await send();
  } else if (trusted()) {
    await commit({
      ...s,
      queue: [...s.queue.filter((e) => !same(e, cell)), x],
    });
  } else {
    const { failed, accepted } = await batch([x]);
    if (failed.length) {
      await refresh([], s.data.user.id);
      throw Error(failed[0].error);
    }
    await commit(apply(s, accepted, []));
  }
}
export async function resolve(edit: Edit, local: boolean) {
  const s = view.state!;
  const book = s.data.books.find((b) => b.id === edit.book);
  if (!book?.editable || !view.online)
    throw Error("No se puede resolver en este momento.");
  const latest = book.scores.find((c) => same(c, edit));
  const queue = s.queue.filter((x) => x !== edit);
  if (local)
    queue.push({
      ...edit,
      version: latest?.version || 0,
      operation: crypto.randomUUID(),
      error: undefined,
    });
  await commit({ ...s, queue });
  await send();
}
async function sendIfPending() {
  if (view.state?.queue.length) await send();
}
export function start() {
  run(async () => {
    if (navigator.onLine) await finishLogout();
    const s = await restore();
    if (s) {
      set({ state: s });
      if (navigator.onLine && s.queue.length)
        await refresh(s.queue, s.data.user.id);
      await send();
    }
  });
  window.addEventListener("offline", () => {
    set({ online: false });
    if (!trusted()) set({ state: undefined });
  });
  window.addEventListener("online", () => {
    set({ online: true });
    run(async () => {
      await finishLogout();
      const s = view.state;
      if (s) {
        await refresh(s.queue, s.data.user.id);
        await sendIfPending();
      }
    });
  });
  setInterval(() => {
    if (view.state?.queue.some((x) => !x.error) && navigator.onLine) run(send);
  }, 30000);
  setInterval(() => {
    if (trusted() && !valid())
      run(async () => {
        await lock();
        set({ state: undefined, error: "Vuelve a ingresar en línea." });
      });
  }, 1000);
  window.addEventListener("beforeunload", (e) => {
    if (view.state?.queue.length || view.busy) e.preventDefault();
  });
}
