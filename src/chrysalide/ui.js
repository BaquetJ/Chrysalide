"use strict";

const pointDetails = {
  missingRead: {
    type: "Fichier introuvable",
    hint: "Indiquez son emplacement ou demandez-le à l'auteur.",
    why: "Le code ouvre ce fichier, mais il n'est pas à cet endroit sur votre ordinateur.",
    action: "S'il est rangé ailleurs dans votre projet, indiquez son emplacement dans l'onglet « Fichiers à retrouver ». Sinon, demandez-le à l'auteur.",
  },
  unchecked: {
    type: "Chemin non vérifié",
    hint: "Lisez la cellule pour savoir quel fichier est ouvert.",
    why: "Une partie de ce chemin n'est connue qu'en exécutant le notebook. Chrysalide ne devine pas.",
    action: "Lisez la cellule pour savoir quel fichier est ouvert, puis vérifiez qu'il existe.",
  },
  confirm: {
    type: "Accès à confirmer",
    hint: "Lisez la cellule pour savoir ce que fait cette ligne.",
    why: "Chrysalide ne sait pas si ce code lit ou écrit un fichier.",
    action: "Lisez la cellule et vérifiez ce que fait cette ligne.",
  },
  inaccessible: {
    type: "Emplacement impossible à vérifier",
    hint: "Vérifiez le chemin et vos droits d'accès.",
    why: "Chrysalide n'a pas pu consulter cet emplacement.",
    action: "Vérifiez le chemin et vos droits d'accès.",
  },
  remote: {
    type: "Adresse distante",
    hint: "Vérifiez que vous avez accès à cette adresse.",
    why: "Chrysalide ne se connecte jamais à Internet : il ne sait pas si cette adresse répond.",
    action: "Ouvrez-la dans votre navigateur et vérifiez que vous y avez accès.",
  },
  overwrite: {
    type: "Fichier à écrire qui existe déjà",
    hint: "Sauvegardez-le si vous voulez garder la version actuelle.",
    why: "Le notebook écrira dans ce fichier, qui existe déjà.",
    action: "Faites une sauvegarde si vous voulez garder la version actuelle.",
  },
  import: {
    type: "Import à vérifier",
    hint: "Installez-le, puis vérifiez qu'il s'importe.",
    why: "Ce module ne vient ni de Python, ni du projet. Il faut peut-être l'installer.",
  },
};

const help = {
  default: "Passez la souris sur un champ, un bouton ou un résultat, ou cliquez dedans : son explication s'affiche ici.",
  notebook: "L'emplacement du fichier à analyser. Chrysalide le lit, mais ne l'exécute pas et ne le modifie jamais. Dans l'Explorateur Windows : clic droit, « Copier en tant que chemin ».",
  project: "Le dossier depuis lequel le notebook est normalement lancé. Les fichiers de données sont cherchés à partir de là. Laissez vide si c'est le dossier du notebook.",
  analyze: "Lit le notebook et affiche ce qui manque. Aucun code n'est exécuté.",
  missing: "Le code essaie d'ouvrir ce fichier, mais il n'est pas à l'endroit indiqué.",
  absent: "La cellule vérifie si ce fichier existe. Il n'a pas été trouvé à l'emplacement indiqué.",
  present: "Le fichier a été trouvé à l'emplacement vérifié.",
  produced: "Une cellule précédente écrit ce fichier. Chrysalide ne l'a pas créé.",
  create: "Le code prévoit d'écrire ce fichier, qui est absent pour l'instant.",
  reportTab: "Affiche les points à régler. Choisissez un point pour voir son détail et le marquer.",
  resolved: "Marque le point comme réglé. Cliquez de nouveau pour retirer la marque.",
  notProblem: "Indique que ce point n'est pas un problème. Cliquez de nouveau pour retirer la marque.",
  depsTab: "Choisissez les paquets à écrire dans requirements.txt, sans rien installer.",
  askLlm: "Demande un paquet pour les modules sans correspondance connue, sans envoyer le code.",
  addPackage: "Ajoute ce nom de paquet à la liste à écrire.",
  editPackage: "Saisissez un autre nom de paquet à écrire.",
  skipPackage: "N'écrit aucun paquet pour ce module.",
  writeDeps: "Écrit les noms choisis dans requirements.txt, sans rien installer.",
  overwriteDeps: "Remplace requirements.txt par la liste des noms choisis.",
  cancelDeps: "Garde le fichier existant et revient à vos choix.",
  pathsTab: "Montre les fichiers que le notebook désigne par leur emplacement chez l'auteur.",
  fileLocation: "Comparez l'emplacement chez l'auteur et celui dans votre projet.",
  useLocation: "Utilise cet emplacement dans la copie corrigée. Vérifiez que c'est le bon fichier.",
  editPath: "Indiquez où se trouve le fichier dans votre projet. Chrysalide vérifie si cet emplacement existe sans ouvrir le fichier.",
  leaveLocation: "Garde l'emplacement de l'auteur dans la copie corrigée.",
  codeLocation: "Montre la ligne de code d'origine et l'aperçu du remplacement.",
  writeCopy: "Crée une copie corrigée avec les emplacements choisis, sans modifier votre notebook.",
  overwriteCopy: "Remplace la copie existante. Le notebook d'origine reste inchangé.",
};

