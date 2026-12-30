import Dexie from "dexie";
import { Data, Edit } from "./domain";
export class Failure extends Error {
  constructor(
    public status: number,
    msg: string,
  ) {
    super(msg);
  }
}
export async function api<T = any>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const r = await fetch("/api/v1/" + path, {
    method,
    headers: { "content-type": "application/json", "X-Planapp": "1" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(32000),
  });
  const obj = r.status === 204 ? null : await r.json();
  if (!r.ok)
    throw new Failure(
      r.status,
      typeof obj?.detail === "string"
        ? obj.detail
        : "Verifica los datos ingresados.",
    );
  return obj;
}
const db = new Dexie("planapp-v1");
db.version(1).stores({ data: "", session: "" });
type Session = { id: string; key: CryptoKey; until: number };
export type State = { data: Data; queue: Edit[]; last?: string };
let session: Session | undefined;
export const trusted = () => Boolean(session);
export const valid = () => session && session.until > Date.now();
export const stored = async (id: string) =>
  Boolean(await db.table("data").get(id));
export async function lock() {
  session = undefined;
  await db.table("session").clear();
}
export async function authorize(id: string) {
  let device = localStorage.getItem("device");
  if (!device) {
    device = crypto.randomUUID();
    localStorage.setItem("device", device);
  }
  const raw = await api<string>("auth/device-key?device=" + device);
  const key = await crypto.subtle.importKey(
    "raw",
    Uint8Array.from(atob(raw), (x) => x.charCodeAt(0)),
    "AES-GCM",
    false,
    ["encrypt", "decrypt"],
  );
  session = { id, key, until: Date.now() + 7 * 86400000 };
  await db.table("session").put(session, "active");
}
export async function restore(): Promise<State | undefined> {
  session = await db.table("session").get("active");
  if (!session || !valid()) {
    await lock();
    return;
  }
  const item = await db.table("data").get(session.id);
  if (!item) return;
  const raw = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: item.iv },
    session.key,
    item.cipher,
  );
  return JSON.parse(new TextDecoder().decode(raw));
}
export async function save(state: State) {
  if (!session) return;
  if (!valid()) throw Error("Vuelve a ingresar en línea.");
  const snap = {
    ...state,
    data: {
      ...state.data,
      books: state.data.books.filter(
        (b) => b.editable && Date.parse(b.cutoff) > Date.now(),
      ),
    },
  };
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const cipher = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    session.key,
    new TextEncoder().encode(JSON.stringify(snap)),
  );
  await db.table("data").put({ iv, cipher }, session.id);
}
