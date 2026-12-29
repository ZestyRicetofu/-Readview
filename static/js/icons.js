/**
 * 书问 Readview — 统一矢量图标与空态插画组件库（34 项）
 * 规范来源：docs/visual/UI_UPGRADE_AND_ICON_BRIEF.md
 */

const ICON_DEFS = {
  "ic-nav-review": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M3 5.5C3 4.67157 3.67157 4 4.5 4H9.5C10.8807 4 12 5.11929 12 6.5V20C12 18.8954 11.1046 18 10 18H4.5C3.67157 18 3 17.3284 3 16.5V5.5Z\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M21 5.5C21 4.67157 20.3284 4 19.5 4H14.5C13.1193 4 12 5.11929 12 6.5V20C12 18.8954 12.8954 18 14 18H19.5C20.3284 18 21 17.3284 21 16.5V5.5Z\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M6 8.75H9\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M6 12.25H8.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M15.75 4V11.25L17.25 10L18.75 11.25V4\" stroke=\"#D4862F\" stroke-width=\"1.75\"/>"
  },
  "ic-nav-profile": {
    "vb": "0 0 24 24",
    "body": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M3 8.5H21\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M7.75 16.5V14.25\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M12 16.5V12.75\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M16.25 16.5V11\" stroke=\"#D4862F\" stroke-width=\"1.75\"/>"
  },
  "ic-nav-more": {
    "vb": "0 0 24 24",
    "body": "<rect x=\"4\" y=\"4\" width=\"6.5\" height=\"6.5\" rx=\"1.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><rect x=\"13.5\" y=\"4\" width=\"6.5\" height=\"6.5\" rx=\"1.5\" stroke=\"#D4862F\" stroke-width=\"1.75\"/><rect x=\"4\" y=\"13.5\" width=\"6.5\" height=\"6.5\" rx=\"1.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><rect x=\"13.5\" y=\"13.5\" width=\"6.5\" height=\"6.5\" rx=\"1.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-review-date": {
    "vb": "0 0 24 24",
    "body": "<rect x=\"3\" y=\"5.25\" width=\"18\" height=\"15\" rx=\"2\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M8 3.5V6.75\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M16 3.5V6.75\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M3 9.75H21\" stroke=\"currentColor\" stroke-width=\"1.75\"/><circle cx=\"7.75\" cy=\"13.25\" r=\"1.05\" fill=\"currentColor\"/><circle cx=\"12\" cy=\"13.25\" r=\"1.05\" fill=\"currentColor\"/><circle cx=\"16.25\" cy=\"13.25\" r=\"1.2\" fill=\"#D4862F\"/><circle cx=\"7.75\" cy=\"16.75\" r=\"1.05\" fill=\"currentColor\"/><circle cx=\"12\" cy=\"16.75\" r=\"1.05\" fill=\"currentColor\"/><circle cx=\"16.25\" cy=\"16.75\" r=\"1.05\" fill=\"currentColor\"/>"
  },
  "ic-review-book": {
    "vb": "0 0 24 24",
    "body": "<rect x=\"3\" y=\"5\" width=\"4.25\" height=\"15\" rx=\"1\" stroke=\"currentColor\" stroke-width=\"1.75\"/><rect x=\"8.25\" y=\"3.75\" width=\"4.5\" height=\"16.25\" rx=\"1\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M9 11.5H12\" stroke=\"#D4862F\" stroke-width=\"1.75\"/><path d=\"M14.2 5.4L17.6 4.7C18.2 4.58 18.8 4.98 18.92 5.58L20.85 18.4C20.97 19 20.58 19.6 19.98 19.72L16.58 20.42C15.98 20.54 15.38 20.14 15.26 19.54L13.33 6.72C13.21 6.12 13.6 5.52 14.2 5.4Z\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-more-search": {
    "vb": "0 0 24 24",
    "body": "<circle cx=\"10.75\" cy=\"10.75\" r=\"6.75\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M8 9.25H13.5\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M8 12.25H12\" stroke=\"#D4862F\" stroke-width=\"1.5\"/><path d=\"M15.75 15.75L20.25 20.25\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-more-search-mono": {
    "vb": "0 0 24 24",
    "body": "<circle cx=\"10.75\" cy=\"10.75\" r=\"6.75\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M15.75 15.75L20.25 20.25\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-more-recommend": {
    "vb": "0 0 24 24",
    "body": "<circle cx=\"12\" cy=\"12\" r=\"8.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M15.25 8.75L13.4 13.4L8.75 15.25L10.6 10.6L15.25 8.75Z\" stroke=\"currentColor\" stroke-width=\"1.6\"/><path d=\"M15.25 8.75L13.4 13.4L10.6 10.6L15.25 8.75Z\" fill=\"#D4862F\"/>"
  },
  "ic-more-settings": {
    "vb": "0 0 24 24",
    "body": "<circle cx=\"12\" cy=\"12\" r=\"3\" stroke=\"#D4862F\" stroke-width=\"1.75\"/><path d=\"M12 3.5L14.2 4.75L16.7 4.75L18 7L20.2 8.25V10.75L20.2 13.25L20.2 15.75L18 17L16.7 19.25H14.2L12 20.5L9.8 19.25H7.3L6 17L3.8 15.75V13.25V10.75V8.25L6 7L7.3 4.75H9.8L12 3.5Z\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-more-about": {
    "vb": "0 0 24 24",
    "body": "<rect x=\"3.5\" y=\"3.5\" width=\"17\" height=\"17\" rx=\"3\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M12 11.25V16.25\" stroke=\"currentColor\" stroke-width=\"1.75\"/><circle cx=\"12\" cy=\"8\" r=\"1.15\" fill=\"#D4862F\"/>"
  },
  "ic-setting-api": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M9.5 7.5V4.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M14.5 7.5V4.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M6.5 7.5H17.5V11.5C17.5 14.5376 15.0376 17 12 17C8.96243 17 6.5 14.5376 6.5 11.5V7.5Z\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M12 17V20\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-setting-pref": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M4 6.5H13\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M17 6.5H20\" stroke=\"currentColor\" stroke-width=\"1.75\"/><circle cx=\"15\" cy=\"6.5\" r=\"2\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M4 12H7\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M11 12H20\" stroke=\"currentColor\" stroke-width=\"1.75\"/><circle cx=\"9\" cy=\"12\" r=\"2\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M4 17.5H14\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M18 17.5H20\" stroke=\"currentColor\" stroke-width=\"1.75\"/><circle cx=\"16\" cy=\"17.5\" r=\"2\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-setting-ai": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M12 4L20 18.5H4L12 4Z\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M12 4V13.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M12 13.5L20 18.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M12 13.5L4 18.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-setting-data": {
    "vb": "0 0 24 24",
    "body": "<ellipse cx=\"12\" cy=\"6.25\" rx=\"7.5\" ry=\"2.75\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M4.5 6.25V17.75C4.5 19.27 7.86 20.5 12 20.5C16.14 20.5 19.5 19.27 19.5 17.75V6.25\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M4.5 12C4.5 13.52 7.86 14.75 12 14.75C16.14 14.75 19.5 13.52 19.5 12\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-action-star": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M12 3.75L14.55 8.92L20.25 9.75L16.12 13.77L17.1 19.45L12 16.77L6.9 19.45L7.88 13.77L3.75 9.75L9.45 8.92L12 3.75Z\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-action-star-filled": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M12 3.75L14.55 8.92L20.25 9.75L16.12 13.77L17.1 19.45L12 16.77L6.9 19.45L7.88 13.77L3.75 9.75L9.45 8.92L12 3.75Z\" fill=\"#D4862F\" stroke=\"#D4862F\" stroke-width=\"1.75\"/>"
  },
  "ic-action-appeal": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M12 4.25V19.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M7.75 19.5H16.25\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M5 7.5H19\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M6.25 7.5L3.75 13.25C4.3 14.85 5.2 15.5 6.25 15.5C7.3 15.5 8.2 14.85 8.75 13.25L6.25 7.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M17.75 7.5L15.25 13.25C15.8 14.85 16.7 15.5 17.75 15.5C18.8 15.5 19.7 14.85 20.25 13.25L17.75 7.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-action-explain": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M5 4H19C20.1046 4 21 4.89543 21 6V15.5C21 16.6046 20.1046 17.5 19 17.5H10L6 20.5V17.5H5C3.89543 17.5 3 16.6046 3 15.5V6C3 4.89543 3.89543 4 5 4Z\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M9.75 8.75C9.75 7.5 10.75 6.75 12 6.75C13.25 6.75 14.25 7.5 14.25 8.65C14.25 9.65 13.45 10.15 12.65 10.65C12.2 10.95 12 11.3 12 11.9\" stroke=\"currentColor\" stroke-width=\"1.75\"/><circle cx=\"12\" cy=\"14.5\" r=\"0.95\" fill=\"currentColor\"/>"
  },
  "ic-action-shortcuts": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M9.25 9.25V6.75C9.25 5.37 8.13 4.25 6.75 4.25C5.37 4.25 4.25 5.37 4.25 6.75C4.25 8.13 5.37 9.25 6.75 9.25H17.25C18.63 9.25 19.75 8.13 19.75 6.75C19.75 5.37 18.63 4.25 17.25 4.25C15.87 4.25 14.75 5.37 14.75 6.75V17.25C14.75 18.63 15.87 19.75 17.25 19.75C18.63 19.75 19.75 18.63 19.75 17.25C19.75 15.87 18.63 14.75 17.25 14.75H6.75C5.37 14.75 4.25 15.87 4.25 17.25C4.25 18.63 5.37 19.75 6.75 19.75C8.13 19.75 9.25 18.63 9.25 17.25V9.25Z\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-action-sync": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M19.5 11.5C19.25 7.45 15.95 4.25 12 4.25C9.2 4.25 6.75 5.75 5.4 8\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M5 4.75V8.25H8.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M4.5 12.5C4.75 16.55 8.05 19.75 12 19.75C14.8 19.75 17.25 18.25 18.6 16\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M19 19.25V15.75H15.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-action-back": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M19 12H5\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M11 6L5 12L11 18\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-action-arrow-right": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M5 12H19\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M13 6L19 12L13 18\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-action-external": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M13 5H19V11\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M19 5L11 13\" stroke=\"currentColor\" stroke-width=\"1.75\"/><path d=\"M18 14.5V17.5C18 18.6046 17.1046 19.5 16 19.5H6.5C5.39543 19.5 4.5 18.6046 4.5 17.5V8C4.5 6.89543 5.39543 6 6.5 6H9.5\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-action-chevron": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M6.5 9.25L12 14.75L17.5 9.25\" stroke=\"currentColor\" stroke-width=\"1.75\"/>"
  },
  "ic-status-correct": {
    "vb": "0 0 24 24",
    "body": "<circle cx=\"12\" cy=\"12\" r=\"9\" stroke=\"currentColor\" stroke-width=\"2\"/><path d=\"M8.25 12.25L10.75 14.75L16 9.5\" stroke=\"currentColor\" stroke-width=\"2\"/>"
  },
  "ic-status-wrong": {
    "vb": "0 0 24 24",
    "body": "<circle cx=\"12\" cy=\"12\" r=\"9\" stroke=\"currentColor\" stroke-width=\"2\"/><path d=\"M9 9L15 15\" stroke=\"currentColor\" stroke-width=\"2\"/><path d=\"M15 9L9 15\" stroke=\"currentColor\" stroke-width=\"2\"/>"
  },
  "ic-status-partial": {
    "vb": "0 0 24 24",
    "body": "<circle cx=\"12\" cy=\"12\" r=\"9\" stroke=\"currentColor\" stroke-width=\"2\"/><path d=\"M12 3C7.02944 3 3 7.02944 3 12C3 16.9706 7.02944 21 12 21V3Z\" fill=\"currentColor\"/>"
  },
  "ic-status-warning": {
    "vb": "0 0 24 24",
    "body": "<path d=\"M10.42 4.65L3.35 17.15C2.68 18.33 3.53 19.75 4.89 19.75H19.11C20.47 19.75 21.32 18.33 20.65 17.15L13.58 4.65C12.9 3.45 11.1 3.45 10.42 4.65Z\" stroke=\"currentColor\" stroke-width=\"1.85\"/><path d=\"M12 9.5V13.5\" stroke=\"currentColor\" stroke-width=\"1.85\"/><circle cx=\"12\" cy=\"16.4\" r=\"1\" fill=\"currentColor\"/>"
  },
  "illu-empty-book": {
    "vb": "0 0 64 64",
    "body": "<rect x=\"11\" y=\"15\" width=\"42\" height=\"29\" rx=\"4\" fill=\"#1F5246\" fill-opacity=\"0.10\"/><path d=\"M8 49H56\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M13 21C13 19.3431 14.3431 18 16 18H26.5C29.5376 18 32 20.4624 32 23.5V45C32 42.7909 30.2091 41 28 41H16C14.3431 41 13 39.6569 13 38V21Z\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M51 21C51 19.3431 49.6569 18 48 18H37.5C34.4624 18 32 20.4624 32 23.5V45C32 42.7909 33.7909 41 36 41H48C49.6569 41 51 39.6569 51 38V21Z\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M13 42.5C13 43.8807 14.1193 45 15.5 45H28C30 45 31.4 45.8 32 47C32.6 45.8 34 45 36 45H48.5C49.8807 45 51 43.8807 51 42.5\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M18 25.5H26\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M18 30.5H24.5\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M40 18V33L43 30.25L46 33V18\" stroke=\"#D4862F\" stroke-width=\"1.5\"/>"
  },
  "illu-empty-calendar": {
    "vb": "0 0 64 64",
    "body": "<rect x=\"13\" y=\"16\" width=\"38\" height=\"33\" rx=\"4\" fill=\"#1F5246\" fill-opacity=\"0.10\"/><rect x=\"13\" y=\"16\" width=\"38\" height=\"33\" rx=\"4\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M23 11.5V19\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M41 11.5V19\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M13 24.5H51\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M21 31.5H29\" stroke=\"currentColor\" stroke-width=\"1.5\" stroke-opacity=\"0.45\"/><path d=\"M21 37.5H26\" stroke=\"currentColor\" stroke-width=\"1.5\" stroke-opacity=\"0.45\"/><circle cx=\"42\" cy=\"39.5\" r=\"2.25\" fill=\"#D4862F\"/><path d=\"M36 44L41.5 38.5\" stroke=\"#D4862F\" stroke-width=\"1.5\"/>"
  },
  "illu-empty-recommend": {
    "vb": "0 0 64 64",
    "body": "<circle cx=\"41\" cy=\"32\" r=\"13\" fill=\"#1F5246\" fill-opacity=\"0.10\"/><path d=\"M10 49H54\" stroke=\"currentColor\" stroke-width=\"1.5\"/><rect x=\"14\" y=\"21\" width=\"7\" height=\"28\" rx=\"1.5\" stroke=\"currentColor\" stroke-width=\"1.5\"/><rect x=\"21\" y=\"25\" width=\"7\" height=\"24\" rx=\"1.5\" stroke=\"currentColor\" stroke-width=\"1.5\"/><circle cx=\"41\" cy=\"35\" r=\"11\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M45.5 30.5L43 37L36.5 39.5L39 33L45.5 30.5Z\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M45.5 30.5L43 37L39 33L45.5 30.5Z\" fill=\"#D4862F\"/>"
  },
  "illu-empty-search": {
    "vb": "0 0 64 64",
    "body": "<rect x=\"12\" y=\"22\" width=\"32\" height=\"24\" rx=\"3\" fill=\"#1F5246\" fill-opacity=\"0.10\"/><rect x=\"12\" y=\"22\" width=\"32\" height=\"24\" rx=\"3\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M18 30H30\" stroke=\"currentColor\" stroke-width=\"1.5\" stroke-opacity=\"0.5\"/><path d=\"M18 36H26\" stroke=\"currentColor\" stroke-width=\"1.5\" stroke-opacity=\"0.5\"/><circle cx=\"38\" cy=\"29\" r=\"10.5\" fill=\"var(--rv-bg-surface, #FAF8F3)\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M34 26.5C35.5 24.8 38.2 24.5 40.2 25.6\" stroke=\"#D4862F\" stroke-width=\"1.5\"/><path d=\"M45.5 36.5L53 44\" stroke=\"currentColor\" stroke-width=\"1.5\"/>"
  },
  "illu-empty-error": {
    "vb": "0 0 64 64",
    "body": "<path d=\"M18 14H39L46 21V50H18V14Z\" fill=\"#1F5246\" fill-opacity=\"0.10\"/><path d=\"M18 14H39L46 21V50H18V14Z\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M39 14V21H46\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M24 33H29.5\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M34.5 33H40\" stroke=\"currentColor\" stroke-width=\"1.5\"/><path d=\"M31 29.5L33 36.5\" stroke=\"#D4862F\" stroke-width=\"1.5\"/><path d=\"M24 41H36\" stroke=\"currentColor\" stroke-width=\"1.5\" stroke-opacity=\"0.45\"/>"
  },
  "badge-profile-seal": {
    "vb": "0 0 48 48",
    "body": "<path d=\"M31 6H12C8.68629 6 6 8.68629 6 12V36C6 39.3137 8.68629 42 12 42H36C39.3137 42 42 39.3137 42 36V17\" stroke=\"currentColor\" stroke-width=\"2.25\"/><path d=\"M35.5 6H36C39.3137 6 42 8.68629 42 12V12.5\" stroke=\"currentColor\" stroke-width=\"2.25\"/><rect x=\"11\" y=\"11\" width=\"26\" height=\"26\" rx=\"2.5\" stroke=\"currentColor\" stroke-width=\"1.25\" stroke-opacity=\"0.35\"/><path d=\"M17.5 15.5V32.5\" stroke=\"currentColor\" stroke-width=\"2\"/><path d=\"M22.5 19.5H31.5\" stroke=\"currentColor\" stroke-width=\"2\"/><path d=\"M22.5 24H31.5\" stroke=\"#D4862F\" stroke-width=\"2.25\"/><path d=\"M22.5 28.5H28.5\" stroke=\"currentColor\" stroke-width=\"2\"/>"
  },
  "placeholder-book-cover": {
    "vb": "0 0 120 160",
    "body": "<rect x=\"1\" y=\"1\" width=\"118\" height=\"158\" rx=\"6\" fill=\"#F2EEE6\" stroke=\"#E6DFD3\" stroke-width=\"1.5\"/><line x1=\"16\" y1=\"1\" x2=\"16\" y2=\"159\" stroke=\"#D4C9B8\" stroke-width=\"1.5\"/><line x1=\"19\" y1=\"1\" x2=\"19\" y2=\"159\" stroke=\"#FFFFFF\" stroke-opacity=\"0.6\" stroke-width=\"1\"/><rect x=\"30\" y=\"24\" width=\"72\" height=\"112\" rx=\"3\" stroke=\"#1F5246\" stroke-opacity=\"0.14\" stroke-width=\"1\"/><line x1=\"40\" y1=\"120\" x2=\"92\" y2=\"120\" stroke=\"#D4862F\" stroke-opacity=\"0.55\" stroke-width=\"1.5\"/>"
  }
};

export function iconSvg(name, { className = "", size = null, label = "" } = {}) {
  const def = ICON_DEFS[name];
  if (!def) return "";
  const cls = ["rv-icon", className].filter(Boolean).join(" ");
  const sizeAttr = size ? ` width="${size}" height="${size}"` : "";
  const aria = label ? ` role="img" aria-label="${label}"` : ' aria-hidden="true"';
  return `<svg class="${cls}" viewBox="${def.vb}"${sizeAttr} fill="none" stroke-linecap="round" stroke-linejoin="round"${aria}>${def.body}</svg>`;
}

export function illuSvg(name, { className = "", size = 64 } = {}) {
  const def = ICON_DEFS[name];
  if (!def) return "";
  const cls = ["rv-illu", className].filter(Boolean).join(" ");
  return `<svg class="${cls}" viewBox="${def.vb}" width="${size}" height="${size}" fill="none" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${def.body}</svg>`;
}