const helpPanel = document.querySelector("#help");

function showHelp(element) {
  const key = element?.closest("[data-help]")?.dataset.help ?? "default";
  const text = pointDetails[key]?.why ?? help[key];
  if (helpPanel.textContent !== text) helpPanel.textContent = text;
}

document.addEventListener("pointerover", (event) => {
  showHelp(event.target.closest("[data-help]") ?? document.activeElement);
});
document.addEventListener("focusin", (event) => showHelp(event.target));
document.addEventListener("focusout", (event) => showHelp(event.relatedTarget));
showHelp(null);

const fragment = new URLSearchParams(window.location.hash.slice(1));
const form = document.querySelector("#inspection");
const notebook = document.querySelector("#notebook");
const project = document.querySelector("#project-dir");
const button = form.querySelector("button");
const error = document.querySelector("#error");
const report = document.querySelector("#report");
const reportTotal = document.querySelector("#report-total");
const reportStart = document.querySelector("#report-start");
const reportProgress = document.querySelector("#report-progress");
const reportCount = document.querySelector("#report-count");
const reportDetail = document.querySelector("#report-detail > section");
const markButtons = reportDetail.querySelectorAll("button");
const deps = document.querySelector("#deps");
const depsList = document.querySelector("#deps-proposals");
const depsQuestion = document.querySelector("#deps-llm-question");
const askLlmButton = document.querySelector("#ask-llm");
const depsLoading = document.querySelector("#deps-loading");
const depsCount = document.querySelector("#deps-count");
const depsValidation = document.querySelector("#deps-validation");
const depsError = document.querySelector("#deps-error");
const depsStatus = document.querySelector("#deps-status");
const depsConfirm = document.querySelector("#deps-confirm");
const writeDepsButton = document.querySelector("#write-deps");
const overwriteDepsButton = document.querySelector("#overwrite-deps");
const cancelDepsButton = document.querySelector("#cancel-deps");
const paths = document.querySelector("#paths");
const tabs = document.querySelector("#tabs");
const writeButton = document.querySelector("#write-copy");
const copyCount = document.querySelector("#copy-count");
const confirmation = document.querySelector("#copy-confirm");
const overwriteButton = document.querySelector("#overwrite-copy");
const cancelButton = document.querySelector("#cancel-copy");
const pathsError = document.querySelector("#paths-error");
const copyStatus = document.querySelector("#copy-status");
const decisions = new Map();
const packageChoices = new Map();
let depsBusy = false;
const points = [];
let selectedPoint = null;
let analysis = null;
let selectedTab = "report";
let busy = false;

notebook.value = fragment.get("notebook") ?? "";
project.value = fragment.get("project_dir") ?? "";

function fileState(reference) {
  const { operation, availability } = reference;
  if (reference.remote) return ["remote"];
  if (availability === "chemin dynamique, non vérifié") return ["unchecked"];
  if (availability === "impossible à vérifier") return ["inaccessible"];
  if (operation === "accès") return ["confirm"];
  switch (availability) {
    case "absent à l'emplacement vérifié":
      if (operation === "lecture") return ["missingRead"];
      if (operation === "écriture") return ["create", "À créer"];
      return ["absent", "Absent"];
    case "présent à l'emplacement vérifié":
      return operation === "écriture" ? ["overwrite"] : ["present", "Présent"];
    default:
      if (typeof availability === "string" && availability.startsWith("produit par la cellule ")) {
        return ["produced", "P" + availability.slice(1)];
      }
      return ["confirm"];
  }
}

