/* Shared viewport navigation and pagination. Financial operations stay server-owned. */
(() => {
  "use strict";

  let currentStage = null;
  let layoutControllers = [];
  let activeFetch = null;

  function makePager(label, onPage) {
    const footer = document.createElement("nav");
    footer.className = "frame-pager";
    footer.setAttribute("aria-label", label);
    const previous = document.createElement("button");
    previous.type = "button";
    previous.textContent = "‹";
    previous.setAttribute("aria-label", "Предыдущая страница");
    const status = document.createElement("span");
    status.setAttribute("aria-live", "polite");
    const next = document.createElement("button");
    next.type = "button";
    next.textContent = "›";
    next.setAttribute("aria-label", "Следующая страница");
    previous.addEventListener("click", () => onPage(-1));
    next.addEventListener("click", () => onPage(1));
    footer.append(previous, status, next);
    return {
      footer,
      update(page, total) {
        previous.disabled = page === 0;
        next.disabled = page >= total - 1;
        status.textContent = (total ? page + 1 : 0) + " / " + total;
      }
    };
  }

  function setupListPager(stage) {
    const list = stage.querySelector("#object-list");
    const search = stage.querySelector("#object-search");
    if (!list || !search) return;
    const rows = [...list.querySelectorAll(".object-row")];
    const labels = [...list.querySelectorAll(".list-group-label")];
    let page = 0;
    const controls = makePager("Страницы объектов", (change) => {
      page += change;
      render();
    });
    list.after(controls.footer);

    function render() {
      const query = search.value.trim().toLocaleLowerCase("ru");
      const matches = rows.filter((row) =>
        row.textContent.toLocaleLowerCase("ru").includes(query));
      const pageSize = Math.max(2, Math.floor(Math.max(150, list.clientHeight - 25) / 67));
      const total = Math.max(1, Math.ceil(matches.length / pageSize));
      page = Math.max(0, Math.min(total - 1, page));
      const shown = new Set(matches.slice(page * pageSize, (page + 1) * pageSize));
      rows.forEach((row) => { row.hidden = !shown.has(row); });
      labels.forEach((label) => {
        let node = label.nextElementSibling;
        let found = false;
        while (node && !node.matches(".list-group-label")) {
          if (shown.has(node)) found = true;
          node = node.nextElementSibling;
        }
        label.hidden = Boolean(query) || !found;
      });
      controls.update(page, total);
      search.setAttribute("aria-label", "Поиск: " + matches.length + " объектов");
    }

    // The original workspace filter runs at document level; reapply paging after it.
    search.addEventListener("input", () => {
      page = 0;
      queueMicrotask(render);
    });
    const selected = rows.find((row) => row.classList.contains("selected"));
    if (selected) {
      const perPage = Math.max(2, Math.floor(Math.max(150, list.clientHeight - 25) / 67));
      page = Math.floor(rows.indexOf(selected) / perPage);
    }
    layoutControllers.push(render);
    render();
  }

  function setupInspectorPager(stage) {
    const inspector = stage.querySelector(".inspector");
    if (!inspector) return;
    const blocks = [...inspector.children];
    const view = document.createElement("div");
    view.className = "inspector-view";
    let pages = [blocks];
    let page = 0;
    const controls = makePager("Страницы сведений", (change) => {
      page = Math.max(0, Math.min(pages.length - 1, page + change));
      show();
    });
    inspector.replaceChildren(view, controls.footer);

    function show() {
      view.replaceChildren(...pages[page]);
      controls.update(page, pages.length);
    }
    function render() {
      if (view.clientHeight < 80) return;
      const arranged = [[]];
      view.replaceChildren();
      for (const block of blocks) {
        const current = arranged[arranged.length - 1];
        view.replaceChildren(...current, block);
        if (current.length && view.scrollHeight > view.clientHeight + 2) {
          arranged.push([block]);
          view.replaceChildren(block);
        } else {
          current.push(block);
        }
      }
      pages = arranged;
      page = Math.min(page, pages.length - 1);
      show();
    }
    layoutControllers.push(render);
    requestAnimationFrame(render);
  }

  function setupHomeTabs(stage) {
    const buttons = [...stage.querySelectorAll("[data-home-tab]")];
    const panels = [...stage.querySelectorAll("[data-home-panel]")];
    for (const button of buttons) {
      button.addEventListener("click", () => {
        buttons.forEach((item) => {
          const active = item === button;
          item.setAttribute("aria-selected", String(active));
          item.tabIndex = active ? 0 : -1;
        });
        panels.forEach((panel) => {
          panel.classList.toggle("is-current", panel.dataset.homePanel === button.dataset.homeTab);
        });
      });
    }
    buttons.forEach((button, index) => { button.tabIndex = index === 0 ? 0 : -1; });
  }

  function setupMobilePanes(stage) {
    const master = stage.querySelector(".master-detail");
    if (!master) return;
    const selected = new URL(location.href).searchParams.has("target");
    const tabs = document.createElement("nav");
    tabs.className = "mobile-pane-tabs";
    tabs.setAttribute("aria-label", "Список и детали");
    for (const [name, title] of [["list", "Список"], ["detail", "Детали"]]) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = title;
      button.dataset.pane = name;
      button.addEventListener("click", () => {
        stage.dataset.pane = name;
        update();
        // A hidden mobile inspector has no measurable height until shown.
        requestAnimationFrame(() => layoutControllers.forEach((render) => render()));
      });
      tabs.append(button);
    }
    function update() {
      tabs.querySelectorAll("button").forEach((button) => {
        button.setAttribute("aria-selected", String(button.dataset.pane === stage.dataset.pane));
      });
    }
    stage.dataset.pane = selected ? "detail" : "list";
    master.before(tabs);
    update();
  }

  function initializeStage() {
    const stage = document.getElementById("workspace-stage");
    if (!stage || stage === currentStage) return;
    currentStage = stage;
    layoutControllers = [];
    setupHomeTabs(stage);
    setupMobilePanes(stage);
    setupListPager(stage);
    setupInspectorPager(stage);
    requestAnimationFrame(() => layoutControllers.forEach((update) => update()));
  }

  function updateToolbarAndRail(nextDocument) {
    const toolbar = document.querySelector(".main-toolbar");
    const freshToolbar = nextDocument.querySelector(".main-toolbar");
    if (toolbar && freshToolbar) {
      const oldLocation = toolbar.querySelector(".location-line");
      const newLocation = freshToolbar.querySelector(".location-line");
      if (oldLocation && newLocation) oldLocation.textContent = newLocation.textContent;
      const oldForm = toolbar.querySelector("#period-form");
      const newForm = freshToolbar.querySelector("#period-form");
      if (oldForm && newForm) {
        const oldArea = oldForm.querySelector('input[name="area"]');
        if (oldArea) oldArea.value = newForm.querySelector('input[name="area"]').value;
        oldForm.querySelector('input[name="target"]')?.remove();
        const target = newForm.querySelector('input[name="target"]');
        if (target) oldForm.prepend(target.cloneNode(true));
        oldForm.querySelector('input[name="as_of"]').value =
          newForm.querySelector('input[name="as_of"]').value;
        oldForm.querySelector(".today").href = newForm.querySelector(".today").href;
      }
    }
    const freshLinks = [...nextDocument.querySelectorAll(".rail-nav a")];
    const currentLinks = [...document.querySelectorAll(".rail-nav a")];
    currentLinks.forEach((link, index) => {
      const incoming = freshLinks[index];
      if (!incoming) return;
      link.href = incoming.href;
      if (incoming.hasAttribute("aria-current")) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
      const nextCounter = incoming.querySelector(".counter");
      link.querySelector(".counter")?.remove();
      if (nextCounter) link.append(nextCounter.cloneNode(true));
    });
  }

  async function navigate(url, historyMode = "push") {
    activeFetch?.abort();
    const controller = new AbortController();
    activeFetch = controller;
    const main = document.getElementById("workspace-main");
    main?.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(url, {credentials: "same-origin", signal: controller.signal});
      if (!response.ok) throw Error("Fin screen HTTP " + response.status);
      const documentRoot = new DOMParser().parseFromString(await response.text(), "text/html");
      const incoming = documentRoot.getElementById("workspace-stage");
      const current = document.getElementById("workspace-stage");
      if (controller.signal.aborted) return;
      if (!incoming || !current) throw Error("Incompatible Fin workspace response");
      updateToolbarAndRail(documentRoot);
      current.replaceWith(incoming);
      if (historyMode === "push") history.pushState(null, "", url);
      initializeStage();
      const toast = document.getElementById("workspace-toast");
      if (toast?.dataset.navigationError) {
        toast.textContent = "";
        toast.removeAttribute("role");
        delete toast.dataset.navigationError;
      }
    } catch (error) {
      if (error.name !== "AbortError") {
        // Keep the existing workspace visible instead of reloading the page.
        console.error("Fin in-place navigation failed", error);
        const toast = document.getElementById("workspace-toast");
        if (toast) {
          toast.textContent = "Не удалось переключить раздел. Проверь локальный сервер.";
          toast.setAttribute("role", "alert");
          toast.dataset.navigationError = "true";
          toast.style.background = "#923f4b";
        }
      }
    } finally {
      if (activeFetch === controller) {
        activeFetch = null;
        main?.removeAttribute("aria-busy");
      }
    }
  }

  document.addEventListener("click", (event) => {
    const link = event.target.closest?.("a[href]");
    if (!(link instanceof HTMLAnchorElement) || event.defaultPrevented || event.button !== 0 ||
        event.ctrlKey || event.metaKey || event.altKey || event.shiftKey ||
        link.hasAttribute("download") || (link.target && link.target !== "_self")) return;
    // Updating the rail can turn relative hrefs into absolute ones. Match the URL, not its spelling.
    let url;
    try {
      url = new URL(link.href);
    } catch {
      return;
    }
    if (url.origin !== location.origin || url.pathname !== "/bank") return;
    event.preventDefault();
    void navigate(url.href);
  });

  window.addEventListener("popstate", () => void navigate(location.href, "none"));
  window.addEventListener("resize", () => {
    requestAnimationFrame(() => layoutControllers.forEach((update) => update()));
  });
  const main = document.getElementById("workspace-main");
  if (main) {
    const observer = new MutationObserver(initializeStage);
    observer.observe(main, {childList:true});
  }
  initializeStage();
})();
