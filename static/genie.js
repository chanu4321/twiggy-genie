// Genie's chat page: sends a message, reads the streamed events, and draws them.
// Every piece of text is set with textContent, so nothing from a tool or the model runs as HTML.

const log = document.getElementById("log");
const form = document.getElementById("ask");
const input = document.getElementById("message");
const cartBox = document.getElementById("cart");
const trackCard = document.getElementById("tracking");
const trackBox = document.getElementById("track");
const usage = document.getElementById("usage");
const STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
let busy = false;
let tracker = null;
let spokenTurn = false;  // the last message was spoken, so read Genie's answer aloud

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function scroll() { log.scrollTop = log.scrollHeight; }

function say(role, text) {
  const node = el("div", "msg " + role, text);
  log.appendChild(node);
  scroll();
  return node;
}

function rupees(n) { return "Rs " + n; }

function drawCart(cart) {
  cartBox.textContent = "";
  if (!cart || !cart.lines || cart.lines.length === 0) {
    cartBox.textContent = "Empty";
    cartBox.className = "muted";
    return;
  }
  cartBox.className = "";
  cartBox.appendChild(el("div", "muted", cart.restaurant_name));
  for (const line of cart.lines) {
    const row = el("div", "line");
    row.appendChild(el("span", "", line.qty + " × " + line.name));
    row.appendChild(el("span", "", rupees(line.line_total)));
    cartBox.appendChild(row);
  }
  const total = el("div", "line");
  total.appendChild(el("strong", "", "Total"));
  total.appendChild(el("strong", "", rupees(cart.total)));
  cartBox.appendChild(total);
  if (cart.eta_min) cartBox.appendChild(el("div", "muted", "About " + cart.eta_min + " min"));
  const words = {
    OVER_BUDGET: (w) => "Over your budget of " + rupees(w.budget),
    HIGH_VALUE: () => "Above Rs 2,000: needs a second yes",
    OTHER_CITY: (w) => "This restaurant is in " + w.restaurant_city,
  };
  for (const w of cart.warnings || []) {
    const say = words[w.warning];
    cartBox.appendChild(el("div", "warn", say ? say(w) : (w.warning || w.error)));
  }
}

function drawTool(ev) {
  const box = el("details", "tool" + (ev.is_error ? " fail" : ""));
  const who = ev.by === "you" ? " (your confirm)" : "";
  const label = ev.is_error ? " refused: " + ((ev.output && ev.output.error) || "error") : "";
  box.appendChild(el("summary", "", "🔧 " + ev.name + who + label + " · " + ev.ms + " ms"));
  box.appendChild(el("div", "muted", "input"));
  box.appendChild(el("pre", "", JSON.stringify(ev.input, null, 2)));
  box.appendChild(el("div", "muted", "output"));
  box.appendChild(el("pre", "", JSON.stringify(ev.output, null, 2)));
  log.appendChild(box);
  scroll();
}

function drawPreview(p) {
  const box = el("div", "preview");
  box.appendChild(el("strong", "", "Confirm your order"));
  for (const line of p.cart.lines) box.appendChild(el("div", "line", line.qty + " × " + line.name + " · " + rupees(line.line_total)));
  box.appendChild(el("div", "", "Total " + rupees(p.total) + " · about " + p.eta_min + " min"));
  if (p.needs_high_value_ack) box.appendChild(el("div", "warn", "Above Rs 2,000: you'll be asked twice."));
  const yes = el("button", "", "Confirm");
  const no = el("button", "quiet", "Not now");
  yes.type = no.type = "button";
  yes.onclick = () => send("", p.confirmation_id);
  no.onclick = () => send("no");
  box.appendChild(yes);
  box.appendChild(no);
  log.appendChild(box);
  scroll();
}

function drawStatus(order) {
  trackCard.hidden = false;
  trackBox.textContent = "";
  trackBox.appendChild(el("div", "", "#" + order.order_id + " · " + order.restaurant_name));
  const list = el("ul", "steps");
  if (order.status === "CANCELLED") {
    list.appendChild(el("li", "now", "Cancelled"));
  } else {
    const at = STEPS.indexOf(order.status);
    STEPS.forEach((s, i) => list.appendChild(el("li", i < at ? "done" : i === at ? "now" : "", s.replaceAll("_", " ").toLowerCase())));
  }
  trackBox.appendChild(list);
  if (order.status !== "DELIVERED" && order.status !== "CANCELLED") {
    trackBox.appendChild(el("div", "muted", "About " + order.eta_minutes_left + " min left"));
  }
}

function track(orderId) {
  if (tracker) tracker.close();
  tracker = new EventSource("/genie/track/" + orderId);
  tracker.onmessage = (msg) => {
    const ev = JSON.parse(msg.data);
    if (ev.type === "status") {
      drawStatus(ev.order);
      if (ev.order.status !== "PLACED") say("genie", "Order #" + ev.order.order_id + ": " + ev.order.status.replaceAll("_", " ").toLowerCase());
    }
    if (ev.type === "end" || ev.type === "error") { tracker.close(); tracker = null; }
  };
}

