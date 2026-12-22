const el = id => document.getElementById(id);
const put = (id, value) => { el(id).textContent = value ?? "—"; };
const number = value => value == null ? "—" : value.toLocaleString("pt-BR");
const duration = value => value == null ? "—" : number(value) + " s";
const messages = {
  missing_url: "Endereço não configurado", missing_token: "Credencial de leitura ausente",
  invalid: "Resposta incompatível", unreachable: "Sem resposta", offline: "Sem conexão com a central"
};
const states = {done: "Concluído", error: "Erro", processing: "Em processamento", cancelled: "Cancelado"};

function source(id, entry) {
  const time = entry.checked ? " · " + new Date(entry.checked).toLocaleTimeString("pt-BR") : "";
  const ok = entry.state === "ok";
  const message = ok ? (["core", "toolbox"].includes(id) ? "Disponível" : "Atualizado")
    : (messages[entry.state] ?? "Falha HTTP " + entry.code);
  put(id, message + time);
  el(id).className = ok ? "ok" : "bad";
}

function render(data) {
  for (const id of ["core", "toolbox", "stats", "history"]) source(id, data[id]);
  const core = data.core.data;
  put("model", core ? [core.model ?? "Modelo", core.reachable ? "Acessível" : "Sem resposta",
    core.commit?.slice(0, 8)].filter(Boolean).join(" · ") : "");
  put("version", data.toolbox.data?.version ? "Versão " + data.toolbox.data.version : "");
  put("queue", number(core?.queue));
  const stats = data.stats.data;
  for (const id of ["total", "done", "errors"]) put(id, number(stats?.[id]));
  put("mean", duration(stats?.mean));
  el("gap").hidden = !data.possible_gap;
  const jobs = data.history.data ?? [];
  el("empty").hidden = jobs.length > 0;
  put("empty", data.history.data ? "Nenhuma conversão registrada." : "Histórico indisponível.");
  const rows = jobs.map(job => {
    const row = document.createElement("tr");
    for (const value of [job.id.slice(0, 10), job.extension, states[job.state], job.pipeline, duration(job.seconds)]) {
      row.insertCell().textContent = value || "—";
    }
    row.cells[2].className = job.state;
    return row;
  });
  document.querySelector("tbody").replaceChildren(...rows);
  put("notice", data.core.state === "missing_url" && data.toolbox.state === "missing_url"
    ? "Configure os endereços do Core e da Toolbox na central para iniciar a leitura."
    : data.core.state === "offline" ? messages.offline : "");
}

let timer, paused = false, loading = false;
async function refresh() {
  clearTimeout(timer);
  if (paused || document.hidden || loading) return;
  loading = true;
  try {
    const response = await fetch("/api/snapshot", {cache: "no-store"});
    if (!response.ok) throw new Error();
    render(await response.json());
  } catch {
    const offline = {state: "offline"};
    render({core: offline, toolbox: offline, stats: offline, history: offline});
  } finally {
    loading = false;
    if (!paused && !document.hidden) timer = setTimeout(refresh, 30000);
  }
}

el("pause").onclick = () => {
  paused = !paused;
  put("pause", paused ? "Retomar atualizações" : "Pausar atualizações");
  refresh();
};
document.addEventListener("visibilitychange", refresh);
refresh();
