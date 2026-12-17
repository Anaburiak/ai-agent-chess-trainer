const studyApi = "/api/study";

async function api(path, options) {
  const response = await fetch(studyApi + path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(
      typeof data.detail === "string" ? data.detail : "Запрос не выполнен.",
    );
  }
  return data;
}

function post(body) {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

function textElement(tag, text, className = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  element.className = className;
  return element;
}

function button(label, action, handleError) {
  const control = textElement("button", label);
  control.type = "button";
  control.onclick = async () => {
    control.disabled = true;
    try {
      await action();
    } catch (error) {
      handleError(error);
    } finally {
      control.disabled = false;
    }
  };
  return control;
}

function sourceUrl(value) {
  try {
    const url = new URL(value, location.origin);
    if (
      url.origin === location.origin &&
      url.pathname.startsWith("/api/study/page/")
    )
      return url.href;
    if (url.protocol === "https:" && !url.username && !url.password)
      return url.href;
  } catch {
    // Invalid source links are omitted.
  }
  return null;
}

function turnView(turn) {
  const block = document.createElement("article");
  block.append(
    textElement("p", turn.question, "user"),
    textElement("p", turn.answer, "reply"),
  );
  const list = document.createElement("ul");
  list.className = "sources";
  for (const source of turn.sources ?? []) {
    const url = sourceUrl(source.url);
    if (!url) continue;
    const link = textElement("a", source.title);
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const item = document.createElement("li");
    item.append(link);
    list.append(item);
  }
  if (list.childElementCount) block.append(list);
  return block;
}

function mountStudyDesk(desk) {
  const find = (selector) => desk.querySelector(selector);
  const dialogs = find("#studyDialogs");
  const log = find("#studyLog");
  const facts = find("#studyFacts");
  const pending = find("#studyPending");
  const errorLine = find("#studyDeskError");
  const field = find("#studyQuestion");
  const form = find("#studyAsk");
  const send = form.querySelector('button[type="submit"]');
  const currentTitle = find("#studyActiveTitle");
  const actions = find("#studyDialogActions");
  const rename = find("#studyRenameDialog");
  const remove = find("#studyDeleteDialog");
  const renameForm = find("#studyRenameForm");
  const titleField = find("#studyDialogTitleInput");
  const saveTitle = renameForm.querySelector('button[type="submit"]');
  let currentId = "";
  let listVersion = 0;

  const showError = (error) => {
    errorLine.textContent = error instanceof Error ? error.message : "Ошибка.";
  };

  function showEmpty() {
    log.replaceChildren(
      textElement(
        "p",
        "Начни с вопроса о дебюте, тактике или эндшпиле.",
        "study-empty",
      ),
    );
  }

  function selectDialog(id, title = "") {
    if (id !== currentId) renameForm.hidden = true;
    currentId = id;
    currentTitle.textContent = title;
    currentTitle.hidden = !title;
    actions.hidden = !title;
    for (const control of dialogs.querySelectorAll("button")) {
      if (control.dataset.dialogId === id)
        control.setAttribute("aria-current", "true");
      else control.removeAttribute("aria-current");
    }
  }

  async function openDialog(id) {
    selectDialog(id);
    errorLine.textContent = "";
    const dialog = await api("/dialogs/" + id);
    if (currentId !== id) return;
    selectDialog(id, dialog.title);
    if (dialog.messages.length)
      log.replaceChildren(...dialog.messages.map(turnView));
    else showEmpty();
    log.scrollTop = log.scrollHeight;
  }

  async function refreshMemory() {
    await refreshLists();
    document.dispatchEvent(new Event("study-memory-changed"));
  }

  function factView(fact) {
    const item = document.createElement("li");
    const input = document.createElement("input");
    input.type = "text";
    input.maxLength = 500;
    input.value = fact.text;
    input.setAttribute("aria-label", "Запись в памяти");
    const route = "/memory/" + encodeURIComponent(fact.id);
    const actions = document.createElement("div");
    actions.className = "row";
    actions.append(
      button(
        "Сохранить",
        async () => {
          if (!confirm("Сохранить изменения в памяти?")) return;
          await api(route, post({ text: input.value, confirmed: true }));
          await refreshMemory();
        },
        showError,
      ),
      button(
        "Удалить",
        async () => {
          if (!confirm(`Удалить из памяти «${fact.text}»?`)) return;
          await api(route + "?confirmed=true", { method: "DELETE" });
          await refreshMemory();
        },
        showError,
      ),
    );
    item.append(input, actions);
    return item;
  }

  function pendingView(action) {
    const item = document.createElement("li");
    const title =
      action.kind === "forget_all"
        ? "Удалить всю память?"
        : "Запомнить «" + action.text + "»?";
    const controls = document.createElement("div");
    controls.className = "row";
    for (const [label, accept] of [
      ["Разрешить", true],
      ["Отклонить", false],
    ]) {
      controls.append(
        button(
          label,
          async () => {
            await api(
              "/actions/" + encodeURIComponent(action.id),
              post({ accept }),
            );
            await refreshMemory();
          },
          showError,
        ),
      );
    }
    item.append(textElement("p", title), controls);
    return item;
  }

  async function refreshLists() {
    const version = ++listVersion;
    const [history, memory] = await Promise.all([
      api("/dialogs"),
      api("/memory"),
    ]);
    if (version !== listVersion) return;
    dialogs.replaceChildren(
      ...history.dialogs.map((dialog) => {
        const item = document.createElement("li");
        const control = button(
          dialog.title,
          () => openDialog(dialog.id),
          showError,
        );
        control.dataset.dialogId = dialog.id;
        item.append(control);
        return item;
      }),
    );
    const selected = history.dialogs.find((dialog) => dialog.id === currentId);
    if (selected) selectDialog(selected.id, selected.title);
    else if (currentId) {
      selectDialog("");
      showEmpty();
    }
    facts.replaceChildren(...memory.facts.map(factView));
    pending.replaceChildren(...memory.pending.map(pendingView));
    find("#studyMemoryEmpty").hidden = Boolean(memory.facts.length);
    find("#studyPendingSection").hidden = !memory.pending.length;
  }

  async function createDialog() {
    const dialog = await api("/dialogs", { method: "POST" });
    selectDialog(dialog.id, dialog.title);
    showEmpty();
    return dialog.id;
  }

  const newDialog = find("#studyNewDialog");
  newDialog.onclick = async () => {
    newDialog.disabled = true;
    try {
      await createDialog();
      errorLine.textContent = "";
      await refreshLists();
      field.focus();
    } catch (error) {
      showError(error);
    } finally {
      newDialog.disabled = false;
    }
  };

  rename.onclick = () => {
    titleField.value = currentTitle.textContent;
    renameForm.hidden = false;
    titleField.focus();
    titleField.select();
  };

  function closeRename() {
    renameForm.hidden = true;
    rename.focus();
  }

  find("#studyCancelRename").onclick = closeRename;
  renameForm.onsubmit = async (event) => {
    event.preventDefault();
    const id = currentId;
    const title = titleField.value.trim();
    if (!id || !title || saveTitle.disabled) return;
    saveTitle.disabled = true;
    errorLine.textContent = "";
    try {
      const updated = await api("/dialogs/" + id, {
        ...post({ title }),
        method: "PATCH",
      });
      if (currentId === id) {
        selectDialog(id, updated.title);
        closeRename();
      }
      await refreshLists();
    } catch (error) {
      showError(error);
    } finally {
      saveTitle.disabled = false;
    }
  };

  remove.onclick = async () => {
    const id = currentId;
    if (!id || !confirm(`Удалить диалог «${currentTitle.textContent}»?`))
      return;
    remove.disabled = true;
    errorLine.textContent = "";
    try {
      await api("/dialogs/" + id + "?confirmed=true", { method: "DELETE" });
      if (currentId === id) {
        selectDialog("");
        showEmpty();
        newDialog.focus();
      }
      await refreshLists();
    } catch (error) {
      showError(error);
    } finally {
      remove.disabled = send.disabled;
    }
  };

  form.onsubmit = async (event) => {
    event.preventDefault();
    const question = field.value.trim();
    if (!question || send.disabled) return;
    send.disabled = true;
    newDialog.disabled = true;
    remove.disabled = true;
    send.textContent = "Рок отвечает…";
    errorLine.textContent = "";
    try {
      const id = currentId || (await createDialog());
      await api("/dialogs/" + id + "/ask", post({ question }));
      if (field.value.trim() === question) field.value = "";
      if (currentId === id) await openDialog(id);
      await refreshMemory();
    } catch (error) {
      showError(error);
    } finally {
      send.disabled = false;
      newDialog.disabled = false;
      remove.disabled = false;
      send.textContent = "Спросить";
    }
  };

  showEmpty();
  api("/corpus")
    .then((corpus) => {
      find("#studyCorpusStat").textContent =
        `${corpus.document_count} документов · ${corpus.page_count} страниц`;
    })
    .catch(showError);
  return () => refreshLists().catch(showError);
}

const standalone = document.querySelector(".study-desk");
if (standalone) {
  void mountStudyDesk(standalone)();
} else {
  const board = document.querySelector("#gameWorkspace");
  const workspace = document.querySelector("#studyWorkspace");
  const boardLink = document.querySelector("[data-workspace-board]");
  const studyLink = document.querySelector("[data-workspace-study]");
  let loadingDesk;

  async function openDesk() {
    const response = await fetch("/study.html");
    if (!response.ok) throw new Error("Не удалось открыть учебный стол.");
    const page = new DOMParser().parseFromString(
      await response.text(),
      "text/html",
    );
    const desk = page.querySelector(".study-desk");
    if (!desk) throw new Error("Не удалось открыть учебный стол.");
    desk.querySelector(".study-back").href = "#game";
    workspace.replaceChildren(desk);
    return mountStudyDesk(desk);
  }

  async function showWorkspace() {
    const studying = location.hash === "#studyDesk";
    const wasOpen = !workspace.hidden;
    board.hidden = studying;
    workspace.hidden = !studying;
    (studying ? boardLink : studyLink).removeAttribute("aria-current");
    (studying ? studyLink : boardLink).setAttribute("aria-current", "page");
    if (!studying) {
      if (location.hash === "#game") window.scrollTo(0, 0);
      else if (wasOpen)
        document.getElementById(location.hash.slice(1))?.scrollIntoView();
      return;
    }
    try {
      if (!loadingDesk) {
        workspace.replaceChildren(
          textElement("p", "Загружаем учебный стол…", "study-desk"),
        );
        loadingDesk = openDesk();
      }
      const refresh = await loadingDesk;
      if (workspace.hidden) return;
      workspace.querySelector("h1").focus({ preventScroll: true });
      window.scrollTo(0, 0);
      await refresh();
    } catch {
      loadingDesk = undefined;
      const fallback = textElement("a", "Открыть учебный стол");
      fallback.href = "/study.html";
      workspace.replaceChildren(fallback);
    }
  }

  window.addEventListener("hashchange", showWorkspace);
  void showWorkspace();
}
