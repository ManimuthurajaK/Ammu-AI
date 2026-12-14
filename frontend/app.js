import { CommitStrategy, RealtimeEvents, Scribe } from "@elevenlabs/client";

const $ = (selector) => document.querySelector(selector);
const tokenInput = $("#api-token");
const status = $("#status");
const liveTranscript = $("#live-transcript");
const messageList = $("#messages");
const savedItemsList = $("#saved-items");
const audioPlayer = $("#audio-player");
const STORAGE_KEY = "ammu.saved-items.v1";
const speechConstraints = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
};

let apiToken = "";
let connection = null;
let wantsListening = false;
let reconnectAttempts = 0;
let reconnectTimer = null;
let speaking = false;
let processing = false;
let pendingTranscripts = [];
let history = [];
let currentObjectUrl = null;

function setStatus(text, state = "") {
  status.textContent = text;
  status.dataset.state = state;
}

function showError(message) {
  liveTranscript.textContent = message;
  setStatus("Needs attention", "error");
}

function addMessage(role, text, action = null) {
  const item = document.createElement("li");
  item.className = `message ${role}`;
  item.textContent = text;
  if (action) addAction(item, action);
  messageList.append(item);
  messageList.scrollTop = messageList.scrollHeight;
  return item;
}

function addAction(container, action) {
  if (action.type === "open_url") {
    const link = document.createElement("a");
    link.className = "action";
    link.href = action.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = "Open link";
    container.append(link);
    return;
  }
  if (action.type !== "save_note" && action.type !== "save_reminder") return;
  const button = document.createElement("button");
  button.className = "action";
  button.type = "button";
  button.textContent = action.type === "save_note" ? "Save note" : "Save reminder";
  button.addEventListener("click", () => {
    const saved = loadSavedItems();
    if (!writeSavedItems([{
      ...action,
      id: crypto.randomUUID(),
      createdAt: new Date().toISOString(),
    }, ...saved])) return;
    button.disabled = true;
    button.textContent = "Saved on this device";
    if (action.type === "save_reminder") scheduleReminders();
    void speakText("Saved.");
  }, { once: true });
  container.append(button);
}

function loadSavedItems() {
  let stored;
  try {
    stored = localStorage.getItem(STORAGE_KEY);
  } catch (error) {
    console.error("Could not read Ammu browser storage.", error);
    showError("Browser storage is unavailable. Check your browser privacy settings.");
    return [];
  }
  try {
    const parsed = JSON.parse(stored || "[]");
    if (Array.isArray(parsed)) return parsed;
    showError("Saved browser data has an unexpected format.");
  } catch (error) {
    if (!(error instanceof SyntaxError)) throw error;
    console.error("Ammu browser storage contains invalid JSON.", error);
    showError("Saved browser data could not be read. Clear Ammu's saved data and try again.");
  }
  return [];
}

function writeSavedItems(items) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
  } catch (error) {
    console.error("Could not save an Ammu item in browser storage.", error);
    showError("Could not save this item. Check available browser storage.");
    return false;
  }
  renderSavedItems();
  return true;
}

function renderSavedItems() {
  savedItemsList.replaceChildren();
  for (const item of loadSavedItems()) {
    const row = document.createElement("li");
    row.className = "saved-item";
    const text = document.createElement("span");
    text.textContent = item.type === "save_note" ? `${item.title}: ${item.content}` : item.title;
    row.append(text);
    if (item.type === "save_reminder") {
      const time = document.createElement("time");
      time.dateTime = item.due_at;
      time.textContent = new Date(item.due_at).toLocaleString();
      row.append(time);
    }
    savedItemsList.append(row);
  }
}

async function apiRequest(path, body) {
  if (!apiToken) throw new Error("Enter your Ammu API token first.");
  const response = await fetch(path, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    let payload = null;
    try {
      payload = await response.json();
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
      console.warn("Ammu API returned a non-JSON error response.");
    }
    const detail = typeof payload?.detail === "string"
      ? payload.detail
      : `Request failed (${response.status}).`;
    throw new Error(detail);
  }
  return response;
}

