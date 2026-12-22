// AI agent panel. Uses post() and loadLog() from actions.js.
const agentBox = document.getElementById("agent");
const agentStatus = document.getElementById("agent-status");
const agentView = document.getElementById("agent-view");
const agentImage = document.getElementById("agent-image");
const agentMarker = document.getElementById("agent-marker");
const agentApprove = document.getElementById("agent-approve");
const agentButton = document.getElementById("agent-button");

let proposal = null;
let agentRun = 0; // changes on start and stop, so late replies are ignored

function showProposal(state) {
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
  };
  agentStatus.textContent = messages[state.status];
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

agentButton.addEventListener("click", () => {
  const goal = input.value.trim();
  if (!goal) return showError("Type a task for the AI agent in the message box first.");
  input.value = "";
  agentView.hidden = true;
  agentRequest("/api/agent/start", { goal },
    "Switch to the window the AI should see. Capturing in 3 seconds, then thinking (can take minutes).");
});

agentApprove.addEventListener("click", () => {
  agentView.hidden = true;
  agentRequest(`/api/agent/${proposal.id}/approve`, { step: proposal.step },
    "Click the target window within 3 seconds (not needed for Open Notepad or Wait). Stay there a moment, then return.");
});

stopButton.addEventListener("click", () => {
  if (agentBox.hidden) return;
  agentRun++;
  agentApprove.hidden = true;
  agentView.hidden = true;
  agentButton.disabled = false;
  agentStatus.textContent = "Agent stopped.";
});
