import { ApiError, changeServer, loadServer, request } from "./api.js";
import { Listener } from "./listener.js";
import { VERDICTS, el, renderClaim, renderMarkedText } from "./render.js";

const POLL_MS = 1500;
const LIVE_SECONDS = 60; // How far back a live check goes
const $ = (id) => document.getElementById(id);

let session = null; // { token, email }
let limits = null;
let creatingAccount = false;
let listener = null; // Its transcript stays on screen after it has stopped
let listening = false;
let shown = null; // The check on screen
let watching = 0; // Goes up when another check is opened, which stops polling for the last one

const api = async (method, path, body) => {
  try {
    return await request(method, path, { token: session?.token, ...body });
  } catch (error) {
    if (error.status === 401 && session) await endSession("Your session has ended. Sign in again.");
    throw error;
  }
};

/* Account */

async function startSession({ token, email }) {
  session = { token, email };
  await chrome.storage.local.set({ session });
  $("auth-form").reset();
  $("auth-error").textContent = "";
  await showSignedIn();
}

async function endSession(message = "") {
  session = null;
  limits = null;
  listener?.stop(new Error("Signed out"));
  listener = null;
  showTranscript();
  await chrome.storage.local.remove("session");
  await closeCheck();
  $("recent").hidden = true;
  $("check-error").textContent = "";
  $("delete-form").reset();
  $("delete-account").open = false;
  setCreatingAccount(false);
  $("auth-notice").textContent = message;
  showView();
}

function showView() {
  $("signed-out").hidden = Boolean(session);
  $("signed-in").hidden = !session;
  $("account").hidden = !session;
  $("account-email").textContent = session?.email ?? "";
}

function setCreatingAccount(creating) {
  creatingAccount = creating;
  const password = $("auth-form").elements.password;
  password.minLength = creating ? 10 : 0;
  password.autocomplete = creating ? "new-password" : "current-password";
  $("password-hint").hidden = !creating;
  $("auth-title").textContent = creating ? "Create an account" : "Sign in";
  $("auth-submit").textContent = creating ? "Create account" : "Sign in";
  $("auth-switch").textContent = creating ? "Sign in to an existing account" : "Create an account";
  $("auth-error").textContent = "";
  $("auth-notice").textContent = "";
}

$("auth-switch").addEventListener("click", () => setCreatingAccount(!creatingAccount));

$("auth-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const json = Object.fromEntries(new FormData(event.target));
  $("auth-error").textContent = "";
  $("auth-notice").textContent = "";
  $("auth-submit").disabled = true;
  try {
    await startSession(
      await request("POST", `/v1/auth/${creatingAccount ? "signup" : "signin"}`, { json }),
    );
  } catch (error) {
    $("auth-error").textContent = error.message;
  } finally {
    $("auth-submit").disabled = false;
  }
});

$("sign-out").addEventListener("click", async () => {
  const { token } = session;
  await endSession();
  // The panel is signed out either way; this also ends the session on the server.
  request("POST", "/v1/auth/signout", { token }).catch(() => {});
});

$("delete-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const json = Object.fromEntries(new FormData(event.target));
  $("delete-error").textContent = "";
  $("delete-submit").disabled = true;
  try {
    await api("POST", "/v1/me/delete", { json });
    await endSession("Your account and checks were deleted.");
  } catch (error) {
    $("delete-error").textContent = error.message;
  } finally {
    $("delete-submit").disabled = false;
  }
});

function showServer(server) {
  $("server-name").textContent = new URL(server).host;
  $("server-form").elements.address.value = server;
}

$("server-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("server-error").textContent = "";
  $("server-submit").disabled = true;
  try {
    showServer(await changeServer(event.target.elements.address.value));
    $("server").open = false;
    $("auth-error").textContent = "";
  } catch (error) {
    $("server-error").textContent = error.message;
  } finally {
    $("server-submit").disabled = false;
  }
});

/* Starting a check */

const kind = () => $("check-form").elements.kind.value;

function showKind() {
  $("text-input").hidden = kind() !== "text";
  $("audio-input").hidden = kind() !== "audio";
  $("live-input").hidden = kind() !== "live";
  showSubmit();
  $("check-error").textContent = "";
  showUsage();
}