function friendlyMicrophoneError(error) {
  if (error?.name === "NotAllowedError" || error?.name === "SecurityError") {
    return "Microphone permission is blocked. Allow microphone access for this site in your browser settings, then reload.";
  }
  if (error?.name === "NotFoundError" || error?.name === "DevicesNotFoundError") {
    return "No microphone was found. Connect or enable a microphone, then try again.";
  }
  if (error?.name === "NotReadableError" || error?.name === "TrackStartError") {
    return "The microphone is busy or unavailable. Close other apps using it and try again.";
  }
  if (error?.name === "OverconstrainedError") {
    return "This microphone does not support the requested audio settings. Check the browser and device permissions.";
  }
  return error?.message || "Could not start the microphone. Check HTTPS and browser microphone permissions.";
}

async function preflightMicrophone() {
  if (!window.isSecureContext) {
    throw new Error("Microphone access requires HTTPS. Use the deployed HTTPS address or localhost for development.");
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error("This browser does not support microphone capture. Update it or use current Safari/Chrome.");
  }
  const stream = await navigator.mediaDevices.getUserMedia({ audio: speechConstraints });
  stream.getTracks().forEach((track) => track.stop());
}

async function openScribeConnection() {
  const tokenResponse = await apiRequest("/api/scribe-token", {});
  const { token } = await tokenResponse.json();
  if (!token) throw new Error("The transcription service did not return a session token.");
  const session = Scribe.connect({
    token,
    modelId: "scribe_v3_live",
    secondaryLanguages: ["tam"],
    includeLanguageDetection: true,
    keyterms: ["Ammu", "Tanglish", "Tamil"],
    noVerbatim: true,
    microphone: speechConstraints,
    commitStrategy: CommitStrategy.VAD,
  });
  connection = session;
  session.on(RealtimeEvents.OPEN, () => {
    if (connection !== session) return;
    $("#start").disabled = true;
    $("#stop").disabled = false;
    $(".voice-orb").dataset.active = "true";
    setStatus("Listening", "active");
    liveTranscript.textContent = "Listening…";
  });
  session.on(RealtimeEvents.PARTIAL_TRANSCRIPT, (data) => {
    if (connection === session && !speaking && data.text) {
      liveTranscript.textContent = data.text;
    }
  });
  session.on(RealtimeEvents.COMMITTED_TRANSCRIPT, (data) => {
    if (connection === session && data.text) queueTranscript(data.text);
  });
  session.on(RealtimeEvents.ERROR, (error) => {
    if (connection === session) showError(friendlyMicrophoneError(error));
  });
  session.on(RealtimeEvents.CLOSE, () => {
    if (connection !== session) return;
    connection = null;
    if (!wantsListening) {
      setStatus("Disconnected");
      return;
    }
    reconnectAttempts += 1;
    if (reconnectAttempts > 3) {
      wantsListening = false;
      $("#start").disabled = false;
      $("#stop").disabled = true;
      $(".voice-orb").dataset.active = "false";
      showError("Voice connection kept dropping. Check your network, then tap Start to reconnect.");
      return;
    }
    setStatus(`Reconnecting (${reconnectAttempts}/3)…`);
    reconnectTimer = window.setTimeout(() => {
      void openScribeConnection().catch((error) => {
        wantsListening = false;
        $("#start").disabled = false;
        $("#stop").disabled = true;
        $(".voice-orb").dataset.active = "false";
        showError(error.message || "Could not reconnect to speech recognition.");
      });
    }, reconnectAttempts * 1_000);
  });
}

async function startConversation() {
  try {
    if (!apiToken) throw new Error("Enter your Ammu API token and tap Use token.");
    setStatus("Requesting microphone…");
    await preflightMicrophone();
    wantsListening = true;
    reconnectAttempts = 0;
    $("#start").disabled = true;
    $("#stop").disabled = false;
    setStatus("Connecting…");
    await openScribeConnection();
  } catch (error) {
    wantsListening = false;
    $("#start").disabled = false;
    $("#stop").disabled = true;
    setStatus("Not connected", "error");
    showError(friendlyMicrophoneError(error));
  }
}

function stopConversation() {
  wantsListening = false;
  if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
  reconnectTimer = null;
  const activeConnection = connection;
  connection = null;
  if (activeConnection) activeConnection.close();
  pendingTranscripts = [];
  $("#start").disabled = false;
  $("#stop").disabled = true;
  $(".voice-orb").dataset.active = "false";
  setStatus("Not connected");
  liveTranscript.textContent = "Conversation stopped.";
}

