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
  report.hidden = false;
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

async function analyze() {
  if (button.disabled) return;
  button.disabled = true;
  error.textContent = "";
  report.hidden = true;
  try {
    const response = await fetch("/api/inspect", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Chrysalide-Token": fragment.get("token") ?? "",
      },
      body: JSON.stringify({ notebook: notebook.value, project_dir: project.value }),
    });
    const data = await response.json();
    if (response.ok) showReport(data);
    else error.textContent = data.error;
  } catch {
    error.textContent = "Impossible de récupérer le bilan. Vérifiez que Chrysalide est toujours lancé.";
  } finally {
    button.disabled = false;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  analyze();
});
if (notebook.value) analyze();
