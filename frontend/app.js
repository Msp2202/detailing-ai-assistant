"use strict";

const form = document.querySelector("#chat-form");
const input = document.querySelector("#message");
const conversation = document.querySelector("#conversation");
const messages = document.querySelector("#messages");
const typing = document.querySelector("#typing");
const feedback = document.querySelector("#feedback");
const errorText = document.querySelector("#error-text");
const retry = document.querySelector("#retry");
const infoButton = document.querySelector("#info-button");
const info = document.querySelector("#project-info");
const directions = [...document.querySelectorAll("[data-direction]")];
const sendControls = [...directions, form.querySelector("[type=submit]"), retry];
const clock = new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit" });
let sessionId;
let pending = false;
let failedMessage;

function appendBoldText(element, text) {
  let offset = 0;
  for (const match of text.matchAll(/\*\*([^*\n]+)\*\*|__([^_\n]+)__/g)) {
    element.append(text.slice(offset, match.index));
    const strong = document.createElement("strong");
    strong.textContent = match[1] ?? match[2];
    element.append(strong);
    offset = match.index + match[0].length;
  }
  element.append(text.slice(offset));
}

function renderAssistantMessage(bubble, text) {
  let block;
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) {
      block = undefined;
      continue;
    }
    const item = /^\s*(?:([-+*])|(\d{1,9})[.)])\s+(.+)$/.exec(line);
    const tag = item ? (item[2] ? "OL" : "UL") : "P";
    if (block?.tagName !== tag) {
      block = document.createElement(tag);
      if (tag === "OL") block.start = Number(item[2]);
      bubble.append(block);
    }
    if (item) {
      const entry = document.createElement("li");
      appendBoldText(entry, item[3]);
      block.append(entry);
    } else {
      if (block.hasChildNodes()) block.append("\n");
      appendBoldText(block, line);
    }
  }
}

function addMessage(role, text) {
  const entry = document.createElement("div");
  entry.className = `message ${role}`;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  if (role === "assistant") renderAssistantMessage(bubble, text);
  else bubble.textContent = text;
  const time = document.createElement("time");
  const now = new Date();
  time.dateTime = now.toISOString();
  time.textContent = clock.format(now);
  entry.append(bubble, time);
  messages.append(entry);
  conversation.scrollTop = conversation.scrollHeight;
}

function showAvailability(available) {
  document.querySelector("#availability").dataset.online = String(available);
  document.querySelector("#status-text").textContent = available
    ? "Онлайн · AI-чат доступен"
    : "AI-чат недоступен";
}

async function checkAvailability() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    showAvailability(response.ok && (await response.json()).available === true);
  } catch {
    showAvailability(false);
  }
}

async function send(message, isRetry = false) {
  if (pending || !message) return;
  pending = true;
  for (const control of sendControls) control.disabled = true;
  failedMessage = undefined;
  feedback.hidden = true;
  if (!isRetry) addMessage("user", message);
  typing.hidden = false;
  conversation.scrollTop = conversation.scrollHeight;

  let failure = "Не удалось получить ответ. Повторите запрос.";
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, session_id: sessionId }),
      signal: AbortSignal.timeout(70000),
    });
    const data = await response.json();
    if (!response.ok) {
      if (typeof data.error?.message === "string") failure = data.error.message;
      if (data.error?.code === "SESSION_EXPIRED") {
        sessionId = undefined;
        failure = "Контекст диалога очищен. Повторите запрос, чтобы начать новый диалог.";
      }
      if (response.status === 503 && data.error?.code === "LLM_UNAVAILABLE") {
        showAvailability(false);
      }
      throw new Error();
    }
    if (typeof data.session_id !== "string" || typeof data.reply !== "string" || !data.reply.trim()) {
      throw new Error();
    }
    sessionId = data.session_id;
    addMessage("assistant", data.reply);
    showAvailability(true);
  } catch {
    failedMessage = message;
    errorText.textContent = failure;
    feedback.hidden = false;
  } finally {
    typing.hidden = true;
    pending = false;
    for (const control of sendControls) control.disabled = false;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (pending || !message) return;
  input.value = "";
  void send(message);
});

for (const button of directions) {
  button.addEventListener("click", () => {
    void send(`Расскажите о трёх услугах направления «${button.dataset.direction}».`);
  });
}

retry.addEventListener("click", () => { void send(failedMessage, true); });
infoButton.addEventListener("click", () => info.showModal());
info.addEventListener("close", () => infoButton.focus());

addMessage("assistant", "Здравствуйте! Помогу подобрать уход за вашим автомобилем. Какая услуга вас интересует?");
void checkAvailability();
