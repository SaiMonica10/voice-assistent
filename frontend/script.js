// JARVIS web UI: shows live status + conversation, and lets you type to JARVIS.
// Protocol (WebSocket /ws): receives {type:"status"|"message", ...}, sends {type:"user_text", text}.

const STATES = {
    listening:    { label: "LISTENING...",  status: "Microphone Active" },
    thinking:     { label: "PROCESSING...", status: "Brain Active" },
    speaking:     { label: "SPEAKING...",   status: "Speaker Active" },
    initializing: { label: "INITIALIZING",  status: "Waking up..." },
    idle:         { label: "STANDBY",       status: "Ready" },
};

const statusText = document.getElementById("status-text");
const stateLabel = document.getElementById("state-label");
const chatLog = document.getElementById("chat-log");
const form = document.getElementById("chat-form");
const input = document.getElementById("chat-text");
const sendButton = document.getElementById("chat-send");

// Access token (needed when JARVIS is reachable from other devices):
// open the page once as /?token=XYZ, it is remembered on this device.
const urlToken = new URLSearchParams(location.search).get("token");
if (urlToken) {
    localStorage.setItem("jarvis-token", urlToken);
    history.replaceState(null, "", location.pathname);
}
const token = localStorage.getItem("jarvis-token") || "";

let ws = null;
let retryDelay = 1000;

function connect() {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${scheme}://${location.host}/ws?token=${encodeURIComponent(token)}`);

    ws.onopen = () => {
        retryDelay = 1000;
        chatLog.replaceChildren();   // the server resends recent history
        setInputEnabled(true);
    };

    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === "status") updateState(data.status);
        else if (data.type === "message") appendMessage(data.role, data.text);
    };

    ws.onclose = (event) => {
        setInputEnabled(false);
        updateState("idle");
        if (event.code === 4401) {
            statusText.textContent = "Access denied: open this page with ?token=YOUR_TOKEN";
            return;
        }
        statusText.textContent = "Offline. Reconnecting...";
        setTimeout(connect, retryDelay);
        retryDelay = Math.min(retryDelay * 2, 15000);
    };
}

function updateState(status) {
    const state = STATES[status] || STATES.idle;
    document.body.className = `state-${status in STATES && status !== "initializing" ? status : "idle"}`;
    stateLabel.textContent = state.label;
    statusText.textContent = state.status;
}

function appendMessage(role, text) {
    const msg = document.createElement("div");
    msg.className = `msg ${role}`;
    msg.textContent = text;
    chatLog.appendChild(msg);
    chatLog.scrollTop = chatLog.scrollHeight;
}

function setInputEnabled(enabled) {
    input.disabled = !enabled;
    sendButton.disabled = !enabled;
}

form.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text || !ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: "user_text", text }));
    input.value = "";
});

connect();
