const $ = (id) => document.getElementById(id),
  el = (tag, text) => {
    let n = document.createElement(tag);
    n.textContent = text;
    return n;
  };
let token = sessionStorage.signedIn,
  pending = null,
  mode = "signup",
  info,
  busy = false;
const invite = new URLSearchParams(location.hash.slice(1)).get("join");
async function api(path, data, method, stream = false) {
  const r = await fetch("/api/" + path, {
    method: method || (data ? "POST" : "GET"),
    headers: {
      "Content-Type": "application/json",
      "X-Twiggy":"1",
    },
    body: JSON.stringify(data),
  });
  if (!r.ok) {
    let e = await r.json();
    throw Error(
      typeof e.detail == "string"
        ? e.detail
        : "Check your details and try again.",
    );
  }
  return stream ? r : r.json();
}
let turn = 0;
function modelStatus(message, state = "") {
  $("modelStatus").textContent = message;
  $("modelStatus").dataset.state = state;
}
$("checkGemini").onclick = async () => {
  const id = ++turn;
  $("checkGemini").disabled = true;
  modelStatus("Testing Gemini…");
  try {
    const result = await api("gemini/check", {});
    if (turn === id) modelStatus(result.ok ? "Connected · " + result.model : result.detail, result.ok ? "ok" : "error");
  } catch {
    if (turn === id) modelStatus("Test unavailable. Check your sign-in and server.", "error");
  } finally {
    $("checkGemini").disabled = false;
  }
};
function btn(name, fn) {
  let b = el("button", name);
  b.type = "button";
  b.onclick = () => Promise.resolve(fn()).catch((e) => say(e.message));
  return b;
}
function say(s, cls = "") {
  let n = el("div", s);
  n.className = cls;
  $("log").append(n);
  $("log").scrollTop = $("log").scrollHeight;
  return n;
}
for (let a of [
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "shellfish",
  "soy",
  "tree_nut",
]) {
  let label = el("label", a.replace("_", " ")),
    box = el("input", "");
  box.type = "checkbox";
  box.value = a;
  label.prepend(box);
  $("allergies").append(label);
}
const checks = [...document.querySelectorAll("#allergies input")];
function account(m) {
  mode=m;$("resetLabel").hidden=m!=="edit";$("reset").checked=false;
  $("auth").hidden = m == "edit";
  $("email").disabled = $("pass").disabled = m == "edit";
  $("prefs").hidden = $("prefs").disabled = m == "login";
  $("submit").textContent = {
    edit: "Save & clear cart",
    login: "Log in",
    signup: "Create account",
  }[m];
  $("toggle").textContent = {
    edit: "Close",
    login: "Sign up instead",
    signup: "Log in instead",
  }[m];
  $("heading").textContent =
    m == "edit" ? "Delivery preferences" : m == "login" ? "Welcome back" : "Set up your profile";
  $("err").textContent = "";
  $("account").showModal();
}
$("account").oncancel = (e) => {
  if (!token) e.preventDefault();
};
$("toggle").onclick = () =>
  mode == "edit"
    ? $("account").close()
    : account(mode == "login" ? "signup" : "login");
