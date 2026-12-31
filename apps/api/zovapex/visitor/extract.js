// Runs inside the visited page, which can lie to it. Everything returned is bounded here and
// validated again by the caller.
() => {
  const clip = (value, limit = 300) => String(value ?? "").replace(/\s+/g, " ").trim().slice(0, limit);
  const all = (selector, limit) => Array.from(document.querySelectorAll(selector)).slice(0, limit);
  const top = (element) => {
    const box = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    if (box.width < 1 || box.height < 1 || style.visibility === "hidden" || style.opacity === "0") return null;
    if (box.right <= 0) return null;
    return Math.round(box.top + scrollY);
  };
  const meta = (name) => {
    const found = all("meta[name]", 200).find((m) => m.name.toLowerCase() === name);
    return found ? found.content : null;
  };
  const label = (e) => clip(e.innerText || e.getAttribute("aria-label") || e.title || e.value || e.querySelector("img")?.alt);

  const links = [];
  let hasPhone = false;
  let hasEmail = false;
  for (const a of all("a[href]", 3000)) {
    if (/^tel:/i.test(a.getAttribute("href"))) hasPhone = true;
    else if (/^mailto:/i.test(a.getAttribute("href"))) hasEmail = true;
    else if (/^https?:$/.test(a.protocol) && links.length < 400 && a.href.length < 1500)
      links.push({ url: a.href.split("#")[0], text: label(a), top: top(a) });
  }

  const types = new Set();
  const collect = (value, depth) => {
    if (!value || typeof value !== "object" || depth > 5 || types.size >= 50) return;
    if (Array.isArray(value)) return value.slice(0, 50).forEach((item) => collect(item, depth + 1));
    [value["@type"]].flat().forEach((type) => typeof type === "string" && types.size < 50 && types.add(clip(type, 100)));
    collect(value["@graph"], depth + 1);
    collect(value.mainEntity, depth + 1);
  };
  for (const script of all('script[type="application/ld+json"]', 20)) {
    try {
      collect(JSON.parse(script.textContent), 0);
    } catch {
      // Not valid JSON, so search engines cannot read it either.
    }
  }

  const images = all("img", 1000).filter((image) => top(image) !== null);
  const broken = images.filter((i) => i.complete && i.naturalWidth === 0 && /^https?:/.test(i.currentSrc || i.src) && !/\.svg(\?|$)/i.test(i.currentSrc || i.src));

  let characters = 0;
  let small = 0;
  const walker = document.createTreeWalker(document.body ?? document, NodeFilter.SHOW_TEXT);
  for (let seen = 0; seen < 5000 && walker.nextNode(); seen++) {
    const length = walker.currentNode.data.trim().length;
    const parent = walker.currentNode.parentElement;
    if (!length || !parent || top(parent) === null) continue;
    characters += length;
    if (parseFloat(getComputedStyle(parent).fontSize) < 12) small += length;
  }

  const root = document.documentElement;
  // Content that is wider but cannot be scrolled to does not bother anybody.
  const cut = [root, document.body].some((e) => e && /hidden|clip/.test(getComputedStyle(e).overflowX));
  return {
    title: clip(document.title),
    description: meta("description") === null ? null : clip(meta("description"), 1000),
    robots: meta("robots") === null ? null : clip(meta("robots")),
    language: clip(root.lang, 35) || null,
    has_viewport: /width\s*=/i.test(meta("viewport") ?? ""),
    headings: [...all("h1", 20), ...all("h2,h3,h4,h5,h6", 280)]
      .filter((h) => top(h) !== null && label(h))
      .slice(0, 60)
      .map((h) => ({ level: Number(h.tagName[1]), text: label(h) })),
    hidden_main_heading: all("h1", 20).some((h) => top(h) === null && Boolean(clip(h.textContent) || h.querySelector("img[alt]")?.alt)),
    links,
    buttons: all('button,input[type="submit"],input[type="button"],[role="button"]', 100).map((b) => ({ url: "", text: label(b), top: top(b) })),
    forms: all("form", 20).map((form) => ({
      fields: Array.from(form.querySelectorAll("input,textarea,select"))
        .filter((f) => top(f) !== null && !["hidden", "submit", "button", "image", "reset"].includes(f.type))
        // A group of choices is one question, however many choices it has.
        .filter((f, i, list) => !/^(radio|checkbox)$/.test(f.type) || !f.name || list.findIndex((o) => o.name === f.name) === i)
        .slice(0, 100)
        .map((f) => clip(f.tagName === "INPUT" ? f.type : f.tagName.toLowerCase(), 30)),
      top: top(form),
    })),
    frame_hosts: all("iframe[src]", 30).map((f) => { try { return new URL(f.src).hostname; } catch { return ""; } }).filter(Boolean),
    structured_types: [...types],
    has_phone_link: hasPhone,
    has_email_link: hasEmail,
    image_count: images.length,
    images_without_alt: images.filter((i) => !i.hasAttribute("alt")).length,
    broken_images: broken.slice(0, 10).map((i) => (i.currentSrc || i.src).slice(0, 1500)),
    content_width: cut ? root.clientWidth : root.scrollWidth,
    screen_width: root.clientWidth,
    text_length: characters,
    small_text_length: small,
    text: (document.body?.innerText ?? "").replace(/[ \t]+/g, " ").replace(/\s*\n\s*/g, "\n").trim().slice(0, 20000),
  };
}
