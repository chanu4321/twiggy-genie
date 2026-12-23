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

async function send(text, confirmId) {
  if (busy) return;
  busy = true;
  if (text) say("user", text);
  else if (confirmId) say("user", "Confirm");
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
        if (ev.type === "text") {
          if (!reply) reply = say("genie", "");
          reply.textContent += ev.text;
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
    say("error", "Connection lost. Try again.");
  } finally {
    busy = false;
    refreshUsage();
  }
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
  if (!text) return;
  input.value = "";
  send(text);
});

document.getElementById("clear").onclick = async () => {
  await fetch("/genie/clear", { method: "POST" });
  log.textContent = "";
  say("genie", "New chat. What would you like to eat?");
};

refreshUsage().then((data) => {
  if (!data) return;
  for (const m of data.messages) say(m.role === "user" ? "user" : "genie", m.content);
  drawCart(data.cart);
  if (!data.messages.length) say("genie", "Hi! Tell me what you feel like eating, and any limits like budget or time.");
});