$("profile").onclick = () => {
  for (let k of ["address", "lat", "lng", "city", "diet", "budget"])
    $(k).value = info.profile[k] ?? "";
  checks.forEach((c) => (c.checked = info.profile.allergens.includes(c.value)));
  account("edit");
};
$("register").onsubmit = async (e) => {
  e.preventDefault();
  let profile = {
    city: $("city").value,
    diet: $("diet").value,
    address: $("address").value,
    budget: +$("budget").value,
    allergens: checks.filter((c) => c.checked).map((c) => c.value),
  };
  for (let k of ["lat", "lng"]) if ($(k).value) profile[k] = +$(k).value;
  try {
    if (mode == "edit") {
      await api("me?reset_session="+$("reset").checked,profile,"PUT");
      pending = null;
      $("link").hidden = true;
    } else {
      let data = { email: $("email").value, password: $("pass").value };
      if (mode == "signup") data.profile = profile;
      await api(mode,data);token=sessionStorage.signedIn="yes";
      $("pass").value = "";
      watch();
    }
    await refresh();
    $("account").close();
  } catch (e) {
    $("err").textContent = e.message;
  }
};
$("logout").onclick = async () => {
  try {
    await api("logout", {});
  } finally {
    sessionStorage.clear();
    location.reload();
  }
};
function render(s) {
  const prev = info;
  info = s;
  $("location").textContent =
    s.profile.city.toUpperCase() +
    "  /  " +
    s.profile.diet.toUpperCase() +
    "  /  ₹" +
    s.profile.budget;
  $("meter").value = s.cart.total / Math.max(1, s.cart.budget);
  $("policy").textContent = [
    s.safety?.jain?"jain":s.safety?.veg?"veg":s.profile.diet,...(s.restrictions.excluded||[]).map(x=>"no "+x),
    ...new Set(
      [...s.profile.allergens, ...(s.restrictions.avoid || [])].map(
        (a) => "no " + a.replaceAll("_", " "),
      ),
    ),
  ].join(" · ");
  $("items").replaceChildren();
  $("orders").replaceChildren();
  for (let i of s.cart.items) {
    let row = el("div", "");
    row.className = "line";
    const change = async (q) => {
      pending = null;
      await api("tools/add_to_cart", {
        dish_id: i.id,
        mode: q ? "set" : "remove",
        quantity: q || 1,
      });
      await refresh();
    };
    row.append(
      el("span", i.name + " · ₹" + i.price * i.quantity),
      btn("−", () => change(i.quantity - 1)),
      el("b", i.quantity),
      btn("+", () => change(i.quantity + 1)),
    );
    $("items").append(row);
  }
  $("count").textContent = s.cart.items.reduce((a, i) => a + i.quantity, 0);
  $("miniCount").textContent = $("count").textContent;
  $("total").textContent = s.cart.items.length
    ? "Total ₹" + s.cart.total + " · ₹"+(s.cart.budget-s.cart.total)+" left · "+Math.max(...s.cart.items.map(i=>i.eta_minutes))+" min"
    : "Ask Genie or browse menus to add a dish.";
  $("preview").disabled = !s.cart.items.length;
  for (let o of s.orders) {
    let row = el(
      "p",
      o.cart.items[0].name +
        " · ₹" +
        o.cart.total +
        " · " +
        o.status.replaceAll("_", " "),
    );
    if (
      prev?.orders.some((p) => p.order_id == o.order_id && p.status != o.status)
    )
      say(row.textContent);
    if (["PLACED", "ACCEPTED"].includes(o.status))
      row.append(
        " ",
        btn("Cancel", async () => {
          await api("tools/cancel_order", { order_id: o.order_id });
          await refresh();
        }),
      );
    const timeline=el("details","")
    timeline.append(el("summary","Order timeline"))
    for(const entry of o.timeline||[]) timeline.append(el("p",entry.status.replaceAll("_"," ")+" · "+(entry.at?new Date(entry.at*1000).toLocaleTimeString():"time unavailable")))
    $("orders").append(row,timeline);
  }
  if (!s.orders.length) $("orders").textContent = "No orders yet.";
}
async function refresh() {
  render(await api("me"));
}
async function consume(r, fn) {
  let buf = "";
  for await (const part of r.body.pipeThrough(new TextDecoderStream())) {
    buf += part;
    let lines = buf.split("\n");
    buf = lines.pop();
    for (let l of lines) if (l) fn(JSON.parse(l.replace(/^data: /, "")));
  }
}
async function watch() {
  while (token) {
    try {
      await consume(await api("events", undefined, "GET", true), render);
    } catch (e) {
      await new Promise((r) => setTimeout(r, 3000));
    }
  }
}
async function send(text) {
  if (busy || !text.trim()) return;
  busy = true;
  document.querySelectorAll("#log button").forEach(b=>b.disabled=true);
  document.querySelector("main").inert = true;
  document.querySelector("main").setAttribute("aria-busy", "true");
  window.scrollTo(0, 0);
  ++turn;
  modelStatus("Checking request…");
  say(text, "mine");
  $("prompt").value = "";
  let id = pending;
  pending = null;
  try {
    let node;
    const trace=el("details",""),title=el("summary","Checking your request…")
    trace.append(title);$("log").append(trace)
    let plannerSeen = false;
    let step=0
    $("progress").textContent="Working on your request…"
    await consume(
      await api("chat", { text, confirmation_id: id, request_id:crypto.randomUUID() }, "POST", true),
      (ev) => {
        if(ev.tool){
          $("progress").textContent=ev.tool.replaceAll("_"," ")+"…"
          trace.append(el("p",ev.tool+"  "+Object.entries(ev.args).filter(([k,v])=>v&&typeof v!=="object").map(([k,v])=>k+" "+v).join(" · ")))
        }
        if(ev.completed){
          step++
          trace.append(el("b",(ev.ok?"Completed":"Rejected")+" · "+ev.ms+" ms"+(ev.count?" · "+ev.count+" results":"")+(ev.total?" · ₹"+ev.total:"")))
        }
        if (ev.planner || ev.fallback) plannerSeen = true;
        if (ev.planner === "gemini") modelStatus("Contacting " + ev.model + "…");
        if (ev.planned) modelStatus("Planned by " + ev.planned, "ok");
        if (ev.planner === "deterministic" || ev.fallback) {
          modelStatus("Local · " + ev.detail, "error");
          trace.append(el("p", ev.detail));
        }
        if (ev.final && !plannerSeen) modelStatus("Local action · no model call needed");
        if (ev.delta) {
          node ??= say("");
          node.textContent += ev.delta;
          $("log").scrollTop = $("log").scrollHeight;
        }
        if (ev.final) {
          title.textContent=step+(step===1?" tool call · ":" tool calls · ")+ev.final.kind.replaceAll("_"," ")
          if(!step)trace.remove()
          if(!node)node=say(ev.final.choices?"Choose a dish to review"+(ev.final.kind==="blocked"?" · alternatives only":""):ev.final.text);
          if(ev.final.choices){
            for(const [i,c] of ev.final.choices.entries()){
              const b=btn((i+1)+". "+(c.quantity||1)+" × "+c.name+" · ₹"+c.total,()=>send("option "+(i+1)));
              b.className="pickDish";
              b.append(el("span",c.restaurant+" · ★ "+c.rating+" · "+c.diet+(c.jain?" · Jain":"")+" · "+c.eta+" min · spice "+c.spice+"/5 · "+(c.allergens.length?"Contains "+c.allergens.join(", "):"No listed allergens")));
              node.append(b);
            }
          }
          pending = ev.final.confirmation_id || null;
          if (pending) {
            const ref = pending;
            if (ev.final.cart) {
              const card = el("section", "");
              card.className = "receipt";
              for (const i of ev.final.cart.items)
                card.append(
                  el(
                    "p",
                    i.quantity +
                      " × " +
                      i.name +
                      " · ₹" +
                      i.price * i.quantity +
                      " · spice " +
                      i.spice_level +
                      "/5",
                  ),
                );
              card.append(
                el(
                  "b",
                  "Deliver to " +
                    info.profile.address +
                    " · " +
                    info.profile.city,
                ),
              );
              card.append(
                el(
                  "p",
                  "Review by " +
                    new Date(
                      ev.final.cart.expires_at * 1000,
                    ).toLocaleTimeString(),
                ),
              );
              node.append(card);
            }
            node.append(
              " ",
              btn("Yes", () =>
                pending === ref
                  ? send("yes")
                  : say("Review the current cart first."),
              ),
              btn("No", () => pending === ref && send("no")),
            );
          }
          $("log").scrollTop = $("log").scrollHeight;
          if($("speak").checked&&window.speechSynthesis){const utter=new SpeechSynthesisUtterance(ev.final.text);utter.lang=$("language").value;speechSynthesis.speak(utter)}
        }
      },
    );
    await refresh();
  } catch (e) {
    say(e.message);
  } finally {
    $("progress").textContent="";busy=false;
    document.querySelector("main").inert = false;
    document.querySelector("main").setAttribute("aria-busy", "false");
    if (matchMedia("(pointer:fine)").matches) $("prompt").focus({preventScroll:true});
  }
}
$("chat").onsubmit = (e) => {
  e.preventDefault();
  send($("prompt").value);
};
$("preview").onclick = () => send("preview");
let hour = Number(
  new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
  }).format(),
);
for (let idea of [
  hour < 11
    ? "Breakfast dosa"
    : hour < 16
      ? "Lunch thali"
      : hour < 19
        ? "Chaat"
        : "Dinner biryani",
  "Something spicy",
  "Veg under ₹300",
  "My usual",
])
  $("ideas").append(btn(idea, () => send(idea)));
