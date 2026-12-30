import { Academic } from "./academic";
import { GlobalPanel, PasswordFields } from "./global";
import React, { useState, useSyncExternalStore } from "react";
import { createRoot } from "react-dom/client";
import {
  BookOpen,
  House,
  Users,
  GraduationCap,
  NotebookTabs,
  Cloud,
  CloudOff,
  CloudCheck,
  ArrowRight,
  ChevronRight,
  Eye,
  EyeOff,
  LogOut,
  RefreshCw,
  Layers,
  ClipboardCheck,
  CalendarDays,
  TriangleAlert,
  PanelLeftClose,
  School,
  LayoutGrid,
  ArrowLeft,
  Check,
  Clock3,
  Sun,
  Moon,
} from "lucide-react";
import { Book, stats, overlay, percent } from "./domain";
import { AdminGrades, BookButton, Progress } from "./grades";
import {
  login,
  activate,
  logout,
  run,
  send,
  snapshot,
  start,
  subscribe,
  warn,
  resolve,
} from "./controller";
import { trusted } from "./edge";
import { Sheet } from "./sheet";
import "@fontsource-variable/inter";
import "./styles.css";

function Logo() {
  return (
    <strong className="logo">
      <i>
        <BookOpen />
      </i>
      Planapp
    </strong>
  );
}
function Login() {
  const [shown, show] = useState(false);
  const { busy, online } = snapshot();
  return (
    <main className="login">
      <form
        className="card"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          localStorage.setItem(
            "code",
            f.has("remember") ? String(f.get("code")) : "",
          );
          run(() =>
            login({
              code: f.get("code"),
              login: f.get("login"),
              password: f.get("password"),
            }),
          );
        }}
      >
        <Logo />
        <h1>Iniciar sesión</h1>
        {!online && (
          <p className="notice">
            Sin conexión. La consulta y descarga de boletines requieren volver a
            ingresar en línea.
          </p>
        )}
        <label>
          Código institucional
          <input
            name="code"
            autoComplete="organization"
            defaultValue={localStorage.code || ""}
            required
          />
        </label>
        <label>
          Usuario
          <input name="login" autoComplete="username" required />
        </label>
        <label>
          Contraseña
          <div className="relative">
            <input
              name="password"
              type={shown ? "text" : "password"}
              autoComplete="current-password"
              required
            />
            <button
              type="button"
              aria-label="Mostrar contraseña"
              className="eye"
              onClick={() => show(!shown)}
            >
              {shown ? <EyeOff /> : <Eye />}
            </button>
          </div>
        </label>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            defaultChecked={!!localStorage.code}
            name="remember"
          />
          Recordar código institucional
        </label>
        <button className="primary w-full" disabled={busy || !online}>
          {online ? "Ingresar" : "Necesitas conexión para ingresar"}
        </button>
      </form>
    </main>
  );
}
function Status() {
  const { online, state: s, busy } = snapshot();
  const n = s?.queue.length;
  return (
    <span className={"pill " + (!online || n ? "amber" : "green")}>
      {!online ? <CloudOff /> : n ? <Cloud /> : <CloudCheck />}
      {!online
        ? "Sin conexión"
        : busy
          ? "Procesando"
          : n
            ? n + (n === 1 ? " pendiente" : " pendientes")
            : trusted()
              ? "Sincronizado"
              : "En línea"}
    </span>
  );
}
function Panels({ items }: { items: Book[] }) {
  const counts = snapshot().state!.data.counts;
  const teacher = snapshot().state!.data.user.role === "teacher";
  const unique = (f: (b: Book) => string) => new Set(items.map(f)).size;
  const students = new Set(items.flatMap((b) => b.students.map((s) => s.id)))
    .size;
  const metrics = teacher
    ? [
        [BookOpen, unique((b) => b.subject), "Asignaturas"],
        [School, unique((b) => b.label), "Salones"],
        [
          ClipboardCheck,
          items.filter((b) => stats(b).complete).length + " de " + items.length,
          "Planillas completas",
        ],
        [
          Clock3,
          items.reduce((n, b) => n + stats(b).left, 0),
          "Notas pendientes",
        ],
      ]
    : [
        [GraduationCap, counts?.students ?? students, "Estudiantes"],
        [Users, counts?.teachers ?? unique((b) => b.teacher_name), "Docentes"],
        [School, counts?.classrooms ?? unique((b) => b.label), "Salones"],
        [BookOpen, counts?.subjects ?? unique((b) => b.subject), "Asignaturas"],
      ];
  return (
    <div className="metrics">
      {metrics.map(([Icon, n, t]: any) => (
        <div className="card flex items-center gap-4" key={t}>
          <Icon />
          <div>
            <b>{n}</b>
            <small>{t}</small>
          </div>
        </div>
      ))}
    </div>
  );
}
function Sync() {
  const s = snapshot().state!;
  return (
    <>
      <div className="row">
        <h1>Sincronización</h1>
        <button
          className="primary"
          disabled={!snapshot().online}
          onClick={() => run(send)}
        >
          <RefreshCw />
          Sincronizar ahora
        </button>
      </div>
      <div className="card stack">
        <Status />
        <p>
          {trusted()
            ? "Copias locales cifradas en este equipo"
            : "Modo solo en línea"}
        </p>
        <p>
          Última consulta al servidor ·{" "}
          {s.last && new Date(s.last).toLocaleString("es-CO")}
        </p>
        {!s.queue.length && <p>Sin cambios pendientes.</p>}
        {s.queue.map((e) => {
          const b = s.data.books.find((b) => b.id === e.book),
            student = b?.students.find((a) => a.id === e.enrollment),
            act = b?.activities.find((a) => a.id === e.activity);
          if (!b || !student || !act)
            return (
              <p key={e.operation}>Cambio protegido · Requiere revisión</p>
            );
          const remote = b.scores.find(
            (x) => x.activity === e.activity && x.enrollment === e.enrollment,
          );
          return (
            <div className="line" key={e.operation}>
              <b>
                {b.subject} · {b.label} · {student.last_name} · {act.name}
              </b>
              <p>
                {e.error || "Guardado localmente"} · {e.value} ·{" "}
                {new Date(e.when).toLocaleString("es-CO")}
              </p>
              {e.error && (
                <p>
                  Servidor · {remote?.value ?? "Sin nota"}{" "}
                  {remote?.changed &&
                    new Date(remote.changed).toLocaleString("es-CO")}
                </p>
              )}
              {e.error === "Conflicto de versión" && b.editable && (
                <div className="flex gap-3">
                  <button onClick={() => run(() => resolve(e, true))}>
                    Conservar local
                  </button>
                  <button onClick={() => run(() => resolve(e, false))}>
                    Conservar central
                  </button>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </>
  );
}
function Workspace() {
  const { state: s, online } = snapshot();
  const { user, books } = s!.data;
  const teacher = user.role === "teacher";
  const items = teacher ? books.map((b) => overlay(b, s!.queue)) : books;
  const [page, go] = useState("Inicio"),
    [filter, setFilter] = useState(""),
    [mini, collapse] = useState(false);
  const [dark, theme] = useState(
    document.documentElement.classList.contains("dark"),
  );
  const b = items.find((x) => x.id === page);
  const [section, resetSection] = useState(0);
  const [dirty, setDirty] = useState(false);
  function leaveSection() {
    if (dirty && !confirm("Hay cambios sin guardar. ¿Descartarlos y salir?")) return false;
    setDirty(false);
    return true;
  }
  const nav = (name: string, subject = "") => {
    if (page === "Asignaturas") {
      if (!leaveSection()) return;
      if (name === page) resetSection((v) => v + 1);
    }
    if (!items.some((x) => x.id === name) && !b) setFilter(subject);
    go(name);
    if (
      online &&
      ((b && s!.queue.length) || (!teacher && name === "Calificaciones") ||
        (teacher && !s!.queue.length && ["Inicio", "Mis asignaturas", "Mis planillas"].includes(name)))
    )
      run(send);
  };
  const menu = teacher
    ? [
        [House, "Inicio"],
        [BookOpen, "Mis asignaturas"],
        [NotebookTabs, "Mis planillas"],
        [RefreshCw, "Sincronización"],
      ]
    : [
        [House, "Inicio"],
        [Users, "Docentes"],
        [GraduationCap, "Estudiantes"],
        [School, "Salones"],
        [BookOpen, "Asignaturas"],
        [NotebookTabs, "Calificaciones"],
      ];
  const subjects = [...new Set(items.map((x) => x.subject))];
  const rooms = [...new Set(items.map((x) => x.label))];
  const button = (x: Book) => (
    <BookButton key={x.id} book={x} open={() => nav(x.id)} />
  );
  const home = page === "Inicio";
  return (
    <div className={"shell " + (mini ? "mini " : "") + (b ? "full" : "")}>
      {!b && (
        <aside>
          <div className="row">
            <Logo />
            <button
              aria-label="Contraer menú"
              className="plain"
              onClick={() => collapse(!mini)}
            >
              <PanelLeftClose />
            </button>
          </div>
          {menu.map(([Icon, name]: any) => (
            <button
              key={name}
              title={name}
              className={page === name ? "selected" : ""}
              onClick={() => nav(name)}
            >
              <Icon />
              <span>{name}</span>
            </button>
          ))}
          <button onClick={() => { if (leaveSection()) run(logout); }} title="Cerrar sesión">
            <LogOut />
            <span>Cerrar sesión</span>
          </button>
        </aside>
      )}
      <div className="content">
        <header>
          {b ? (
            <>
              <Logo />
              <button
                onClick={() =>
                  nav(teacher ? "Mis planillas" : "Calificaciones")
                }
              >
                <ArrowLeft />
                Volver
              </button>
            </>
          ) : (
            <b className="break-words min-w-0">{user.school}</b>
          )}
          <div className="flex items-center gap-3 ml-auto">
            {(b || (page !== "Calificaciones" && items.length > 0)) && (
              <span className="period">
                {(b ?? items[0]).year} · Periodo {(b ?? items[0]).number}
              </span>
            )}
            {teacher && (
              <button className="plain" onClick={() => nav("Sincronización")}>
                <Status />
              </button>
            )}
            <button
              className="plain"
              aria-label="Cambiar tema"
              onClick={() => {
                document.documentElement.classList.toggle("dark");
                localStorage.theme = dark ? "light" : "dark";
                theme(!dark);
              }}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
            <span className={"pill role " + user.role}>
              {teacher ? "Docente" : "Administrador"}
            </span>
            <i className="avatar" title={user.name}>
              {user.name.includes(" ")
                ? user.name
                    .split(" ")
                    .map((n) => n[0])
                    .join("")
                    .slice(0, 2)
                : user.name.slice(0, 2).toUpperCase()}
            </i>
          </div>
        </header>
        <main className="stack">
          {user.testing && (
            <span className="pill amber self-start">Entorno de pruebas</span>
          )}
          {b ? (
            <Sheet key={b.id} b={b} teacher={teacher} />
          ) : page === "Sincronización" ? (
            <Sync />
          ) : (
            <>
              <div className="row">
                <div>
                  <small className="over">
                    {teacher ? "DOCENCIA" : "ADMINISTRACIÓN"}
                  </small>
                  <h1>
                    {home && teacher
                      ? "Hola, " + user.name.split(" ")[0]
                      : page}
                  </h1>
                </div>
                {teacher && items.length > 0 && (
                  <span className="pill">
                    <CalendarDays />
                    {Math.max(
                      0,
                      Math.ceil(
                        (Date.parse(items[0].cutoff) - Date.now()) / 86400000,
                      ),
                    )}{" "}
                    días para el cierre
                  </span>
                )}
              </div>
              {home && <Panels items={items} />}
              {teacher && !items.length && (
                <p className="card">
                  Aún no tienes asignaturas asignadas. Consulta con
                  administración.
                </p>
              )}
              {home && !!s!.data.counts?.vacancies && (
                <p className="notice">
                  {s!.data.counts.vacancies} asignaciones sin responsable
                </p>
              )}
              {home && !teacher && !items.length && (
                <section className="card stack">
                  <h2>Configuración inicial</h2>
                  {user.setup && (
                    <p>Institución, escala y administrador configurados.</p>
                  )}
                  {user.setup === "test" && (
                    <p>
                      Año académico, periodo 1 y jornada de mañana configurados.
                    </p>
                  )}
                  {user.setup === "production" && (
                    <p>Calendario académico pendiente de configuración.</p>
                  )}
                  {!s!.data.rooms?.length && (
                    <p>Todavía no se han creado salones.</p>
                  )}
                  <p>No hay planillas disponibles.</p>
                  <div className="filters">
                    {["Salones", "Docentes", "Estudiantes", "Asignaturas"].map(
                      (n) => (
                        <button key={n} onClick={() => nav(n)}>
                          {n}
                        </button>
                      ),
                    )}
                  </div>
                </section>
              )}
              {home && !teacher && items.length > 0 && (
                <>
                  <div className="split">
                    <section className="card stack">
                      <h2>Avance de calificaciones por salón</h2>
                      {rooms.map((label) => {
                        const all = items
                            .filter((x) => x.label === label)
                            .map(stats),
                          n = all.reduce((v, a) => v + a.expected, 0),
                          p =
                            percent(
                              all.reduce((v, a) => v + a.done, 0),
                              n,
                            ) ?? 0;
                        return (
                          <div className="row" key={label}>
                            <b>{label}</b>
                            <progress value={p} max="100" />
                            {n ? p + " %" : "—"}
                          </div>
                        );
                      })}
                    </section>
                    <section className="card stack">
                      <h2>Alertas</h2>
                      <p className="flex gap-3">
                        <TriangleAlert color="#e58b00" />
                        {items.filter((x) => !stats(x).complete).length}{" "}
                        planillas incompletas
                      </p>
                      <p className="flex gap-3">
                        <ClipboardCheck color="#e58b00" />
                        {items.filter((x) => !x.activities.length).length} sin
                        configurar
                      </p>
                      {items.some((x) => stats(x).partial) && (
                        <p>{items.filter((x) => stats(x).partial).length} con configuración parcial</p>
                      )}
                    </section>
                  </div>
                  <section className="card stack">
                    <h2>Accesos rápidos</h2>
                    <div className="grid md:grid-cols-2 gap-3">
                      {menu.slice(1).map(([Icon, n]: any) => (
                        <button
                          className="shortcut"
                          key={n}
                          onClick={() => nav(n)}
                        >
                          <Icon />
                          {n}
                          <ArrowRight />
                        </button>
                      ))}
                    </div>
                  </section>
                </>
              )}
              {teacher && (home || page === "Mis asignaturas") && (
                <>
                  <div className="row">
                    <h2>Mis asignaturas</h2>
                    <LayoutGrid color="#125bfa" />
                  </div>
                  <div className="grid md:grid-cols-2 gap-5">
                    {subjects.map((name) => {
                      const group = items.filter((x) => x.subject === name),
                        progress = group.map(stats),
                        left = progress.reduce((a, x) => a + x.left, 0),
                        complete = progress.every((x) => x.complete),
                        count = progress.filter((x) => x.complete).length,
                        pct = percent(
                          progress.reduce((n, x) => n + x.done, 0),
                          progress.reduce((n, x) => n + x.expected, 0),
                        );
                      return (
                        <button
                          key={name}
                          className={
                            "card subject " +
                            (complete
                              ? "complete"
                              : pct === null
                                ? "inactive"
                                : "")
                          }
                          onClick={() => nav("Mis planillas", name)}
                        >
                          <div className="row">
                            <h2>{name}</h2>
                            <ChevronRight />
                          </div>
                          <span>
                            <School />
                            {new Set(group.map((x) => x.room)).size} salones
                          </span>
                          <span>
                            <Users />
                            {group.reduce(
                              (a, x) => a + x.students.length,
                              0,
                            )}{" "}
                            estudiantes
                          </span>
                          <span>
                            <Check />
                            {count} de {group.length} planillas completas
                          </span>
                          <span>
                            <Clock3 />
                            {left} pendientes
                          </span>
                          <Progress
                            status={
                              complete
                                ? "Completa"
                                : progress.some((x) => x.partial)
                                  ? "Configuración parcial"
                                  : pct === null
                                  ? progress.some((x) => !x.configured)
                                    ? "Sin configurar"
                                    : "Sin estudiantes"
                                  : "En progreso"
                            }
                            pct={pct}
                          />
                        </button>
                      );
                    })}
                  </div>
                </>
              )}
              {home && teacher && items.length > 0 && (
                <>
                  <h2>Continuar trabajando</h2>
                  <div className="card">
                    {button(
                      items.find((x) => x.id === localStorage.lastBook) ||
                        items[0],
                    )}
                  </div>
                </>
              )}
              {page === "Mis planillas" && (
                <>
                  <select
                    aria-label="Asignatura"
                    onChange={(e) => setFilter(e.target.value)}
                    value={filter}
                  >
                    <option value="">Todas las asignaturas</option>
                    {subjects.map((n) => (
                      <option key={n}>{n}</option>
                    ))}
                  </select>
                  <div className="card">
                    {items
                      .filter((x) => !filter || x.subject === filter)
                      .map(button)}
                  </div>
                </>
              )}
              {!teacher &&
                ["Estudiantes", "Docentes", "Asignaturas", "Salones"].includes(
                  page,
                ) && <Academic key={page + section} page={page} setDirty={setDirty} />}
            </>
          )}
          {!teacher && (page === "Calificaciones" || b) && (
            <div hidden={!!b}>
              <div className="stack">
                {!s!.data.rooms?.length ? (
                  <p className="card">No hay planillas disponibles.</p>
                ) : (
                  <AdminGrades
                    rows={s!.data.rooms ?? []}
                    books={books}
                    open={nav}
                  />
                )}
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
function App() {
  const { state, error, activation, busy, online } = useSyncExternalStore(
    subscribe,
    snapshot,
  );
  return (
    <>
      {activation ? (
        <main className="login">
          <form
            className="card"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              if (f.get("password") !== f.get("repeat"))
                return warn("Las contraseñas no coinciden.");
              run(() => activate(String(f.get("password"))));
            }}
          >
            <Logo />
            <h1>Cambia tu contraseña</h1>
            <PasswordFields />
            <button disabled={busy || !online} className="primary">
              Activar cuenta
            </button>
            <button type="button" disabled={busy} onClick={() => run(logout)}>
              Cancelar
            </button>
          </form>
        </main>
      ) : state ? (
        <Workspace />
      ) : (
        <Login />
      )}
      {error && (
        <button role="alert" className="error" onClick={() => warn("")}>
          {error} ×
        </button>
      )}
    </>
  );
}
if (localStorage.theme === "dark")
  document.documentElement.classList.add("dark");
const globalPage = location.pathname.replace(/\/$/, "") === "/superadmin";
if (!globalPage) start();
createRoot(document.getElementById("root")!).render(
  globalPage ? <GlobalPanel logo={<Logo />} /> : <App />,
);