async function refreshUsage() {
  limits = (await api("GET", "/v1/me")).limits;
  showUsage();
}

function showUsage() {
  if (!limits) return;
  // Servers from before live listening, and those that turned it off, have no minutes to give.
  $("live-kind").hidden = !limits.live?.limit;
  showListening();
  // A live check sends text.
  const { remaining, limit, resets_at } = limits[kind() === "audio" ? "audio" : "text"];
  const time = new Date(resets_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  $("usage").textContent = remaining
    ? `${remaining} of ${limit} left this hour`
    : `None left. You get ${limit} more at ${time}.`;
}

function showSubmit() {
  const live = kind() === "live";
  $("submit-row").hidden = live && !listener;
  $("check-submit").textContent = live ? "Check the last minute" : "Fact-check";
}

$("kind").addEventListener("change", showKind);

$("file").addEventListener("change", () => {
  $("file-name").textContent = $("file").files[0]?.name ?? "Choose a recording or drop one here";
});
for (const type of ["dragenter", "dragover", "dragleave", "drop"]) {
  $("drop").addEventListener(type, (event) => {
    event.preventDefault();
    $("drop").classList.toggle("over", type === "dragenter" || type === "dragover");
    if (type === "drop" && event.dataTransfer.files.length) {
      $("file").files = event.dataTransfer.files;
      $("file").dispatchEvent(new Event("change"));
    }
  });
}

$("check-form").addEventListener("submit", (event) => {
  event.preventDefault();
  startCheck();
});

async function readInput() {
  if (kind() === "live") {
    const text = await listener.lastWords(LIVE_SECONDS);
    if (!text) throw new ApiError(0, "Nothing was said in the last minute.");
    return { json: { text } };
  }
  if (kind() === "text") {
    const text = $("text").value.trim();
    if (!text) throw new ApiError(0, "Paste some text to check.");
    return { json: { text } };
  }
  const file = $("file").files[0];
  if (!file) throw new ApiError(0, "Choose a recording to check.");
  if (limits && file.size > limits.max_audio_bytes) {
    const max = Math.floor(limits.max_audio_bytes / 2 ** 20);
    throw new ApiError(0, `That recording is larger than ${max} MB. Trim or compress it.`);
  }
  const form = new FormData();
  form.append("file", file);
  return { body: form };
}

async function startCheck() {
  if ($("check-submit").disabled) return;
  $("check-error").textContent = "";
  $("check-submit").disabled = true;
  try {
    const path = `/v1/checks/${kind() === "audio" ? "audio" : "text"}`;
    const check = await api("POST", path, await readInput());
    open(check);
  } catch (error) {
    $("check-error").textContent = error.message;
  } finally {
    $("check-submit").disabled = false;
    if (session) refreshUsage().catch(() => {});
  }
}

/* Listening to a tab */

$("listen").addEventListener("click", async () => {
  $("check-error").textContent = "";
  const mine = new Listener({
    transcribe: async (body) => {
      const { text } = await api("POST", "/v1/transcribe", { body });
      limits.live.remaining = Math.max(0, limits.live.remaining - body.byteLength / 32_000);
      showListening();
      return text;
    },
    onText: showTranscript,
    onEnd: (error) => {
      listening = false;
      showListening();
      if (error && session) {
        $("check-error").textContent = error.message;
        refreshUsage().catch(() => {});
      }
    },
  });
  try {
    await mine.start();
  } catch (error) {
    // NotAllowedError: the user closed Chrome's picker.
    if (error.name !== "NotAllowedError") $("check-error").textContent = error.message;
    return;
  }
  listener = mine;
  listening = true;
  showListening();
  showTranscript();
});

$("listen-stop").addEventListener("click", () => listener.stop());

function showListening() {
  $("listening").hidden = !listening;
  $("live-start").hidden = listening;
  if (!limits?.live) return;
  const minutes = Math.ceil(limits.live.remaining / 60);
  $("listening-text").textContent =
    `Listening. ${minutes} ${minutes === 1 ? "minute" : "minutes"} left this hour`;
}

function showTranscript() {
  const pieces = listener?.pieces.filter((piece) => piece.text) ?? [];
  const list = $("transcript");
  // Follow the newest words, unless the user has scrolled up to read.
  const following = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
  list.hidden = !listener;
  list.replaceChildren(
    ...(pieces.length
      ? pieces.map(({ start, text }) => {
          const seconds = String(Math.floor(start % 60)).padStart(2, "0");
          const time = `${Math.floor(start / 60)}:${seconds}`;
          return el("li", {}, [el("time", { textContent: time }), text]);
        })
      : [el("li", { className: "hint", textContent: "Nothing was said yet." })]),
  );
  if (following) list.scrollTop = list.scrollHeight;
  showSubmit();
}

/** Check text that was sent here from a page's right-click menu. */
async function takeSelection() {
  const { selection } = await chrome.storage.session.get("selection");
  // Every window has its own panel. Only the one where the click happened should respond.
  if (!selection || selection.windowId !== (await chrome.windows.getCurrent()).id) return false;
  $("check-form").elements.kind.value = "text";
  $("text").value = selection.text;
  showKind();
  if (!session) return false; // Kept until the user has signed in.
  await chrome.storage.session.remove("selection");
  await startCheck();
  return true;
}
chrome.storage.session.onChanged.addListener((changes) => {
  if (changes.selection?.newValue) takeSelection();
});

/* Following a check */

async function open(check) {
  const turn = ++watching;
  chrome.storage.local.set({ checkId: check.id });
  show(check, true);
  $("result").scrollIntoView({ block: "start" });
  while (!isFinished(check)) {
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    if (turn !== watching) return;
    try {
      check = await api("GET", `/v1/checks/${check.id}`);
    } catch (error) {
      if (turn !== watching) return;
      if (error.status !== 0) {
        $("result-note").textContent = error.message;
        return;
      }
      // The connection dropped. The check goes on without us, so keep asking.
      $("result-note").textContent = `${error.message} Still trying.`;
      continue;
    }
    if (turn !== watching) return;
    show(check);
  }
  refreshUsage().catch(() => {}); // A failed check is given back.
  refreshRecent().catch(() => {});
}

/** Take the check off the screen, and stop following it. */
async function closeCheck() {
  watching++;
  shown = null;
  $("result").hidden = true;
  await chrome.storage.local.remove("checkId");
}

const isFinished = (check) => check.status === "done" || check.status === "failed";

function show(check, fresh = false) {
  const before = fresh ? null : shown;
  shown = check;

  $("result").hidden = false;
  $("result-title").textContent = title(check);
  $("result-note").textContent = note(check);
  $("caveat").hidden = !(check.status === "done" && check.claims.length);

  if (fresh) $("claims").replaceChildren();
  // Only touch what changed, so that focus and scrolling survive an update.
  check.claims.forEach((claim, i) => {
    if (JSON.stringify(claim) === JSON.stringify(before?.claims[i])) return;
    const item = renderClaim(claim, i);
    if ($("claims").children[i]) $("claims").children[i].replaceWith(item);
    else $("claims").append(item);
  });

  const changed =
    before?.text !== check.text || JSON.stringify(before?.claims) !== JSON.stringify(check.claims);
  if (fresh || changed) {
    $("checked-text").hidden = !check.text;
    $("checked-text").replaceChildren(...renderMarkedText(check.text ?? "", check.claims));
  }
  showStrip(check, fresh);
}

function showStrip(check, fresh) {
  const strip = $("strip");
  const states = check.claims.length
    ? check.claims.map((c) => c.verdict ?? (c.status === "pending" ? "busy" : ""))
    : [isFinished(check) ? "" : "busy"];
  strip.hidden = isFinished(check) && !check.claims.length;
  if (fresh || strip.children.length !== states.length) {
    strip.replaceChildren(...states.map(() => el("span")));
    strip.offsetWidth; // Lets the browser paint the empty strip first, so the colour animates in.
  }
  states.forEach((state, i) => (strip.children[i].className = state));
}

function title(check) {
  switch (check.status) {
    case "queued":
      return "Starting";
    case "transcribing":
      return "Transcribing the recording";
    case "finding_claims":
      return "Looking for claims";
    case "verifying": {
      const ready = check.claims.filter((c) => c.status !== "pending").length;
      return `Checked ${ready} of ${check.claims.length} claims`;
    }
    case "failed":
      return "This check didn’t finish";
  }
  if (!check.claims.length) return "Nothing to check";
  const parts = Object.entries(VERDICTS)
    .map(([key, { label }]) => [check.claims.filter((c) => c.verdict === key).length, label])
    .concat([[check.claims.filter((c) => c.status === "failed").length, "Not checked"]])
    .filter(([count]) => count)
    .map(([count, label]) => `${count}\u00a0${label.toLowerCase().replace(" ", "\u00a0")}`);
  return parts.join(", ");
}

function note(check) {
  if (check.status === "failed") return check.error;
  if (check.status === "verifying") return "Searching for sources. This can take a minute or two.";
  if (check.status !== "done") return "";
  if (!check.claims.length) return "No claim here can be confirmed or refuted with evidence.";
  const left = check.omitted_claims;
  if (!left) return "";
  return `${left} more ${left === 1 ? "claim was" : "claims were"} left out. Check a shorter passage to cover ${left === 1 ? "it" : "them"}.`;
}

/* Recent checks */

async function refreshRecent() {
  const checks = await api("GET", "/v1/checks");
  $("recent").hidden = !checks.length;
  $("recent-list").replaceChildren(
    ...checks.map((check) => {
      const when = new Date(check.created_at).toLocaleString([], {
        dateStyle: "medium",
        timeStyle: "short",
      });
      const button = el("button", { type: "button", className: "open" }, [
        el("span", { className: "title", textContent: check.title }),
        el("span", {
          className: "hint",
          textContent: check.status === "failed" ? `${when}, didn’t finish` : when,
        }),
      ]);
      button.addEventListener("click", () => openById(check.id));
      const remove = el("button", { type: "button", className: "quiet", textContent: "Delete" });
      confirmFirst(remove, check.title, () => deleteChecks(check.id));
      return el("li", {}, [button, remove]);
    }),
  );
}

/** Make a button ask for a second click before it does something that cannot be undone. */
function confirmFirst(button, what, action) {
  const label = button.textContent;
  const arm = (armed) => {
    button.classList.toggle("armed", armed);
    button.textContent = armed ? "Really delete?" : label;
    button.ariaLabel = `${button.textContent} ${what}`;
  };
  arm(false);
  button.addEventListener("blur", () => arm(false));
  button.addEventListener("click", async () => {
    if (!button.classList.contains("armed")) return arm(true);
    $("recent-error").textContent = "";
    button.disabled = true;
    try {
      await action();
    } catch (error) {
      $("recent-error").textContent = error.message;
    } finally {
      button.disabled = false;
      arm(false);
    }
  });
}

/** Delete one check, or all of them. */
async function deleteChecks(id) {
  await api("DELETE", id ? `/v1/checks/${id}` : "/v1/checks");
  if (!id || shown?.id === id) await closeCheck();
  await refreshRecent();
  // The button that had the focus is gone.
  ($("recent").hidden ? $("text") : $("recent").querySelector("summary")).focus();
}
confirmFirst($("delete-all"), "", () => deleteChecks());

async function openById(id) {
  try {
    await open(await api("GET", `/v1/checks/${id}`));
  } catch (error) {
    if (error.status !== 404) $("check-error").textContent = error.message;
  }
}

/* Start */

async function showSignedIn() {
  showView();
  try {
    await refreshUsage();
  } catch (error) {
    if (session) $("check-error").textContent = error.message;
    return;
  }
  refreshRecent().catch(() => {});
  if (await takeSelection()) return;
  const { checkId } = await chrome.storage.local.get("checkId");
  if (checkId) openById(checkId);
}

showServer(await loadServer());
({ session = null } = await chrome.storage.local.get("session"));
setCreatingAccount(false);
if (session) await showSignedIn();
else showView();
