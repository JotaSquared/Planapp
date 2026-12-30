import { useState, useRef, useEffect, ReactNode, FormEvent } from "react";
import {
  House,
  School,
  LogOut,
  Moon,
  Sun,
  Plus,
  ChevronRight,
  Copy,
  FlaskConical,
  Building2,
  ArrowLeft,
  Search,
} from "lucide-react";
import { api, Failure, lock } from "./edge";

type SchoolRow = {
  id: string;
  name: string;
  code: string;
  kind: "test" | "production";
  admins: number;
};
type Admin = {
  id: string;
  name: string;
  login: string;
  active: boolean;
  temporary_until?: string;
};
type Detail = {
  id: string;
  name: string;
  code: string;
  logo?: string;
  accounts: Admin[];
  minimum: number;
  maximum: number;
  basic: number;
  high: number;
  superior: number;
};
type Delivery = {
  org: string;
  name: string;
  code: string;
  login: string;
  temporary: string;
};
const labels = { test: "Pruebas", production: "Producción" };
const directory = "global/institutions";
const initial = {
  minimum: "0,00",
  maximum: "5,00",
  basic: "3,00",
  high: "4,00",
  superior: "4,50",
};
const fields = {
  minimum: "Nota mínima",
  maximum: "Nota máxima",
  basic: "Básico",
  high: "Alto",
  superior: "Superior",
};
const levels = ["Bajo", "Básico", "Alto", "Superior"];
const format = (c: number) => (c / 100).toFixed(2).replace(".", ",");
const pending = "planapp.global.operation";

export function PasswordFields() {
  return (
    <>
      <p>
        Usa entre 8 y 128 caracteres. Puedes incluir espacios y pegar tu
        contraseña. Evita claves comunes o comprometidas.
      </p>
      <label>
        Nueva contraseña
        <input
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={8}
          maxLength={128}
          required
        />
      </label>
      <label>
        Repite la contraseña
        <input
          name="repeat"
          type="password"
          autoComplete="new-password"
          required
        />
      </label>
    </>
  );
}

function Scale({ demo }: { demo: boolean }) {
  const [values, set] = useState(
    demo
      ? initial
      : { minimum: "", maximum: "", basic: "", high: "", superior: "" },
  );
  const points = ([...Object.keys(initial)] as (keyof typeof initial)[]).map(
    (k) => values[k],
  );
  const [lo, hi, b, h, s] = points.map((v) =>
    /^\d{1,8}([.,]\d{1,2})?$/.test(v.trim())
      ? Math.round(Number(v.replace(",", ".")) * 100)
      : NaN,
  );
  const valid = lo < b && b < h && h < s && s <= hi;
  return (
    <section className="card stack">
      <h2>Escala académica</h2>
      <p>
        El inicio de Básico determina la aprobación. Usa hasta dos decimales.
      </p>
      <div className="grid sm:grid-cols-2 lg:grid-cols-5 gap-3">
        {(Object.keys(initial) as (keyof typeof initial)[]).map((k) => (
          <label key={k}>
            {fields[k]}
            <input
              name={k}
              required
              inputMode="decimal"
              value={values[k]}
              onChange={(e) => set({ ...values, [k]: e.target.value })}
            />
          </label>
        ))}
      </div>
      <div
        aria-live="polite"
        className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3"
      >
        {valid ? (
          [lo, b, h, s].map((v, i) => (
            <div key={i} className="line">
              <b>{levels[i]}</b>
              <p>
                {format(v)} – {format([b - 1, h - 1, s - 1, hi][i])}
              </p>
            </div>
          ))
        ) : (
          <p className="col-span-full notice">
            Revisa el orden, los límites y los decimales de la escala.
          </p>
        )}
      </div>
    </section>
  );
}
function Person({ first }: { first: boolean }) {
  return (
    <section className="card stack">
      <h2>Administrador {first ? "principal" : "adicional"}</h2>
      <div className="grid md:grid-cols-3 gap-4">
        <label>
          Nombres
          <input name="given_names" required maxLength={100} />
        </label>
        <label>
          Apellidos
          <input name="surnames" required maxLength={100} />
        </label>
        <label>
          Usuario
          <input
            name="login"
            required
            pattern="[a-zA-Z0-9._\-]{1,64}"
            title="Letras sin tildes, números, punto, guion o guion bajo"
          />
        </label>
      </div>
      <p>
        Al confirmar recibirás una clave temporal de 16 caracteres válida por
        siete días.
      </p>
    </section>
  );
}
function readLogo(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(Error("No se pudo leer el logo."));
    reader.readAsDataURL(file);
  });
}
const actions = {
  reset: "Restablecer contraseña",
  disable: "Desactivar",
  enable: "Reactivar",
};
type Task = { path: string; title: string; person?: Admin };
const token = new URLSearchParams(location.hash.slice(1)).get("recovery");
if (token) history.replaceState(null, "", location.pathname);

