// AI agent panel. Uses post() and loadLog() from actions.js.
const agentBox = document.getElementById("agent");
const agentStatus = document.getElementById("agent-status");
const agentView = document.getElementById("agent-view");
const agentImage = document.getElementById("agent-image");
const agentMarker = document.getElementById("agent-marker");
const agentApprove = document.getElementById("agent-approve");
const agentButton = document.getElementById("agent-button");
const plannedButton = document.getElementById("planned-button");

let proposal = null;
let agentRun = 0; // changes on start and stop, so late replies are ignored

function showProposal(state) {
  if (state.status === "stopped") {
    agentStatus.textContent = state.message || "Agent stopped.";
    agentView.hidden = true;
    agentApprove.hidden = true;
    return;
  }
  if (state.status === "fallback") {
    agentStatus.textContent = state.message;
    agentView.hidden = true;
    agentApprove.hidden = true;
    plan = state.plan; // shown and approved in the PC action panel
    showPlan();
    return;
  }
  proposal = state;
  agentImage.src = `data:image/png;base64,${state.image}`;
  agentView.hidden = false;
  const action = state.action;
  agentMarker.hidden = action?.kind !== "click";
  if (action?.kind === "click") {
    agentMarker.style.left = `${(action.image_x / state.image_size[0]) * 100}%`;
    agentMarker.style.top = `${(action.image_y / state.image_size[1]) * 100}%`;
  }
  const messages = {
    waiting: `Step ${state.step + 1} of ${state.max_steps}: ${action?.label}. Why: ${state.reason}`,
    done: `The AI says the task is complete. Check the screenshot. ${state.reason}`,
    limit: "Stopped: step limit reached.",
    invalid: "Agent stopped: the model gave two invalid answers. Nothing was run.",
    unverified: "Finished, but not verified.",
  };
  let details = `\nScreenshot window: ${describeWindow(state.window)}`;
  if (state.input_window) details += `\nInput went to: ${describeWindow(state.input_window)}`;
  if (state.schema_error) {
    details += `\nStructured output failed, so it was asked without it: ${state.schema_error}`;
  }
  if (state.check && state.check !== state.message) details = `\n${state.check}${details}`;
  if (state.recovery_note) details = `\n${state.recovery_note}${details}`;
  state.rejected.forEach((attempt, index) => {
    details += `\nRejected answer ${index + 1}: ${attempt.answer}\nProblem: ${attempt.error}`;
  });
  // The Notepad workflow sends its own message.
  const planDetails = state.milestones
    ? "\nTask plan:\n" + state.milestones.map((step, index) => {
        const marker = index < state.milestone_index ? "✓" : index === state.milestone_index ? "→" : "·";
        return `${marker} ${index + 1}. ${step}`;
      }).join("\n")
    : "";
  agentStatus.textContent = (state.message || messages[state.status]) + planDetails + details;
  agentApprove.hidden = state.status !== "waiting";
}

async function agentRequest(path, body, waitingText) {
  const run = ++agentRun;
  agentBox.hidden = false;
  agentApprove.hidden = true;
  agentButton.disabled = true;
  agentStatus.textContent = waitingText;
  showError("");
  try {
    const state = await post(path, body);
    if (run === agentRun) showProposal(state);
  } catch (error) {
    if (run === agentRun) {
      agentStatus.textContent = "Agent stopped.";
      showError(error.message);
    }
  }
  if (run === agentRun) agentButton.disabled = false;
  await loadLog().catch((error) => showError(error.message));
}

// One click authorizes the task. Each subsequent step still goes through
// server-side validation and the same stop controls.
async function runAgent(planned = false) {
  const goal = input.value.trim();
  if (!goal) return showError("Type a task for the AI agent in the message box first.");
  const run = ++agentRun;
  input.value = "";
  agentBox.hidden = false;
  agentView.hidden = true;
  agentApprove.hidden = true;
  agentButton.disabled = true;
  plannedButton.disabled = true;
  agentStatus.textContent = planned ? "Creating task plan..." : "Starting autonomous task...";
  showError("");
  const runId = planned ? crypto.randomUUID() : null;
  const poll = planned ? setInterval(async () => {
    if (run !== agentRun) { clearInterval(poll); return; }
    try {
      const progress = await post("/api/agent/progress", { run_id: runId });
      if (run === agentRun && progress.status === "running") {
        agentStatus.textContent = progress.events.join("\n");
      }
    } catch (_) { /* Progress is optional. */ }
  }, 1000) : null;
  try {
    let state = await post(planned ? "/api/agent/planned/start" : "/api/agent/autonomous/start",
      planned ? { goal, run_id: runId } : { goal });
    if (poll) clearInterval(poll);
    while (run === agentRun) {
      if (state.status === "tool_done") {
        agentStatus.textContent = state.message + (state.sources ? "\nSources\n" + state.sources.join("\n") : "");
        break;
      }
      if (state.status === "unified_done") {
        agentStatus.textContent = state.message + "\nNote\n" + state.note +
          "\nSources\n" + state.sources.join("\n");
        break;
      }
      showProposal(state);
      agentApprove.hidden = true;
      if (state.status !== "waiting") break;
      agentStatus.textContent = "Running automatically. " + agentStatus.textContent;
      state = await post(`/api/agent/${state.id}/advance`, { step: state.step });
      await loadLog().catch(() => {});
    }
  } catch (error) {
    if (run === agentRun) {
      agentStatus.textContent = "Agent stopped.";
      showError(error.message);
    }
  } finally {
    if (poll) clearInterval(poll);
    if (run === agentRun) {
      agentButton.disabled = false;
      plannedButton.disabled = false;
      await loadLog().catch((error) => showError(error.message));
    }
  }
}

agentButton.addEventListener("click", () => runAgent(false));
plannedButton.addEventListener("click", () => runAgent(true));

agentApprove.addEventListener("click", () => {
  agentView.hidden = true;
  agentRequest(`/api/agent/${proposal.id}/approve`, { step: proposal.step },
    "Working... Notepad comes forward by itself. For another program, click it within 10 seconds.");
});

stopButton.addEventListener("click", () => {
  if (agentBox.hidden) return;
  agentRun++;
  agentApprove.hidden = true;
  agentView.hidden = true;
  agentButton.disabled = false;
  plannedButton.disabled = false;
  agentStatus.textContent = "Agent stopped.";
});