$("jumpCart").onclick = () => $("basket").scrollIntoView({block:"start"});
$("backChat").onclick = () => { window.scrollTo(0,0); $("prompt").focus({preventScroll:true}); };
$("share").onclick = async () => {
  let s = await api("share", {});
  $("link").value = location.origin + "/#join=" + s.link;
  $("link").hidden = false;
  $("link").select();
};
$("stop").onclick = async () => {
  await api("share?revoke=true", {});
  $("link").hidden = true;
  say("Invitation revoked.");
};
let rec
$("silence").onclick=()=>{window.speechSynthesis?.cancel();rec?.stop()}
$("mic").onclick = () => {
  if(rec){rec.stop();return}
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Speech) return say("Speech recognition unavailable in this browser.");
  rec=new Speech();$("mic").textContent="Stop";rec.onend=()=>{rec=null;$("mic").textContent="Mic"};
  rec.lang=$("language").value;
  rec.onresult = (e) => {
    $("prompt").value = e.results[0][0].transcript;
  };
  rec.onerror = () => say("Microphone unavailable. Please type instead.");
  rec.start();
};
async function start() {
  if (invite) {
    const participantId=crypto.randomUUID()
    const participant=()=>({diet:$("guestDiet").value,city:"Bengaluru",budget:999999,allergens:$("guestAvoid").value.split(",").map(a=>a.trim()).filter(Boolean)})
    $("guest").showModal();
    $("guest").oncancel = (e) => e.preventDefault();
    try {
      for (let d of await api("join", { link: invite })) {
        let o = el(
          "option",
          d.restaurant +
            " · " +
            d.name +
            " ₹" +
            d.price +
            " · " +
            d.diet +
            " · " +
            d.allergens.join(", "),
        );
        o.value = d.id;
        $("options").append(o);
      }
      $("contribute").onclick = async () => {
        try {
          await api("join",{link:invite,dish_id:$("options").value,participant:participant(),participant_id:participantId});
          $("notice").textContent = "Added to the shared cart.";
        } catch (e) {
          $("notice").textContent = e.message;
        }
      };
    } catch (e) {
      $("notice").textContent = e.message;
      $("contribute").disabled = true;
    }
  } else if (token) {
    try {
      await refresh();
      watch();
    } catch {
      sessionStorage.clear();
      token = null;
      account("login");
    }
  } else account("signup");
}
start();