export function GlobalPanel({ logo }: { logo: ReactNode }) {
  const [list, update] = useState<SchoolRow[]>();
  const [detail, select] = useState<Detail>();
  const [task, edit] = useState<Task>();
  const [delivery, show] = useState<Delivery>();
  const [home, start] = useState(true);
  const [search, query] = useState("");
  const [kind, filter] = useState("");
  const [demo, preset] = useState(true);
  const [busy, wait] = useState(false);
  const [message, tell] = useState("");
  const [mode, change] = useState(token ? "reset" : "login");
  const [dark, theme] = useState(
    document.documentElement.classList.contains("dark"),
  );
  const working = useRef(false);
  const online = useRef(navigator.onLine);
  function clear() {
    update(undefined);
    select(undefined);
    show(undefined);
    edit(undefined);
    start(true);
    query("");
    filter("");
  }
  function navigate(isHome: boolean) {
    start(isHome);
    edit(undefined);
    show(undefined);
    select(undefined);
    tell("");
  }
  async function run(work: () => Promise<void>) {
    if (working.current) return;
    working.current = true;
    wait(true);
    tell("");
    try {
      if (!navigator.onLine) throw new TypeError();
      await work();
    } catch (e) {
      if (e instanceof Failure && (e.status === 401 || e.status === 403))
        clear();
      tell(
        e instanceof TypeError
          ? "Se requiere conexión. Vuelve a consultar antes de reintentar."
          : (e as Error).message,
      );
    } finally {
      working.current = false;
      wait(false);
    }
  }
  async function open(id: string) {
    const data = await api<Detail>(directory + "/" + id);
    if (online.current) {
      select(data);
      start(false);
      edit(undefined);
    }
  }
  async function load() {
    const rows = await api<SchoolRow[]>(directory);
    if (online.current) update(rows);
  }
  async function reconcile() {
    const id = sessionStorage.getItem(pending);
    if (!id) return false;
    const { confirmed } = await api("global/operations/" + id);
    if (!confirmed) return false;
    sessionStorage.removeItem(pending);
    await load();
    await open(confirmed.org);
    tell(
      "Operación confirmada por el servidor. Si no recibiste la clave temporal, restablécela desde el detalle.",
    );
    return true;
  }
  async function resume() {
    try {
      await load();
      await reconcile();
    } catch (e) {
      if (!(e instanceof Failure && [401, 403].includes(e.status))) throw e;
    }
  }
  useEffect(() => {
    function offline() {
      online.current = false;
      clear();
      tell("Se requiere conexión para gestionar instituciones.");
    }
    function reconnect() {
      online.current = true;
      run(resume);
    }
    window.addEventListener("offline", offline);
    window.addEventListener("online", reconnect);
    if (!token) run(resume);
    return () => {
      window.removeEventListener("offline", offline);
      window.removeEventListener("online", reconnect);
    };
  }, []);
  function access(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget));
    run(async () => {
      if (mode === "login") {
        await api("global/login", "POST", data);
        await lock();
        await load();
        await reconcile();
      } else if (mode === "forgot") {
        const result = await api("global/recovery", "POST", data);
        change("login");
        tell(result.detail);
      } else {
        if (data.password !== data.repeat)
          throw Error("Las contraseñas no coinciden.");
        await api("global/recovery/finish", "POST", {
          password: data.password,
          token,
        });
        change("login");
        tell("Contraseña actualizada. Inicia sesión.");
      }
    });
  }
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    form.querySelector<HTMLInputElement>("[name=password]")!.value = "";
    run(async () => {
      if (!task || (await reconcile())) return;
      if (data.logo instanceof File) {
        if (data.logo.size > 262144) throw Error("El logo supera 256 KiB.");
        if (data.logo.size) data.logo = await readLogo(data.logo);
        else delete data.logo;
      }
      if (!confirm("¿Confirmas la operación «" + task.title + "»?")) return;
      const operation = sessionStorage.getItem(pending) || crypto.randomUUID();
      sessionStorage.setItem(pending, operation);
      let result: Delivery;
      try {
        result = await api(task.path, "POST", { ...data, operation });
      } catch (e) {
        if (e instanceof Failure && e.status < 500)
          sessionStorage.removeItem(pending);
        else if (navigator.onLine && (await reconcile())) return;
        throw e;
      }
      sessionStorage.removeItem(pending);
      if (!online.current) return;
      edit(undefined);
      select(undefined);
      start(false);
      if (result.temporary) show(result);
      await load();
      if (!result.temporary) await open(result.org);
    });
  }
  const notice = message && (
    <p role="alert" className="notice">
      {message}
    </p>
  );
  if (!list)
    return (
      <main className="login">
        <form key={mode} className="card" onSubmit={access}>
          {logo}
          <h1>{mode === "login" ? "Superusuario" : "Recuperar acceso"}</h1>
          {mode === "reset" ? (
            <PasswordFields />
          ) : (
            <label>
              Correo electrónico
              <input
                required
                type="email"
                name="email"
                autoComplete="username"
              />
            </label>
          )}
          {mode === "login" && (
            <label>
              Contraseña
              <input
                required
                type="password"
                name="password"
                autoComplete="current-password"
                maxLength={128}
              />
            </label>
          )}
          {notice}
          <button className="primary" disabled={busy}>
            {mode === "login"
              ? "Ingresar"
              : mode === "reset"
                ? "Guardar contraseña"
                : "Solicitar enlace"}
          </button>
          <button
            type="button"
            className="plain"
            onClick={() => {
              change(mode === "login" ? "forgot" : "login");
              tell("");
            }}
          >
            {mode === "login" ? "Olvidé mi contraseña" : "Volver al ingreso"}
          </button>
        </form>
      </main>
    );
  const tests = list.filter((x) => x.kind === "test").length;
  const filtered = list.filter(
    (x) =>
      (!kind || x.kind === kind) &&
      (x.name + " " + x.code)
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  const adminPath = directory + "/" + detail?.id + "/admins";
  const creating = task?.path === directory;
  const copy =
    delivery &&
    [
      delivery.name,
      "Código institucional · " + delivery.code,
      "Usuario · " + delivery.login,
      "Contraseña temporal · " + delivery.temporary,
    ].join("\n");
  return (
    <div className="shell platform">
      <aside>
        <div className="row">{logo}</div>
        <button
          disabled={busy}
          title="Inicio"
          className={home && !task ? "selected" : ""}
          onClick={() => navigate(true)}
        >
          <House />
          <span>Inicio</span>
        </button>
        <button
          disabled={busy}
          title="Instituciones"
          className={!home || task ? "selected" : ""}
          onClick={() =>
            run(async () => {
              navigate(false);
              await load();
              await reconcile();
            })
          }
        >
          <School />
          <span>Instituciones</span>
        </button>
        <button
          disabled={busy}
          title="Cerrar sesión"
          onClick={() =>
            run(async () => {
              await api("global/logout", "POST");
              clear();
            })
          }
        >
          <LogOut />
          <span>Cerrar sesión</span>
        </button>
      </aside>
      <div className="content">
        <header>
          <b>Gestión institucional</b>
          <div className="flex items-center gap-3">
            <button
              className="plain"
              aria-label="Cambiar tema"
              onClick={() => {
                theme(!dark);
                localStorage.theme = dark ? "light" : "dark";
                document.documentElement.classList.toggle("dark");
              }}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
            <span className="pill role admin">Superusuario</span>
          </div>
        </header>
        <main className="stack" aria-busy={busy}>
          {notice}
          {delivery ? (
            <section className="card stack">
              <h1>Credenciales de acceso</h1>
              <p>
                Entrega confidencial. Copia estos datos ahora y compártelos
                únicamente con el titular por un canal seguro. La clave caduca
                en siete días y no volverá a mostrarse.
              </p>
              <dl className="stack">
                {[
                  ["Institución", delivery.name],
                  ["Código institucional", delivery.code],
                  ["Usuario", delivery.login],
                  ["Contraseña temporal", delivery.temporary],
                ].map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>
                      <b>{value}</b>
                    </dd>
                  </div>
                ))}
              </dl>
              <div className="row">
                <button
                  className="primary"
                  onClick={() =>
                    run(async () => {
                      await navigator.clipboard.writeText(copy!);
                      tell(
                        "Credenciales copiadas. Limpia el portapapeles tras la entrega.",
                      );
                    })
                  }
                >
                  <Copy />
                  Copiar credenciales
                </button>
                <button
                  onClick={() => {
                    show(undefined);
                    run(() => open(delivery.org));
                  }}
                >
                  Cerrar entrega
                </button>
              </div>
            </section>
          ) : task ? (
            <form className="stack" autoComplete="off" onSubmit={save}>
              <h1>{task.title}</h1>
              {creating ? (
                <>
                  <section className="card stack">
                    <h2>Información institucional</h2>
                    <div className="grid md:grid-cols-2 gap-4">
                      <label>
                        Nombre de la institución
                        <input name="name" required maxLength={160} />
                      </label>
                      <label>
                        Clasificación
                        <select
                          className="block w-full mt-2"
                          name="kind"
                          value={demo ? "test" : "production"}
                          onChange={(e) => preset(e.target.value === "test")}
                        >
                          <option value="test">Pruebas</option>
                          <option value="production">Producción</option>
                        </select>
                      </label>
                    </div>
                    <p>
                      El código se genera al crear la institución. Solo las
                      instituciones de pruebas reciben un calendario automático.
                    </p>
                    <label>
                      Logo opcional · PNG o JPEG de hasta 256 KiB y 1024 × 1024
                      px
                      <input
                        name="logo"
                        type="file"
                        accept="image/png,image/jpeg"
                      />
                    </label>
                  </section>
                  <Scale key={String(demo)} demo={demo} />
                </>
              ) : (
                <h2>
                  {detail?.name} · {detail?.code}
                </h2>
              )}
              {task.person ? (
                <p>
                  {task.person.name} · {task.person.login}
                </p>
              ) : (
                <Person first={creating} />
              )}
              <section className="card stack">
                <label>
                  Confirma con tu contraseña de superusuario
                  <input
                    name="password"
                    required
                    type="password"
                    maxLength={128}
                    autoComplete="off"
                  />
                </label>
                <div className="row">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      edit(undefined);
                      tell("");
                    }}
                  >
                    Cancelar
                  </button>
                  <button className="primary" disabled={busy}>
                    Confirmar
                  </button>
                </div>
                {message && <p>{message}</p>}
              </section>
            </form>
          ) : detail ? (
            <>
              <div>
                <button onClick={() => navigate(false)}>
                  <ArrowLeft />
                  Instituciones
                </button>
              </div>
              <section className="card stack">
                {detail.logo && (
                  <img
                    className="w-16"
                    alt="Logo institucional"
                    src={detail.logo}
                  />
                )}
                <h1>{detail.name}</h1>
                <b>
                  {detail.code} ·{" "}
                  {labels[list.find((x) => x.id === detail.id)!.kind]}
                </b>
                {detail.basic != null && (
                  <p>
                    Escala inicial · {detail.minimum} a {detail.maximum} ·
                    Básico {detail.basic} · Alto {detail.high} · Superior{" "}
                    {detail.superior}
                  </p>
                )}
              </section>
              <div className="row">
                <h2>Administradores</h2>
                <button
                  className="primary"
                  onClick={() =>
                    edit({ path: adminPath, title: "Crear administrador" })
                  }
                >
                  <Plus />
                  Crear administrador
                </button>
              </div>
              {detail.accounts.map((a) => (
                <article className="card row" key={a.id}>
                  <div>
                    <b>{a.name}</b>
                    <p>
                      {a.login} · {a.active ? "Activo" : "Inactivo"}
                    </p>
                    {a.temporary_until && (
                      <small>
                        {Date.parse(a.temporary_until) > Date.now()
                          ? "Activación pendiente"
                          : "Clave vencida"}
                      </small>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {(["reset", a.active ? "disable" : "enable"] as const).map(
                      (action) => (
                        <button
                          key={action}
                          onClick={() =>
                            edit({
                              path: adminPath + "/" + a.id + "/" + action,
                              title: actions[action],
                              person: a,
                            })
                          }
                        >
                          {actions[action]}
                        </button>
                      ),
                    )}
                  </div>
                </article>
              ))}
            </>
          ) : (
            <>
              <div className="row">
                <h1>{home ? "Inicio" : "Instituciones"}</h1>
                <button
                  disabled={busy}
                  className="primary"
                  onClick={() =>
                    edit({ title: "Crear institución", path: directory })
                  }
                >
                  <Plus />
                  Crear institución
                </button>
              </div>
              {home ? (
                <>
                  <div className="grid md:grid-cols-3 gap-4">
                    {[School, FlaskConical, Building2].map((Icon, i) => (
                      <section className="card stack" key={i}>
                        <Icon color="var(--blue)" />
                        <div>
                          <h2>
                            {[list.length, tests, list.length - tests][i]}
                          </h2>
                          {
                            [
                              "Total de instituciones",
                              "Instituciones de pruebas",
                              "Instituciones de producción",
                            ][i]
                          }
                        </div>
                      </section>
                    ))}
                  </div>
                  <button className="shortcut" onClick={() => navigate(false)}>
                    <School />
                    Consultar instituciones
                    <ChevronRight />
                  </button>
                </>
              ) : (
                <>
                  <div className="card row">
                    <Search />
                    <input
                      className="grow"
                      aria-label="Buscar institución"
                      placeholder="Buscar por nombre o código"
                      value={search}
                      onChange={(e) => query(e.target.value)}
                    />
                    <select
                      aria-label="Clasificación"
                      value={kind}
                      onChange={(e) => filter(e.target.value)}
                    >
                      <option value="">Todas</option>
                      <option value="test">Pruebas</option>
                      <option value="production">Producción</option>
                    </select>
                  </div>
                  {!filtered.length && (
                    <p>No hay instituciones para esta selección.</p>
                  )}
                  {filtered.map((x) => (
                    <button
                      className="card row text-left"
                      key={x.id}
                      disabled={busy}
                      onClick={() => run(() => open(x.id))}
                    >
                      <div>
                        <b>{x.name}</b>
                        <p>
                          {x.code} · {labels[x.kind]}
                        </p>
                      </div>
                      <span className="flex gap-2">
                        Administradores · {x.admins}
                        <ChevronRight />
                      </span>
                    </button>
                  ))}
                </>
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
