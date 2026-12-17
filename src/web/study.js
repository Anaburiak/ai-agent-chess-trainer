const dialogsEl = document.querySelector("#dialogs");
const logEl = document.querySelector("#log");
const factsEl = document.querySelector("#facts");
const pendingEl = document.querySelector("#pending");
const errorEl = document.querySelector("#error");
let currentId = "";

async function api(url, options) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "Запрос не выполнен.";
    throw Error(detail);
  }
  return data;
}

function turnView(turn) {
  const block = document.createElement("article");
  const question = document.createElement("p");
  question.className = "user";
  question.textContent = turn.question;
  const answer = document.createElement("p");
  answer.className = "reply";
  answer.textContent = turn.answer;
  block.append(question, answer);
  if (turn.sources?.length) {
    const list = document.createElement("ul");
    list.className = "sources";
    for (const source of turn.sources) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = source.url;
      link.textContent = source.title;
      item.append(link);
      list.append(item);
    }
    block.append(list);
  }
  return block;
}

async function openDialog(id) {
  currentId = id;
  errorEl.textContent = "";
  const dialog = await api("/api/study/dialogs/" + id);
  logEl.replaceChildren();
  if (!dialog.messages.length) {
    const empty = document.createElement("p");
    empty.textContent = "Новый диалог. Спроси про дебют, тактику или эндшпиль.";
    logEl.append(empty);
  }
  for (const turn of dialog.messages) logEl.append(turnView(turn));
  await loadLists();
}

async function loadLists() {
  const [dialogData, memory, corpus] = await Promise.all([
    api("/api/study/dialogs"),
    api("/api/study/memory"),
    api("/api/study/corpus"),
  ]);
  document.querySelector("#corpusStat").textContent =
    corpus.document_count + " документов, " + corpus.page_count + " страниц";
  dialogsEl.replaceChildren();
  for (const dialog of dialogData.dialogs) {
    const item = document.createElement("li");
    const open = document.createElement("button");
    open.type = "button";
    open.textContent = dialog.title;
    open.onclick = () => openDialog(dialog.id).catch(showError);
    item.append(open);
    dialogsEl.append(item);
  }
  factsEl.replaceChildren();
  for (const fact of memory.facts) {
    const item = document.createElement("li");
    const input = document.createElement("input");
    input.type = "text";
    input.value = fact.text;
    const row = document.createElement("div");
    row.className = "row";
    const save = document.createElement("button");
    save.type = "button";
    save.textContent = "Сохранить";
    save.onclick = async () => {
      await api("/api/study/memory/" + fact.id, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: input.value, confirmed: true }),
      });
      await loadLists();
    };
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Удалить";
    remove.onclick = async () => {
      await api("/api/study/memory/" + fact.id + "?confirmed=true", { method: "DELETE" });
      await loadLists();
    };
    row.append(save, remove);
    item.append(input, row);
    factsEl.append(item);
  }
  pendingEl.replaceChildren();
  for (const item of memory.pending) {
    const row = document.createElement("li");
    const text = document.createElement("p");
    text.textContent = item.kind === "forget_all" ? "Удалить всю память?" : "Запомнить: " + item.text;
    const buttons = document.createElement("div");
    buttons.className = "row";
    for (const [label, accept] of [["Разрешить", true], ["Отклонить", false]]) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.onclick = async () => {
        await api("/api/study/actions/" + item.id, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ accept }),
        });
        await loadLists();
      };
      buttons.append(button);
    }
    row.append(text, buttons);
    pendingEl.append(row);
  }
}

function showError(error) {
  errorEl.textContent = error instanceof Error ? error.message : "Ошибка";
}

document.querySelector("#newDialog").onclick = async () => {
  const dialog = await api("/api/study/dialogs", { method: "POST" });
  await openDialog(dialog.id);
};

document.querySelector("#ask").onsubmit = async (event) => {
  event.preventDefault();
  const field = document.querySelector("#question");
  const question = field.value.trim();
  if (!question) return;
  if (!currentId) {
    const dialog = await api("/api/study/dialogs", { method: "POST" });
    currentId = dialog.id;
  }
  field.value = "";
  try {
    await api("/api/study/dialogs/" + currentId + "/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    await openDialog(currentId);
  } catch (error) {
    showError(error);
  }
};

loadLists().catch(showError);
