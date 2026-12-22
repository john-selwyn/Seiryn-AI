const messagesBox = document.getElementById("messages");
const list = document.getElementById("conversation-list");
const form = document.getElementById("chat-form");
const input = document.getElementById("input");
const sendButton = document.getElementById("send");
const newChatButton = document.getElementById("new-chat");
const errorBox = document.getElementById("error");

let currentId = null; // null means a new, unsaved chat
let busy = false;     // true while we wait for the server

// Call the backend and turn any failure into a readable error.
async function api(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Cannot reach the Seiryn server. Is it still running?");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    const detail = typeof data?.detail === "string" ? data.detail : null;
    throw new Error(detail || `Something went wrong (error ${response.status}).`);
  }
  return data;
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = !message;
}

function setBusy(value) {
  busy = value;
  sendButton.disabled = value;
  newChatButton.disabled = value;
  list.querySelectorAll("button").forEach((b) => (b.disabled = value));
}

function addMessage(role, text) {
  messagesBox.querySelector(".empty")?.remove();
  const bubble = document.createElement("div");
  bubble.className = `message ${role}`;
  bubble.textContent = text; // textContent never runs HTML from a message
  messagesBox.appendChild(bubble);
  messagesBox.scrollTop = messagesBox.scrollHeight;
  return bubble;
}

function showEmpty() {
  messagesBox.innerHTML = '<p class="empty">How can I help you today?</p>';
}

// Remember the open chat in the address bar so refreshing keeps it.
function setCurrent(id) {
  currentId = id;
  history.replaceState(null, "", id ? `#${id}` : location.pathname);
}

async function loadSidebar() {
  const conversations = await api("/api/conversations");
  list.replaceChildren(
    ...conversations.map((conversation) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = conversation.title;
      button.title = conversation.title;
      button.disabled = busy;
      button.classList.toggle("active", conversation.id === currentId);
      button.addEventListener("click", () => openConversation(conversation.id));
      return button;
    })
  );
}

async function openConversation(id) {
  if (busy) return;
  setBusy(true);
  showError("");
  try {
    const messages = await api(`/api/conversations/${id}/messages`);
    setCurrent(id);
    messagesBox.replaceChildren();
    messages.forEach((m) => addMessage(m.role, m.content));
  } catch (error) {
    setCurrent(null);
    showEmpty();
    showError(error.message);
  }
  await loadSidebar().catch((error) => showError(error.message));
  setBusy(false);
  input.focus();
}

function newChat() {
  if (busy) return;
  setCurrent(null);
  showEmpty();
  showError("");
  list.querySelector(".active")?.classList.remove("active");
  input.focus();
}

async function sendMessage(event) {
  event.preventDefault();
  const text = input.value.trim();
  if (!text || busy) return;

  setBusy(true);
  showError("");
  input.value = "";
  const userBubble = addMessage("user", text);
  const loading = addMessage("assistant loading", "Seiryn is thinking...");

  try {
    const data = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, conversation_id: currentId }),
    });
    loading.remove();
    addMessage("assistant", data.reply);
    setCurrent(data.conversation_id);
    await loadSidebar();
  } catch (error) {
    showError(error.message);
    // If no reply arrived, nothing was saved: give the text back to retry.
    if (loading.isConnected) {
      loading.remove();
      userBubble.remove();
      input.value = input.value || text;
      if (!messagesBox.children.length) showEmpty();
    }
  }
  setBusy(false);
  input.focus();
}

form.addEventListener("submit", sendMessage);
newChatButton.addEventListener("click", newChat);
input.addEventListener("keydown", (event) => {
  // Enter sends, Shift+Enter adds a new line.
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

async function start() {
  const savedId = Number(location.hash.slice(1));
  if (savedId) {
    await openConversation(savedId);
  } else {
    showEmpty();
    await loadSidebar().catch((error) => showError(error.message));
  }
}

start();