let searchId = 0;
async function browse(restaurant) {
  const request = ++searchId;
  const list = $("listing"),
    status = $("catalogInfo");
  $("catalog").scrollTop = 0;
  list.replaceChildren();
  $("catalogTitle").textContent = restaurant?.name || "Nearby kitchens";
  status.textContent = "Checking your preferences…";
  const query = $("food").value.trim();
  try {
    const data = restaurant
      ? await api("tools/get_menu", { restaurant_id: restaurant.id })
      : await api("tools/search_restaurants", { query });
    if (request !== searchId) return;
    const current = info.cart.items[0]?.restaurant_id;
    if (!restaurant) {
      const choices = data.restaurants.filter(
        (r) => !current || r.id === current,
      );
      status.textContent = current
        ? "Showing your cart’s kitchen. Empty your cart to switch."
        : choices.length + " open kitchens in " + info.profile.city;
      for (const r of choices) {
        const b = btn(r.name + " →", () => browse(r));
        b.append(
          el(
            "span",
            r.cuisine +
              " · ★ " +
              r.rating +
              " · from ₹" +
              r.min_price +
              " · fastest " +
              r.eta_minutes +
              " min",
          ),
        );
        list.append(b);
      }
    } else {
      list.append(btn("← All results", () => browse()));
      const dishes = data.dishes
        .filter(
          (d) => d.eligible && d.price + info.cart.total <= info.cart.budget,
        )
        .sort(
          (a, b) =>
            Number(b.name.toLowerCase().includes(query.toLowerCase())) -
              Number(a.name.toLowerCase().includes(query.toLowerCase())) ||
            b.rating - a.rating,
        );
      status.textContent =
        dishes.length + " dishes fit your profile and remaining budget";
      for (const d of dishes) {
        const b = btn("+ " + d.name + " · ₹" + d.price, async () => {
          b.disabled = true;
          try {
            await api("tools/add_to_cart", { dish_id: d.id });
            pending = null;
            await refresh();
            $("catalog").close();
            say("Added " + d.name + ". Review the cart when you’re ready.");
          } catch (e) {
            status.textContent = e.message;
            b.disabled = false;
          }
        });
        b.append(
          el(
            "span",
            d.veg_type +
              " · " +
              d.eta_minutes +
              " min · spice " +
              d.spice_level +
              "/5 · " +
              (d.allergens.length
                ? "Contains " + d.allergens.join(", ")
                : "No listed allergens"),
          ),
        );
        list.append(b);
      }
    }
  } catch (e) {
    status.textContent = e.message;
  }
}
$("browse").onclick = () => {
  $("catalog").showModal();
  browse();
};
$("filter").onsubmit = (e) => {
  e.preventDefault();
  browse();
};
$("closeCatalog").onclick = () => $("catalog").close();
