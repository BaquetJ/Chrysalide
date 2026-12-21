"use strict";

const help = {
  default: "Passez la souris sur un champ, un bouton ou un résultat, ou cliquez dedans : son explication s'affiche ici.",
  notebook: "L'emplacement du fichier à analyser. Chrysalide le lit, mais ne l'exécute pas et ne le modifie jamais. Dans l'Explorateur Windows : clic droit, « Copier en tant que chemin ».",
  project: "Le dossier depuis lequel le notebook est normalement lancé. Les fichiers de données sont cherchés à partir de là. Laissez vide si c'est le dossier du notebook.",
  analyze: "Lit le notebook et affiche ce qui manque. Aucun code n'est exécuté.",
  missing: "Le code essaie d'ouvrir ce fichier, mais il n'est pas à l'endroit indiqué.",
  unchecked: "Une partie de ce chemin est inconnue tant qu'on n'exécute pas le notebook. Chrysalide ne devine pas : à vous de vérifier.",
  present: "Le fichier a été trouvé à l'emplacement vérifié.",
  remote: "Chrysalide ne contacte pas cette adresse. Vérifiez que vous y avez accès.",
  inaccessible: "Chrysalide n'a pas pu vérifier l'emplacement. Vérifiez le chemin et vos droits d'accès.",
  produced: "Une cellule précédente écrit ce fichier. Chrysalide ne l'a pas créé.",
  create: "Le code prévoit d'écrire ce fichier, qui est absent pour l'instant.",
  overwrite: "Le fichier existe déjà. Vérifiez si le code peut l'écraser.",
  confirm: "Le rôle de cet accès n'est pas certain. Vérifiez ce que fait le code.",
  import: "Vérifiez que ce module est disponible dans votre environnement Python.",
  reportTab: "Affiche les fichiers et les imports à vérifier.",
  pathsTab: "Affiche les chemins à rendre relatifs au dossier du projet.",
  proposal: "Comparez les lignes avant et après. Choisissez Accepter, Modifier ou Refuser.",
  editPath: "Écrivez le chemin à mettre à la place, de préférence relatif au dossier du projet. Il n'est pas vérifié : assurez-vous qu'il existe.",
  deduced: "La fin du chemin existe dans le projet. Vérifiez que c'est le bon emplacement.",
  notFound: "Aucun chemin relatif n'a été proposé. Corrigez ce chemin à la main.",
  writeCopy: "Écrit les chemins acceptés ou modifiés dans une copie, sans modifier l'original.",
  overwriteCopy: "Remplace la copie existante. Le notebook d'origine reste inchangé.",
};

const helpPanel = document.querySelector("#help");

