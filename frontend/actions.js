// PC actions. Uses api() and showError() from app.js.
const planBox = document.getElementById("plan");
const planSteps = document.getElementById("plan-steps");
const planStatus = document.getElementById("plan-status");
const approveButton = document.getElementById("approve");
const stopButton = document.getElementById("stop");
const planButton = document.getElementById("plan-button");
const actionLog = document.getElementById("action-log");

let plan = null;

function describeWindow(window) {
  return `"${window.title}" (${window.process || "unknown program"})`;
}

function post(path, body = {}) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Seiryn": "1" },
    body: JSON.stringify(body),
  });
}

function showPlan() {
  planBox.hidden = false;
  planSteps.replaceChildren(
    ...plan.actions.map((action, index) => {
      const item = document.createElement("li");
      item.textContent = action.label;
      item.classList.toggle("done", index < plan.next);
      return item;
    })
  );
  const finished = plan.next >= plan.actions.length;
  approveButton.hidden = finished;
  approveButton.disabled = false;
  approveButton.textContent = `Approve step ${plan.next + 1}`;
  planStatus.textContent = finished
    ? "All steps finished."
    : "Nothing runs until you approve. Notepad is brought forward for you. For mouse actions, you have 3 seconds to place the target window.";
}

function endPlan(message) {
  plan = null;
  approveButton.hidden = true;
  planStatus.textContent = message;
}

async function loadLog() {
  const entries = await api("/api/actions/log", { headers: { "X-Seiryn": "1" } });
  actionLog.replaceChildren(
    ...entries.map((entry) => {
      const item = document.createElement("li");
      item.textContent = `${entry.status}: ${entry.action}`;
      return item;
    })
  );
}

planButton.addEventListener("click", async () => {
  const text = input.value.trim();
  if (!text) return showError("Type a PC action in the message box first.");
  showError("");
  try {
    plan = await post("/api/actions/plan", { request: text });
    input.value = "";
    showPlan();
  } catch (error) {
    showError(error.message);
  }
});

approveButton.addEventListener("click", async () => {
  const current = plan;
  approveButton.disabled = true;
  planButton.disabled = true;
  planStatus.textContent = "Running... if the target window does not come forward, click it.";
  showError("");
  try {
    const result = await post(`/api/actions/${current.id}/approve`, { step: current.next });
    if (plan === current) {
      plan.next += 1;
      showPlan();
      if (result.window) {
        planStatus.textContent += ` Input went to: ${describeWindow(result.window)}.`;
      }
    }
  } catch (error) {
    if (plan === current) endPlan("Plan cancelled.");
    showError(error.message);
  }
  planButton.disabled = false;
  await loadLog().catch((error) => showError(error.message));
});

stopButton.addEventListener("click", async () => {
  if (plan) endPlan("Stopped. Remaining steps were cancelled.");
  try {
    await post("/api/actions/stop");
  } catch (error) {
    showError(`Stop failed: ${error.message} Move the mouse into a screen corner.`);
  }
});

loadLog().catch((error) => showError(error.message));