function queueTranscript(text) {
  const transcript = text.trim();
  if (!transcript || speaking) return;
  pendingTranscripts.push(transcript);
  void processQueue();
}

async function processQueue() {
  if (processing || !pendingTranscripts.length) return;
  processing = true;
  const text = pendingTranscripts.shift();
  try {
    addMessage("user", text);
    history.push({ role: "user", content: text });
    history = history.slice(-10);
    setStatus("Thinking…");
    const response = await apiRequest("/api/assistant", {
      text,
      history: history.slice(0, -1),
      local_time: new Intl.DateTimeFormat().resolvedOptions().timeZone
        ? `${new Date().toISOString()} ${new Intl.DateTimeFormat().resolvedOptions().timeZone}`
        : new Date().toISOString(),
    });
    const result = await response.json();
    addMessage("assistant", result.reply, result.action);
    history.push({ role: "assistant", content: result.reply });
    history = history.slice(-10);
    liveTranscript.textContent = result.reply;
    await speakText(result.reply);
  } catch (error) {
    showError(error.message || "Ammu could not complete that request.");
  } finally {
    processing = false;
    if (connection) setStatus("Listening", "active");
    if (pendingTranscripts.length) void processQueue();
  }
}

async function speakText(text) {
  if (!text) return;
  speaking = true;
  setStatus("Ammu is speaking", "active");
  try {
    const response = await apiRequest("/api/tts", { text });
    const audio = await response.blob();
    if (currentObjectUrl) URL.revokeObjectURL(currentObjectUrl);
    currentObjectUrl = URL.createObjectURL(audio);
    audioPlayer.src = currentObjectUrl;
    audioPlayer.hidden = false;
    await audioPlayer.play();
    await new Promise((resolve) => {
      audioPlayer.addEventListener("ended", resolve, { once: true });
      audioPlayer.addEventListener("error", resolve, { once: true });
    });
  } catch (error) {
    if (error.name === "NotAllowedError") {
      liveTranscript.textContent = `${text} (Tap play on the audio control if playback was blocked.)`;
      audioPlayer.controls = true;
    } else {
      liveTranscript.textContent = `${text} (Voice playback failed: ${error.message})`;
    }
  } finally {
    speaking = false;
    if (connection) setStatus("Listening", "active");
  }
}

function scheduleReminders() {
  const now = Date.now();
  const saved = loadSavedItems();
  let changed = false;
  for (const item of saved) {
    if (item.type !== "save_reminder" || item.notifiedAt) continue;
    const due = Date.parse(item.due_at);
    if (!Number.isFinite(due) || due > now) continue;
    item.notifiedAt = new Date(now).toISOString();
    changed = true;
    if ("Notification" in window && Notification.permission === "granted") {
      new Notification("Ammu reminder", { body: item.title });
    } else {
      liveTranscript.textContent = `Reminder: ${item.title}`;
      void speakText(`Reminder: ${item.title}`);
    }
  }
  if (changed) writeSavedItems(saved);
}

$("#save-token").addEventListener("click", () => {
  apiToken = tokenInput.value.trim();
  liveTranscript.textContent = apiToken ? "Token ready for this tab." : "Enter your Ammu API token.";
});
$("#start").addEventListener("click", () => void startConversation());
$("#stop").addEventListener("click", stopConversation);
$("#text-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("#text-input").value.trim();
  if (!text) return;
  $("#text-input").value = "";
  queueTranscript(text);
});
$("#enable-notifications").addEventListener("click", async () => {
  if (!("Notification" in window)) {
    liveTranscript.textContent = "This browser does not support notifications.";
    return;
  }
  const permission = await Notification.requestPermission();
  liveTranscript.textContent = permission === "granted"
    ? "Notifications enabled for reminders while browser rules allow them."
    : "Notifications were not allowed. Reminders will show while the app is open.";
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden && connection) stopConversation();
});
window.addEventListener("beforeunload", () => {
  if (connection) connection.close();
  if (currentObjectUrl) URL.revokeObjectURL(currentObjectUrl);
});
renderSavedItems();
scheduleReminders();
window.setInterval(scheduleReminders, 30_000);