function showHelp(element) {
  const key = element?.closest("[data-help]")?.dataset.help ?? "default";
  const text = help[key];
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
const paths = document.querySelector("#paths");
const tabs = document.querySelector("#tabs");
const writeButton = document.querySelector("#write-copy");
const confirmation = document.querySelector("#copy-confirm");
const overwriteButton = document.querySelector("#overwrite-copy");
const cancelButton = document.querySelector("#cancel-copy");
const pathsError = document.querySelector("#paths-error");
const copyStatus = document.querySelector("#copy-status");
const decisions = new Map();
let analysis = null;
let selectedTab = "report";
let busy = false;

notebook.value = fragment.get("notebook") ?? "";
project.value = fragment.get("project_dir") ?? "";

function fileState(reference) {
  const writing = reference.operation === "écriture";
  if (reference.remote) return ["Adresse distante", "remote"];
  switch (reference.availability) {
    case "absent à l'emplacement vérifié":
      return writing ? ["Sera créé", "create"] : ["Absent", "missing", "missing"];
    case "présent à l'emplacement vérifié":
      return writing ? ["Existe déjà", "overwrite"] : ["Présent", "present"];
    case "chemin dynamique, non vérifié":
      return ["Non vérifié", "unchecked", "unchecked"];
    case "impossible à vérifier":
      return ["Impossible à vérifier", "inaccessible"];
    default:
      if (reference.availability.startsWith("produit par la cellule ")) {
        return ["P" + reference.availability.slice(1), "produced"];
      }
      return ["À vérifier", "confirm", "unchecked"];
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
    const [state, key, color] = fileState(reference);
    let group = "checks";
    if (key !== "unchecked" && reference.operation === "lecture") group = "reads";
    if (key !== "unchecked" && reference.operation === "écriture") group = "writes";
    if (group === "reads" && key === "missing") missing++;
    const label = `Cellule ${reference.cell_number} · ${state}`;
    groups[group].push(resultRow(reference.expression, label, key, color));
  }
  for (const [group, rows] of Object.entries(groups)) showGroup(group, rows);
  showGroup("imports", data.other_modules.map(
    (module) => resultRow(module, "À vérifier", "import", "unchecked"),
  ));

  const imports = data.other_modules.length;
  const fileText = missing === 1 ? "1 fichier lu absent" : `${missing} fichiers lus absents`;
  const importText = imports === 1 ? "1 import à vérifier" : `${imports} imports à vérifier`;
  document.querySelector("#summary").textContent =
    `${fileText}, ${importText}. Le notebook n'a pas été exécuté.`;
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
  writeButton.disabled = locked || ![...decisions.values()].some(Boolean);
  overwriteButton.disabled = cancelButton.disabled = busy;
  for (const choice of paths.querySelectorAll("#proposals :is(button, input)")) {
    choice.disabled = locked;
  }
}

function proposalRow(proposal, context) {
  const row = document.createElement("div");
  row.className = "proposal";
  row.dataset.help = "proposal";
  row.append(
    textElement("h3", `Cellule ${proposal.cell_number}`),
    textElement("pre", proposal.before.join("\n"), "before"),
  );
  if (proposal.relative === null) {
    const note = textElement("p", "Introuvable dans le projet : à remplacer à la main.");
    note.dataset.help = "notFound";
    note.tabIndex = 0;
    row.append(textElement("code", proposal.original), note);
  }
  const after = textElement("pre", "", "after");
  const editedLabel = textElement("p", "Saisi par vous");
  row.append(editedLabel, after);
  if (proposal.deduced) {
    const note = textElement("p", "Déduit de la fin du chemin, trouvée dans le projet : à vérifier.");
    note.dataset.help = "deduced";
    note.tabIndex = 0;
    row.append(note);
  }
  addProposalChoices(row, proposal, context, after, editedLabel);
  return row;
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

function addProposalChoices(row, proposal, context, after, editedLabel) {
  const { id, relative } = proposal;
  const choices = document.createElement("div");
  choices.className = "actions";
  const editor = document.createElement("div");
  editor.dataset.help = "editPath";
  editor.hidden = true;
  const input = document.createElement("input");
  input.id = `edit-path-${id}`;
  input.type = "text";
  input.spellcheck = false;
  const label = textElement("label", "Chemin de remplacement");
  label.htmlFor = input.id;
  editor.append(label, input);

  const options = relative === null
    ? [["Modifier", "edit"]]
    : [["Accepter", true], ["Modifier", "edit"], ["Refuser", false]];
  const update = () => {
    const decision = decisions.get(id);
    const edited = typeof decision === "string";
    for (const [index, choice] of [...choices.children].entries()) {
      const value = options[index][1];
      choice.setAttribute("aria-pressed", String(value === "edit" ? edited : decision === value));
    }
    editedLabel.hidden = !edited;
    after.hidden = !edited && relative === null;
    after.textContent = edited ? editedLine(context, decision) : proposal.after.join("\n");
    updateControls();
  };
  const updateEdit = () => {
    decisions.set(id, input.value || false);
    update();
  };
  for (const [name, value] of options) {
    const choice = textElement("button", name);
    choice.type = "button";
    choice.addEventListener("click", () => {
      if (value === "edit") {
        if (editor.hidden) input.value = relative ?? "";
        editor.hidden = false;
        updateEdit();
        input.focus();
        return;
      }
      editor.hidden = true;
      decisions.set(id, value);
      update();
    });
    if (value === "edit") choice.dataset.help = "editPath";
    choices.append(choice);
  }
  input.addEventListener("input", updateEdit);
  row.append(choices, editor);
  update();
}

function showProposals(data) {
  const list = document.querySelector("#proposals");
  list.replaceChildren(...data.proposals.map(
    (proposal) => proposalRow(proposal, data.edit_contexts[proposal.id]),
  ));
  if (!data.proposals.length) {
    list.append(textElement("p", "Aucun chemin propre à une machine n'a été trouvé."));
  }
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

function clearAnalysis() {
  analysis = null;
  decisions.clear();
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
    textElement("p", `Chemins acceptés : ${data.accepted} · Chemins modifiés : ${data.edited}`),
    textElement("p", `Dossier d'exécution : ${data.project_dir}`),
    textElement("p", `Fichiers lus absents : ${data.missing_before} avant, ${data.missing_after} après`),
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