function resultRow(expression, label, helpKey, color = "") {
  const row = document.createElement("li");
  row.tabIndex = 0;
  row.dataset.help = helpKey;
  const code = document.createElement("code");
  code.textContent = expression;
  const detail = document.createElement("span");
  detail.textContent = label;
  detail.className = color;
  row.append(code, detail);
  return row;
}

function reportRow(expression, key, cell, state) {
  const detail = pointDetails[key];
  const label = (cell === null ? "" : `Cellule ${cell} · `) + (detail?.type ?? state);
  const color = key === "missingRead" ? "missing" : detail ? "unchecked" : "";
  const row = resultRow(expression, detail ? label : `${label} · Rien à faire`, key, color);
  if (!detail) return row;

  const choice = document.createElement("button");
  choice.type = "button";
  choice.setAttribute("aria-pressed", "false");
  choice.setAttribute("aria-controls", "report-detail");
  const status = row.lastElementChild;
  const name = textElement("span", "", "report-name");
  name.append(row.firstElementChild, textElement("small", detail.hint));
  choice.append(name, status);
  row.removeAttribute("tabindex");
  row.append(choice);
  const point = { expression, key, label, choice, status, mark: "" };
  points.push(point);
  choice.addEventListener("click", () => selectPoint(point));
  return row;
}

function selectPoint(point) {
  selectedPoint?.choice.setAttribute("aria-pressed", "false");
  selectedPoint = point;
  point.choice.setAttribute("aria-pressed", "true");
  reportDetail.hidden = false;
  const { why, action } = pointDetails[point.key];
  document.querySelector("#report-expression").textContent = point.expression;
  document.querySelector("#report-type").textContent = point.label;
  document.querySelector("#report-why").textContent = why;
  document.querySelector("#report-action").textContent = action
    ?? `Installez-le, puis vérifiez que « import ${point.expression} » fonctionne.`;
  updateMarkButtons();
}

function updateMarkButtons() {
  for (const control of markButtons) {
    control.setAttribute("aria-pressed", String(control.dataset.mark === selectedPoint.mark));
  }
}

function updateReportProgress() {
  const total = points.length;
  const marked = points.filter((point) => point.mark).length;
  reportCount.textContent = `Réglés : ${marked} sur ${total}`;
  reportCount.hidden = reportProgress.hidden = total === 0;
  reportProgress.max = total || 1;
  reportProgress.value = marked;
}

for (const control of markButtons) {
  control.addEventListener("click", () => {
    const mark = control.dataset.mark;
    const point = selectedPoint;
    point.mark = point.mark === mark ? "" : mark;
    point.status.textContent = point.mark ? `${point.label} · ${point.mark}` : point.label;
    point.choice.classList.toggle("found", Boolean(point.mark));
    updateMarkButtons();
    updateReportProgress();
  });
}

function showGroup(group, rows) {
  const section = document.getElementById(group);
  const list = section.querySelector("ul");
  list.replaceChildren();
  for (const row of rows) list.append(row);
  section.hidden = rows.length === 0;
}

function showReport(data) {
  const groups = { reads: [], writes: [], checks: [] };
  let missing = 0;
  for (const reference of data.file_references) {
    const [key, state] = fileState(reference);
    let group = "checks";
    if (key !== "unchecked" && reference.operation === "lecture") group = "reads";
    if (key !== "unchecked" && reference.operation === "écriture") group = "writes";
    if (key === "missingRead") missing++;
    groups[group].push(reportRow(reference.expression, key, reference.cell_number, state));
  }
  for (const [group, rows] of Object.entries(groups)) showGroup(group, rows);
  showGroup("imports", data.other_modules.map(
    (module) => reportRow(module, "import", null),
  ));

  const total = points.length;
  reportTotal.textContent = total === 0
    ? "Rien à régler : tout ce que Chrysalide sait vérifier est en ordre."
    : `${total} point${total > 1 ? "s" : ""} à régler`;
  reportStart.hidden = total === 0;
  const imports = data.other_modules.length;
  const fileText = missing > 1 ? `${missing} fichiers introuvables` : `${missing} fichier introuvable`;
  const importText = `${imports} import${imports > 1 ? "s" : ""} à vérifier`;
  document.querySelector("#summary").textContent =
    `${fileText}, ${importText}. Le notebook n'a pas été exécuté.`;
  updateReportProgress();
  showLimits(data.unanalyzed_code_cells, data.ignored_ipython_lines);
}

