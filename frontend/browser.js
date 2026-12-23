// Browser actions use a separate temporary session.
const browserValue = document.getElementById("browser-value");
const browserLabel = document.getElementById("browser-label");
const browserText = document.getElementById("browser-text");
const browserOutput = document.getElementById("browser-output");
const browserConfirm = document.getElementById("browser-confirm");
let browserToken = "";
let browserRun = 0;

async function browserAction(action) {
  const run = ++browserRun;
  const token = browserToken;
  browserToken = "";
  browserConfirm.hidden = true;
  const value = action === "fill" ? browserText.value : browserValue.value;
  browserOutput.textContent = "Working...";
  try {
    const state = await post("/api/browser/action", {
      action, value, label: browserLabel.value, token,
    });
    if (run !== browserRun) return;
    if (state.confirmation) {
      browserToken = state.confirmation;
      browserConfirm.hidden = false;
      browserOutput.textContent = `Confirm submitting "${state.button}" on ${state.url}?`;
    } else if (state.closed) {
      browserOutput.textContent = "Browser closed.";
    } else {
      const tabs = state.tabs.map(t => `${t.index}: ${t.url}`).join("\n");
      const links = state.links.map((l, i) => `${i}: ${l.name} — ${l.url}`).join("\n");
      browserOutput.textContent = `${state.title}\n${state.url}\nTabs\n${tabs}\nLinks\n${links}\n\n${state.text}`;
    }
  } catch (error) {
    if (run === browserRun) browserOutput.textContent = error.message;
  }
}

document.querySelectorAll("[data-browser]").forEach(button => {
  button.addEventListener("click", () => browserAction(button.dataset.browser));
});
browserConfirm.addEventListener("click", () => {
  if (browserToken) browserAction("submit");
});
stopButton.addEventListener("click", () => {
  browserRun++;
  browserToken = "";
  browserConfirm.hidden = true;
  browserOutput.textContent = "Browser stopped.";
});


document.getElementById("browser-research").addEventListener("click", async () => {
  const query = browserValue.value.trim();
  if (!query) return;
  const run = ++browserRun;
  browserToken = "";
  browserConfirm.hidden = true;
  browserOutput.textContent = "Searching and reading sources...";
  try {
    const result = await post("/api/browser/research", { query });
    if (run === browserRun) {
      browserOutput.textContent = result.summary + " · " + result.elapsed_seconds + "s\nSources\n" + result.sources.join("\n");
    }
  } catch (error) {
    if (run === browserRun) browserOutput.textContent = error.message;
  }
});

document.getElementById("browser-notepad").addEventListener("click", async () => {
  const query = browserValue.value.trim();
  if (!query) return;
  const run = ++browserRun;
  browserToken = "";
  browserConfirm.hidden = true;
  browserOutput.textContent = "Researching, then typing into a blank Notepad tab...";
  try {
    const result = await post("/api/browser/research-notepad", { query });
    if (run === browserRun) {
      browserOutput.textContent = result.message + "\n\nNote\n" + result.note +
        "\nSources\n" + result.sources.join("\n");
    }
  } catch (error) {
    if (run === browserRun) browserOutput.textContent = error.message;
  }
});