// The model is asked for plain text but sometimes answers in Markdown. Turn that into readable lines:
// tables become "a, b, c" rows, and bold, headings and code marks are dropped.
function plain(text) {
  return text.split("\n").filter((line) => !/^\s*\|?\s*:?-{3,}/.test(line))
    .map((line) => /^\s*\|.*\|\s*$/.test(line)
      ? "- " + line.trim().slice(1, -1).split("|").map((c) => c.trim()).filter(Boolean).join(", ")
      : line)
    .join("\n").replace(/\*\*|__|`/g, "").replace(/^#+\s*/gm, "");
}

async function send(text, confirmId, spoken) {
  if (busy) return;
  busy = true;
  spokenTurn = Boolean(spoken);
  let answer = "";
  if (text) say("user", text);
  else if (confirmId) say("user", "Confirm");
  // A visible sign that the message went and Genie is working: the model can take a while to answer.
  const thinking = say("genie thinking", "Genie is thinking…");
  form.classList.add("busy");
  let reply = null;
  try {
    const res = await fetch("/genie/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text || "", confirm_id: confirmId || null }),
    });
    if (res.status === 401) { window.location = "/login"; return; }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let cut;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        const chunk = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        if (!chunk.startsWith("data: ")) continue;
        const ev = JSON.parse(chunk.slice(6));
        thinking.textContent = ev.type === "tool" ? "Genie is checking Twiggy…" : "Genie is thinking…";
        log.appendChild(thinking);  // keep the sign at the bottom, under the newest card
        if (ev.type === "text") {
          if (!reply) reply = say("genie", "");
          reply.textContent += ev.text;
          answer += ev.text;
          scroll();
        } else if (ev.type === "tool") { drawTool(ev); reply = null; }
        else if (ev.type === "cart") drawCart(ev.cart);
        else if (ev.type === "preview") { drawPreview(ev.preview); reply = null; }
        else if (ev.type === "high_value") reply = null;
        else if (ev.type === "order") { drawCart(null); drawStatus(ev.order); track(ev.order.order_id); reply = null; }
        else if (ev.type === "error") say("error", ev.message);
      }
    }
  } catch (err) {
    say("error", "Connection lost. Loading your saved chat…");
    setTimeout(reloadChat, 3000);  // the turn may have finished on the server; show what was saved
  } finally {
    thinking.remove();
    form.classList.remove("busy");
    busy = false;
    refreshUsage();
    if (reply && answer) reply.textContent = plain(reply.textContent);
    if (spokenTurn && answer) speak(plain(answer));
  }
}

// Voice: the browser's own speech recognition turns speech into the same text a typed message
// would be, so it goes through the same checks. An order still needs a yes that the server's
// confirmation gate accepts, or a Confirm tap; voice adds no way around that.
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const mic = document.getElementById("mic");
const voiceNote = document.getElementById("voice-note");
const heard = document.getElementById("heard");
const MIN_CONFIDENCE = 0.6;  // below this the words stay in the box for you to check and send

function speak(text) {
  if (!window.speechSynthesis) return;
  const line = new SpeechSynthesisUtterance(text.replace(/\bRs\.? ?/g, "rupees ").slice(0, 600));
  line.lang = "en-IN";
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(line);
}

if (Recognition) {
  const rec = new Recognition();
  rec.lang = "en-IN";  // Indian English, which also catches most Hinglish
  rec.interimResults = true;
  let listening = false;
  rec.onresult = (e) => {
    const result = e.results[e.results.length - 1];
    const text = result[0].transcript.trim();
    heard.textContent = text;
    if (!result.isFinal) return;
    // Some browsers report 0 when they don't measure confidence; treat that as unknown and send.
    const sure = result[0].confidence === 0 || result[0].confidence >= MIN_CONFIDENCE;
    if (sure && !busy) send(text, null, true);
    else input.value = text;
  };
  rec.onend = () => {
    listening = false;
    mic.setAttribute("aria-pressed", "false");
    mic.textContent = "Speak";
    voiceNote.hidden = true;
  };
  rec.onerror = (e) => {
    if (e.error === "not-allowed") say("error", "Allow the microphone in your browser to speak to Genie.");
    else if (e.error !== "no-speech" && e.error !== "aborted") say("error", "Couldn't hear that. Try again or type.");
  };
  mic.hidden = false;
  mic.onclick = () => {
    if (listening) { rec.stop(); return; }
    if (window.speechSynthesis) window.speechSynthesis.cancel();
    heard.textContent = "";
    voiceNote.hidden = false;
    mic.setAttribute("aria-pressed", "true");
    mic.textContent = "Stop";
    listening = true;
    rec.start();
  };
}

async function refreshUsage() {
  const res = await fetch("/genie/history");
  if (!res.ok) return;
  const data = await res.json();
  usage.textContent = data.used + " of " + data.limit + " messages today";
  return data;
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || busy) return;  // while Genie works, keep what you typed in the box
  input.value = "";
  send(text);
});

document.getElementById("clear").onclick = async () => {
  await fetch("/genie/clear", { method: "POST" });
  log.textContent = "";
  say("genie", "New chat. What would you like to eat?");
};

// Draw the saved chat: on page load, and again after a dropped connection.
async function reloadChat() {
  const data = await refreshUsage();
  if (!data) return;
  log.textContent = "";
  for (const m of data.messages) say(m.role === "user" ? "user" : "genie", m.content);
  drawCart(data.cart);
  if (!data.messages.length) say("genie", "Hi! Tell me what you feel like eating, and any limits like budget or time.");
}

reloadChat();