function showLimits(cells, ipython) {
  const limits = document.querySelector("#limits");
  const messages = [];
  if (cells) {
    messages.push(cells === 1
      ? "Une cellule de code n'a pas été analysée."
      : `${cells} cellules de code n'ont pas été analysées.`);
  }
  if (ipython) {
    messages.push(ipython === 1
      ? "Une ligne IPython a été ignorée."
      : `${ipython} lignes IPython ont été ignorées.`);
  }
  limits.textContent = messages.join(" ");
  limits.hidden = messages.length === 0;
}

function textElement(tag, text, style = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  element.className = style;
  return element;
}

function showTab() {
  tabs.hidden = !analysis;
  report.hidden = !analysis || selectedTab !== "report";
  reportDetail.hidden = report.hidden || !selectedPoint;
  deps.hidden = !analysis || selectedTab !== "deps";
  paths.hidden = !analysis || selectedTab !== "paths";
  for (const tab of tabs.querySelectorAll("button")) {
    tab.setAttribute("aria-pressed", String(tab.getAttribute("aria-controls") === selectedTab));
  }
}

tabs.addEventListener("click", (event) => {
  const tab = event.target.closest("button");
  if (!tab) return;
  selectedTab = tab.getAttribute("aria-controls");
  showTab();
});

function selectedPaths() {
  const accepted = [];
  const edited = [];
  for (const [id, choice] of decisions) {
    if (choice === true) accepted.push(id);
    else if (choice) edited.push({ id, path: choice });
  }
  return { accepted, edited };
}

function updateControls() {
  button.disabled = notebook.disabled = project.disabled = busy;
  const locked = busy || !confirmation.hidden;
  const { accepted, edited } = selectedPaths();
  const count = accepted.length + edited.length;
  const countText = count === 0
    ? "Aucun fichier ne sera corrigé pour l'instant."
    : count === 1 ? "1 fichier sera corrigé." : `${count} fichiers seront corrigés.`;
  if (copyCount.textContent !== countText) copyCount.textContent = countText;
  writeButton.disabled = locked || count === 0;
  overwriteButton.disabled = cancelButton.disabled = busy;
  for (const choice of paths.querySelectorAll("#proposals :is(button, input)")) {
    choice.disabled = locked;
  }
}

function proposalRow(proposal, context) {
  const row = document.createElement("div");
  row.className = "proposal";
  row.dataset.help = "fileLocation";
  const heading = textElement("div", "", "actions proposal-heading");
  const name = proposal.original.split(/[\\/]+/).filter(Boolean).at(-1) ?? proposal.original;
  heading.append(
    textElement("h3", /[\\/]$/.test(proposal.original) ? `Dossier ${name}` : name),
    textElement("span", `Utilisé en cellule ${proposal.cell_number}`),
  );
  const author = textElement("p", "Chez l'auteur : ");
  author.append(textElement("code", proposal.original));
  const local = textElement("p", "Chez vous : ");
  const location = document.createElement("code");
  const status = document.createElement("span");
  status.setAttribute("aria-live", "polite");
  local.append(location, status);
  const note = document.createElement("p");
  row.append(heading, author, local, note);

  const details = document.createElement("details");
  details.dataset.help = "codeLocation";
  const afterLabel = textElement("p", "Après");
  const after = textElement("pre", "", "after");
  details.append(
    textElement("summary", "Voir la ligne de code concernée"),
    textElement("p", "Avant"), textElement("pre", proposal.before.join("\n"), "before"),
    afterLabel, after,
  );
  addProposalChoices(row, proposal, (choice, value) => {
    const editing = choice === "edit";
    location.textContent = editing ? value : proposal.relative ?? "";
    status.textContent = editing
      ? (value ? " · Vérification…" : "À indiquer ci-dessous")
      : (proposal.relative === null ? "Introuvable dans votre projet" : " · Trouvé");
    status.className = editing ? "" : proposal.relative === null ? "missing" : "found";
    note.textContent = locationNote(proposal, choice, value);
    afterLabel.hidden = after.hidden = !(editing && value) && proposal.relative === null;
    after.textContent = editing && value ? editedLine(context, value) : proposal.after.join("\n");
  }, status);
  row.append(details);
  return row;
}

