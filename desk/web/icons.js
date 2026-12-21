// Only literals and other templates may contribute markup.
class Markup {
  constructor(value) { this.value = value; }
  toString() { return this.value; }
}
const escape = value => {
  if (value instanceof Markup) return value.value;
  if (Array.isArray(value)) return value.map(escape).join("");
  if (value == null || value === false) return "";
  return String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#39;");
};
export function h(parts, ...args) {
  return new Markup(parts.reduce((s, part, n) => s + part + escape(args[n]), ""));
}

const strokes = {
  plus: "M12 5v14M5 12h14",
  close: "m6 6 12 12M6 18 18 6",
  right: "m9 6 6 6-6 6",
  down: "m6 9 6 6 6-6",
  next: "M4 12h15m-6-6 6 6-6 6",
  back: "M20 12H5m6 6-6-6 6-6",
  search: "M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0zm-1.8 4.7L21 21",
  folder: "M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 10h18",
  file: "M6 2.8h8l5 5V20q0 1.2-1.2 1.2H6q-1.2 0-1.2-1.2V4q0-1.2 1.2-1.2zM14 3v5h5M8.5 12H15m-6.5 4h5",
  csv: "M5 3.5h14q1.5 0 1.5 1.5v14q0 1.5-1.5 1.5H5q-1.5 0-1.5-1.5V5q0-1.5 1.5-1.5zm-1.5 5h17m-17 6h17M10 8.5v12",
  upload: "M12 16V4m-5 5 5-5 5 5M4 15v3.5q0 1.5 1.5 1.5h13q1.5 0 1.5-1.5V15",
  cloud: "M6.3 18.2a4.8 4.8 0 0 1-1-9.2 7 7 0 0 1 13.3-.4A5 5 0 0 1 18 18.2M12 21V10m-4 4 4-4 4 4",
  download: "M12 3v12l-5-5m5 5 5-5M4 16v3q0 1.5 1.5 1.5h13q1.5 0 1.5-1.5v-3",
  settings: "M3 6h5m4 0h9M3 12h11m4 0h3M3 18h3m4 0h11M8 6a2 2 0 1 1 4 0 2 2 0 1 1-4 0m6 6a2 2 0 1 1 4 0 2 2 0 1 1-4 0M6 18a2 2 0 1 1 4 0 2 2 0 1 1-4 0",
  check: "m5 12 4.5 4.5L19 7",
  done: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0m-13 0 3 3 5-6",
  menu: "M3 5h18M3 12h18M3 19h18",
  expand: "M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5",
  help: "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M9 9a3 3 0 1 1 5 2.25c-1.4 1.1-2 1.2-2 2.6m0 3h.01",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5.5M12 7.5h.01",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3.6 2",
  power: "M12 2.5V12M6.3 5.7a9 9 0 1 0 11.4 0",
  reload: "M20 5v5h-5M4 19v-5h5M20 10a8.3 8.3 0 0 0-15.2-2M4 14a8.3 8.3 0 0 0 15.2 2",
  star: "M10.2 4.5c.9 5.7 2.7 7.6 8.5 8.5-5.8.9-7.6 2.8-8.5 8.5-.9-5.7-2.8-7.6-8.5-8.5 5.7-.9 7.6-2.8 8.5-8.5ZM19 2v6m-3-3h6",
  bolt: "M13 2 4 14h7l-1 8 10-13h-8z",
  layers: "m12 2 10 5-10 5L2 7zm-10 10 10 5 10-5M2 17l10 5 10-5",
  sample: "M9 3h6m-5 0v6L4 19a1.3 1.3 0 0 0 1 2h14a1.3 1.3 0 0 0 1-2L14 9V3M7 14h10",
  home: "m3 11 9-8 9 8M5 10v10h5v-6h4v6h5V10",
  tray: "m3 13 3-8h12l3 8v5q0 2-2 2H5q-2 0-2-2ZM3 13h5a4 4 0 0 0 8 0h5",
  pen: "M14.5 5.5 18.6 9.6M4 20l4.6-1.1L21 6.5 17.5 3 5 15.4z",
  eye: "M2 12C7 2 17 2 22 12 17 22 7 22 2 12Zm13 0a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  book: "M12 6c-3-2-6-2-10-1v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1Zm0 0v14",
  key: "M3 6q0-2 2-2h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2zM7 9l3 3-3 3m5 0h5",
  pin: "M19 10v7l-7 4-7-4v-7zM8 10V7a4 4 0 0 1 8 0v3M12 14v2",
};
export function icon(name, size=18) {
  return h`<svg class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${strokes[name]}"/></svg>`;
}

export const illustration = h`
<svg class="art" viewBox="0 0 218 122" fill="none" aria-hidden="true">
  <defs>
    <linearGradient id="cover" x1="39" y1="55" x2="132" y2="110" gradientUnits="userSpaceOnUse">
      <stop stop-color="#a898ff"/><stop offset="1" stop-color="#6153db"/>
    </linearGradient>
    <linearGradient id="back" x1="65" y1="23" x2="157" y2="101" gradientUnits="userSpaceOnUse">
      <stop stop-color="#8f83ee"/><stop offset="1" stop-color="#4434ac"/>
    </linearGradient>
  </defs>
  <ellipse cx="110" cy="110" rx="74" ry="6" fill="#e9e7fd"/>
  <path d="M61 98C13 84 11 45 49 39M145 110c54-9 71-47 43-57-23-7-29 15-16 20 20 8 27-30 17-46"
        stroke="#b2aceb" stroke-width="1.6" stroke-linecap="round" stroke-dasharray="2 5"/>
  <g transform="rotate(-5 96 66)">
    <path d="M53 38q0-7 7-7h31l12 10h51q7 0 7 7v51q0 9-9 9H62q-9 0-9-9Z" fill="url(#back)"/>
    <g transform="rotate(17 113 71)">
      <rect x="82" y="12" width="72" height="84" rx="6" fill="#e5e3ff" stroke="#aba4f8"/>
      <rect x="71" y="19" width="73" height="83" rx="6" fill="white" stroke="#ccc8ff" stroke-width="1.5"/>
      <g stroke="#c2bef2" stroke-width="3.5" stroke-linecap="round">
        <path d="M84 34h22M84 44h31M84 54h42"/>
      </g>
      <path d="m122 34 4 4 8-10" stroke="#796bee" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
    <path d="M55 105 38 63c-2-5 .3-9 6-9h36c9 0 10 10 20 10h34q7 0 9 7l12 36-90 2q-7 0-10-4Z" fill="url(#cover)" stroke="#7665e4" stroke-width="1.1"/>
    <path d="M42 56h37c8 0 13 10 20 10h33" stroke="white" stroke-opacity=".4" stroke-linecap="round" stroke-width="1.8"/>
    <path d="m75 76 18 0m-15 7h11" stroke="#eae7ff" stroke-width="3.5" stroke-linecap="round"/>
  </g>
  <path d="M175 9q1 12 12 13-11 1-12 13-2-12-13-13 11-1 13-13Z" fill="#f9b968"/>
  <path d="M48 9q2 8 9 9-7 1-9 9-1-8-9-9 8-1 9-9Z" fill="#afa2ff"/>
  <circle cx="22" cy="66" r="3.5" fill="#efb964"/>
  <circle cx="190" cy="90" r="3" fill="#aca1ff"/>
</svg>`;
