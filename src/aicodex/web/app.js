const elements = {
  projectName: document.querySelector("#project-name"),
  projectPath: document.querySelector("#project-path"),
  projectStack: document.querySelector("#project-stack"),
  health: document.querySelector("#health-button"),
  git: document.querySelector("#git-status"),
  test: document.querySelector("#test-command"),
  form: document.querySelector("#task-form"),
  objective: document.querySelector("#objective"),
  state: document.querySelector("#task-state"),
  taskTitle: document.querySelector("#task-title"),
  taskDetail: document.querySelector("#task-detail"),
  mode: document.querySelector("#current-mode"),
  newTask: document.querySelector("#new-task"),
};

async function loadStatus() {
  const response = await fetch("/api/status");
  const data = await response.json();
  const project = data.project;
  elements.projectName.textContent = project.name;
  elements.projectPath.textContent = project.path;
  elements.projectPath.title = project.path;
  elements.projectStack.textContent =
    project.languages.length ? project.languages.join(" · ") : "Project type not detected";
  elements.git.textContent =
    data.git_status === null ? "Not a Git repository" : (data.git_status ? "Has local changes" : "Clean");
  elements.test.textContent = project.test_commands[0] || "Not detected";
  const errors = data.health.filter((item) => item.status === "error").length;
  const warnings = data.health.filter((item) => item.status === "warning").length;
  elements.health.textContent = errors ? `${errors} setup issue${errors > 1 ? "s" : ""}` :
    warnings ? `${warnings} setup note${warnings > 1 ? "s" : ""}` : "Setup healthy";
}

elements.form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const mode = new FormData(elements.form).get("mode");
  const response = await fetch("/api/tasks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, objective: elements.objective.value }),
  });
  const data = await response.json();
  elements.state.hidden = false;
  if (!response.ok) {
    elements.taskTitle.textContent = "Task could not be created";
    elements.taskDetail.textContent = data.error;
    return;
  }
  elements.mode.textContent = mode[0].toUpperCase() + mode.slice(1);
  elements.taskTitle.textContent = `${elements.mode.textContent} task queued`;
  elements.taskDetail.textContent =
    `Task ${data.task_id} is saved locally. Agent execution will be enabled in the next milestone.`;
});

elements.newTask.addEventListener("click", () => {
  elements.objective.value = "";
  elements.state.hidden = true;
  elements.objective.focus();
});

loadStatus().catch(() => {
  elements.health.textContent = "Setup unavailable";
});

