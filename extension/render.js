// Everything here comes from other people's text and web pages, so it is only ever inserted as
// text, never as HTML.

/** Verdicts, worst first. */
export const VERDICTS = {
  refuted: { label: "Refuted" },
  mixed: { label: "Mixed" },
  unverified: { label: "Unverified" },
  supported: { label: "Supported" },
};
const SEVERITY = Object.keys(VERDICTS);

const STANCES = { supports: "Supports the claim", contradicts: "Contradicts the claim" };

export function el(tag, props = {}, children = []) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function sourceLink(source, props) {
  const link = el("a", { ...props, target: "_blank", rel: "noreferrer" });
  if (/^https?:\/\//.test(source.url)) link.href = source.url;
  return link;
}

export function renderClaim(claim, index) {
  const label =
    VERDICTS[claim.verdict]?.label ?? (claim.status === "failed" ? "Not checked" : "Checking");
  const item = el("li", { id: `claim-${index + 1}`, className: claim.verdict ?? "" }, [
    el("span", { className: "verdict", textContent: label }),
    el("p", { className: "claim", textContent: claim.text }),
  ]);
  if (claim.explanation) item.append(el("p", {}, withReferences(claim)));
  if (claim.sources.length) {
    item.append(el("ol", { className: "sources" }, claim.sources.map(renderSource)));
  }
  return item;
}

function renderSource(source) {
  const host = URL.canParse(source.url) ? new URL(source.url).hostname.replace(/^www\./, "") : "";
  const facts = [host, STANCES[source.stance]].filter(Boolean).join(", ");
  return el("li", { value: source.id }, [
    sourceLink(source, { textContent: source.title }),
    el("div", { className: "hint", textContent: facts }),
    ...source.quotes.map((quote) => el("q", { textContent: quote })),
  ]);
}

/** Turn each [n] in the explanation into a link to source n, kept on the line of its sentence. */
function withReferences({ explanation, sources }) {
  return explanation.replace(/ (?=\[\d+\])/g, "\u00a0").split(/(\[\d+\])/).map((part) => {
    const id = Number(part.match(/^\[(\d+)\]$/)?.[1]);
    const source = sources.find((s) => s.id === id);
    return source
      ? sourceLink(source, { className: "ref", textContent: part, title: source.title })
      : part;
  });
}

/** The checked text, with each passage that makes a claim linked to its verdict. */
export function renderMarkedText(text, claims) {
  const marks = [];
  claims.forEach((claim, index) => {
    const start = claim.quote ? text.indexOf(claim.quote) : -1;
    if (start >= 0) {
      marks.push({ start, end: start + claim.quote.length, index, verdict: claim.verdict });
    }
  });
  marks.sort((a, b) => a.start - b.start || b.end - a.end);

  // Claims can share a passage. Merge those, and show the worst verdict among them.
  const merged = [];
  for (const mark of marks) {
    const last = merged.at(-1);
    if (!last || mark.start >= last.end) {
      merged.push(mark);
      continue;
    }
    last.end = Math.max(last.end, mark.end);
    if (mark.verdict && (!last.verdict || rank(mark) < rank(last))) {
      last.verdict = mark.verdict;
      last.index = mark.index;
    }
  }

  const nodes = [];
  let position = 0;
  for (const { start, end, index, verdict } of merged) {
    nodes.push(text.slice(position, start));
    nodes.push(
      el("a", {
        href: `#claim-${index + 1}`,
        className: verdict ?? "",
        title: VERDICTS[verdict]?.label ?? "",
        textContent: text.slice(start, end),
      }),
    );
    position = end;
  }
  nodes.push(text.slice(position));
  return nodes;
}

const rank = ({ verdict }) => SEVERITY.indexOf(verdict);