function locationNote(proposal, choice, value) {
  if (choice === true || (choice === "edit" && value)) {
    return "Choisi. Il sera utilisé dans la copie corrigée.";
  }
  if (choice === false) {
    return "Laissé tel quel. La copie gardera l'emplacement de l'auteur.";
  }
  if (proposal.relative === null) {
    return "Ce fichier n'est pas dans votre projet. Demandez-le à l'auteur, ajoutez-le au projet, puis indiquez son emplacement.";
  }
  return proposal.deduced
    ? "Un emplacement du même nom existe dans votre projet. C'est sans doute le même : vérifiez-le."
    : "Vérifiez que c'est le bon emplacement.";
}

function editedLine([before, literal, after], value) {
  const [, prefix, quote] = literal.match(/^([a-z]*?)('''|"""|'|")/i);
  if (/r/i.test(prefix) && !/[\\'"\n\r]/.test(value)) {
    return before + prefix + quote + value + quote + after;
  }
  const escaped = value.replaceAll("\\", "\\\\").replaceAll(quote[0], "\\" + quote[0])
    .replaceAll("\n", "\\n").replaceAll("\r", "\\r");
  return before + prefix.replace(/r/gi, "") + quote + escaped + quote + after;
}

function addProposalChoices(row, proposal, render, status) {
  const { id, relative } = proposal;
  const choices = textElement("div", "", "actions");
  const editor = document.createElement("div");
  editor.dataset.help = "editPath";
  editor.hidden = true;
  const input = document.createElement("input");
  input.id = `edit-path-${id}`;
  input.type = "text";
  input.spellcheck = false;
  input.placeholder = "ex. : donnees/ventes.csv";
  const label = textElement("label", "Emplacement dans votre projet");
  label.htmlFor = input.id;
  editor.append(label, input);
  const editName = relative === null ? "J'ai ce fichier : indiquer où" : "Indiquer un autre emplacement";
  const options = relative === null
    ? [[editName, "edit", "editPath"], ["Laisser tel quel", false, "leaveLocation"]]
    : [[`Utiliser ${relative}`, true, "useLocation"], [editName, "edit", "editPath"],
      ["Laisser tel quel", false, "leaveLocation"]];
  const check = pathChecker(status);
  const update = (choice) => {
    if (choice !== undefined) decisions.set(id, choice === "edit" ? input.value : choice);
    editor.hidden = choice !== "edit";
    for (const [index, control] of [...choices.children].entries()) {
      control.setAttribute("aria-pressed", String(options[index][1] === choice));
    }
    render(choice, input.value);
    check(choice === "edit" ? input.value : "");
    if (choice !== undefined) updateControls();
  };
  for (const [name, value, helpKey] of options) {
    const choice = textElement("button", name);
    choice.type = "button";
    choice.dataset.help = helpKey;
    choice.addEventListener("click", () => {
      update(value);
      if (value === "edit") input.focus();
    });
    choices.append(choice);
  }
  input.addEventListener("input", () => update("edit"));
  row.append(choices, editor);
  update();
}

function pathChecker(status) {
  let timer;
  let latest = 0;
  return (path) => {
    clearTimeout(timer);
    const request = ++latest;
    const inspected = analysis;
    if (!path || !inspected) return;
    const { notebook, project_dir } = inspected;
    const current = () => request === latest && analysis === inspected;
    timer = setTimeout(async () => {
      if (!current()) return;
      try {
        const { ok, data } = await post("/api/paths/check", { notebook, project_dir, path });
        if (current()) {
          status.textContent = ` · ${ok ? (data.exists ? "Trouvé" : "Introuvable") : data.error}`;
          if (ok) status.className = data.exists ? "found" : "missing";
        }
      } catch {
        if (current()) status.textContent = " · Impossible de vérifier cet emplacement.";
      }
    }, 300);
  };
}

function showProposals(data) {
  const list = document.querySelector("#proposals");
  const count = data.proposals.length;
  document.querySelector("#paths-intro").textContent = count === 0
    ? "Aucun emplacement propre à l'ordinateur de l'auteur n'a été trouvé."
    : `Ce notebook désigne ${count} ${count === 1 ? "fichier" : "fichiers"} par leur emplacement sur l'ordinateur de l'auteur. `
      + "Chez vous, ces emplacements n'existent pas. Indiquez où se trouve chaque fichier dans votre projet : "
      + "Chrysalide écrira une copie corrigée du notebook.";
  list.replaceChildren(...data.proposals.map(
    (proposal) => proposalRow(proposal, data.edit_contexts[proposal.id]),
  ));
  document.querySelector("#copy-name").textContent = data.copy_name;
}

async function post(route, payload) {
  const response = await fetch(route, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Chrysalide-Token": fragment.get("token") ?? "",
    },
    body: JSON.stringify(payload),
  });
  return { ok: response.ok, status: response.status, data: await response.json() };
}

function selectedPackages() {
  const packages = new Map();
  for (const { name } of packageChoices.values()) {
    if (name) {
      const key = name.replace(/[-_.]+/g, "-").toLowerCase();
      if (!packages.has(key)) packages.set(key, name);
    }
  }
  return [...packages.values()];
}

function packageLabel(count) {
  return `${count} paquet${count === 1 ? "" : "s"}`;
}

function updateDepsControls() {
  const locked = depsBusy || !depsConfirm.hidden;
  const packages = selectedPackages();
  const count = packages.length;
  const invalid = packages.find((name) =>
    name.length > 100 || !/^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$/.test(name));
  depsValidation.textContent = invalid ? `Nom de paquet invalide : ${invalid}`
    : count > 200 ? "Choisissez au plus 200 paquets." : "";
  const countText = count === 0 ? "Aucun paquet choisi pour l'instant."
    : `${packageLabel(count)} ${count === 1 ? "sera écrit" : "seront écrits"} dans requirements.txt, dans le dossier du projet.`;
  if (depsCount.textContent !== countText) depsCount.textContent = countText;
  askLlmButton.disabled = locked;
  writeDepsButton.disabled = locked || count === 0 || Boolean(depsValidation.textContent);
  overwriteDepsButton.disabled = cancelDepsButton.disabled = depsBusy;
  for (const control of depsList.querySelectorAll("button, input")) control.disabled = locked;
}

function packageChoicesFor(row, proposal) {
  const { id, module, package: suggested } = proposal;
  const controls = textElement("div", "", "actions");
  const input = document.createElement("input");
  input.type = "text";
  input.id = `package-${id}`;
  input.spellcheck = false;
  const label = textElement("label", "Nom du paquet");
  label.htmlFor = input.id;
  const editor = document.createElement("div");
  editor.append(label, input);
  const update = (choice) => {
    const editing = choice === "edit";
    editor.hidden = !editing;
    const name = editing ? input.value.trim() : choice === "add" ? suggested : "";
    if (choice) packageChoices.set(module, { choice, name });
    for (const control of controls.children) {
      control.setAttribute("aria-pressed", String(control.dataset.choice === choice));
    }
  };
  const options = [
    ["Indiquer un autre paquet", "edit", "editPackage"],
    ["Ne pas ajouter", "skip", "skipPackage"],
  ];
  if (suggested) options.unshift([`Ajouter ${suggested}`, "add", "addPackage"]);
  for (const [name, value, helpKey] of options) {
    const control = textElement("button", name);
    control.type = "button";
    control.dataset.choice = value;
    control.dataset.help = helpKey;
    control.addEventListener("click", () => {
      update(value);
      updateDepsControls();
      if (value === "edit") input.focus();
    });
    controls.append(control);
  }
  input.addEventListener("input", () => {
    update("edit");
    updateDepsControls();
  });
  const previous = packageChoices.get(module);
  if (previous?.choice === "edit") input.value = previous.name;
  update(previous?.choice);
  row.append(controls, editor);
}

function packageCard(proposal) {
  const row = textElement("div", "", "proposal");
  const origins = {
    table: "Correspondance connue.",
    llm: `Proposé par le LLM, à vérifier : ${proposal.justification}`,
    "nom identique": "Hypothèse : même nom que le module, à vérifier.",
    "aucun paquet": "Le LLM n'a pas trouvé de paquet : c'est peut-être un fichier du projet.",
  };
  row.append(
    textElement("h3", proposal.module),
    textElement("p", `Paquet : ${proposal.package || "aucun paquet proposé"}`),
    textElement("p", origins[proposal.origin]),
  );
  packageChoicesFor(row, proposal);
  return row;
}

function showDependencies(data, usedLlm) {
  const { llm, proposals } = data;
  const count = proposals.length;
  document.querySelector("#deps-intro").textContent =
    `Le notebook importe ${count} module${count > 1 ? "s" : ""} qui ne ${count > 1 ? "viennent" : "vient"} ni de Python, ni du projet. Choisissez les paquets à écrire dans requirements.txt. Rien n'est installé.`;
  document.querySelector("#deps-llm").textContent = llm.configured
    ? `LLM : ${llm.model} sur ${llm.host}`
    : "LLM non configuré : Chrysalide propose la table connue et des hypothèses. Voir docs/llm.md.";
  const pending = proposals.filter((proposal) => proposal.origin === "nom identique");
  depsQuestion.hidden = usedLlm || !llm.configured || pending.length === 0;
  askLlmButton.textContent =
    `Demander au LLM pour ${pending.length} module${pending.length > 1 ? "s" : ""}`;
  document.querySelector("#deps-llm-names").textContent =
    `Le LLM reçoit uniquement ces noms de modules : ${pending.map((proposal) => proposal.module).join(", ")}. Jamais le code du notebook.`;
  if (usedLlm) {
    const known = new Set(proposals.filter((proposal) => proposal.origin === "table")
      .map((proposal) => proposal.module));
    for (const module of packageChoices.keys()) {
      if (!known.has(module)) packageChoices.delete(module);
    }
  }
  depsList.replaceChildren(...proposals.map(packageCard));
  showDependencyWarnings(data.warnings ?? []);
}

function showDependencyWarnings(warnings) {
  const details = document.querySelector("#deps-warning-details");
  details.hidden = document.querySelector("#deps-warning-summary").hidden = warnings.length === 0;
  details.open = false;
  document.querySelector("#deps-warnings").replaceChildren(
    ...warnings.map((warning) => textElement("li", warning)),
  );
}

async function loadDependencies(useLlm) {
  if (!analysis || depsBusy) return;
  const inspected = analysis;
  const { notebook, project_dir } = inspected;
  depsBusy = true;
  depsError.textContent = "";
  depsLoading.textContent = useLlm
    ? "Le LLM cherche… Cela peut prendre une minute." : "Recherche des paquets…";
  updateDepsControls();
  try {
    const { ok, data } = await post("/api/deps/propose", { notebook, project_dir, use_llm: useLlm });
    if (analysis !== inspected) return;
    if (ok) showDependencies(data, useLlm);
    else depsError.textContent = data.error;
  } catch {
    if (analysis === inspected) depsError.textContent = "Impossible de récupérer les paquets.";
  } finally {
    if (analysis === inspected) {
      depsBusy = false;
      depsLoading.textContent = "";
      updateDepsControls();
    }
  }
}

async function writeDependencies(overwrite) {
  if (depsBusy || !analysis || depsValidation.textContent) return;
  const packages = selectedPackages();
  if (!packages.length) return;
  const inspected = analysis;
  const { notebook, project_dir } = inspected;
  depsBusy = true;
  depsConfirm.hidden = depsStatus.hidden = true;
  depsError.textContent = "";
  updateDepsControls();
  try {
    const { ok, status, data } = await post("/api/deps/write", { notebook, project_dir, packages, overwrite });
    if (analysis !== inspected) return;
    if (ok) {
      depsStatus.textContent =
        `requirements.txt écrit (${packageLabel(data.count)}). Pour installer : pip install -r requirements.txt`;
      depsStatus.hidden = false;
    } else if (status === 409 && data.exists) depsConfirm.hidden = false;
    else depsError.textContent = data.error;
  } catch {
    if (analysis === inspected) {
      depsError.textContent = "Impossible de joindre Chrysalide. Vérifiez si requirements.txt a été écrit.";
    }
  } finally {
    if (analysis === inspected) {
      depsBusy = false;
      updateDepsControls();
      if (!depsConfirm.hidden && !deps.hidden) overwriteDepsButton.focus();
    }
  }
}

function clearDependencies() {
  packageChoices.clear();
  depsBusy = false;
  depsConfirm.hidden = depsStatus.hidden = depsQuestion.hidden = true;
  depsLoading.textContent = depsError.textContent = "";
  document.querySelector("#deps-intro").textContent = "";
  document.querySelector("#deps-llm").textContent = "";
  showDependencyWarnings([]);
  depsList.replaceChildren();
  updateDepsControls();
}

function clearAnalysis() {
  analysis = null;
  clearDependencies();
  decisions.clear();
  points.length = 0;
  selectedPoint = null;
  confirmation.hidden = copyStatus.hidden = true;
  pathsError.textContent = "";
  showTab();
  updateControls();
}

async function analyze() {
  if (busy) return;
  busy = true;
  clearAnalysis();
  error.textContent = "";
  const inputs = { notebook: notebook.value, project_dir: project.value };
  try {
    const [inspection, proposals] = await Promise.all([
      post("/api/inspect", inputs),
      post("/api/paths/propose", inputs),
    ]);
    if (!inspection.ok || !proposals.ok) {
      error.textContent = inspection.data.error ?? proposals.data.error;
      return;
    }
    showReport(inspection.data);
    showProposals(proposals.data);
    analysis = { ...inputs, sha256: proposals.data.sha256 };
    showTab();
    loadDependencies(false);
  } catch {
    error.textContent = "Impossible de récupérer le bilan. Vérifiez que Chrysalide est toujours lancé.";
  } finally {
    busy = false;
    updateControls();
  }
}

function showCopyReport(data) {
  const remaining = document.createElement("ul");
  for (const file of data.remaining) {
    remaining.append(resultRow(file.expression, `Cellule ${file.cell_number}`, "missing", "missing"));
  }
  const count = data.replacements;
  const label = count === 1 ? "remplacement" : "remplacements";
  copyStatus.replaceChildren(
    textElement("h3", "Copie écrite, original inchangé"),
    textElement("p", `${data.path} (${count} ${label})`),
    textElement("p", `Emplacements corrigés : ${count}`),
    textElement("p", `Lancez le notebook depuis : ${data.project_dir}`),
    textElement("p", `Fichiers introuvables : ${data.missing_before} avant, ${data.missing_after} après`),
  );
  if (data.remaining.length) copyStatus.append(remaining);
  if (data.dynamic) {
    copyStatus.append(textElement("p", `Chemins dynamiques, non vérifiés : ${data.dynamic}`));
  }
  copyStatus.hidden = false;
}

async function writeCopy(overwrite) {
  const { accepted, edited } = selectedPaths();
  if (busy || !analysis || (!accepted.length && !edited.length)) return;
  busy = true;
  confirmation.hidden = copyStatus.hidden = true;
  pathsError.textContent = "";
  updateControls();
  try {
    const { ok, status, data } = await post(
      "/api/paths/write", { ...analysis, accepted, edited, overwrite },
    );
    if (ok) showCopyReport(data);
    else if (status === 409 && data.exists) confirmation.hidden = false;
    else pathsError.textContent = data.error;
  } catch {
    pathsError.textContent = "Impossible de joindre Chrysalide. Vérifiez si la copie a été écrite.";
  } finally {
    busy = false;
    updateControls();
    if (!confirmation.hidden && !paths.hidden) overwriteButton.focus();
  }
}

writeButton.addEventListener("click", () => writeCopy(false));
askLlmButton.addEventListener("click", () => loadDependencies(true));
writeDepsButton.addEventListener("click", () => writeDependencies(false));
overwriteDepsButton.addEventListener("click", () => writeDependencies(true));
cancelDepsButton.addEventListener("click", () => {
  depsConfirm.hidden = true;
  updateDepsControls();
  writeDepsButton.focus();
});
overwriteButton.addEventListener("click", () => writeCopy(true));
cancelButton.addEventListener("click", () => {
  confirmation.hidden = true;
  updateControls();
  writeButton.focus();
});
form.addEventListener("input", clearAnalysis);
form.addEventListener("submit", (event) => {
  event.preventDefault();
  analyze();
});
if (notebook.value) analyze();
