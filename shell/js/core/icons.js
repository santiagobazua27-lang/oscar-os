// Iconos de trazo propios de Oscar OS (24×24, trazo redondeado de 1,8 px).
import { html } from '../lib.js';

const P = {
  search: 'M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13Z M15.5 15.5L20 20',
  close: 'M6 6l12 12M18 6L6 18',
  minus: 'M6 12h12',
  maximize: 'M5 7a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2Z',
  restore: 'M8 8V6.5A1.5 1.5 0 0 1 9.5 5h8A1.5 1.5 0 0 1 19 6.5v8a1.5 1.5 0 0 1-1.5 1.5H16 M5 9.5A1.5 1.5 0 0 1 6.5 8h8A1.5 1.5 0 0 1 16 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-8A1.5 1.5 0 0 1 5 17.5Z',
  float: 'M5 9V7a2 2 0 0 1 2-2h4 M19 13v4a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-3 M14 5h5v5 M19 5l-7 7',
  tile: 'M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z M12 4v16 M12 12h8',
  columns: 'M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z M9.3 4v16 M14.7 4v16',
  gridLayout: 'M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z M12 4v16 M4 12h16',
  monocle: 'M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z M8 8h8v8H8Z',
  wifi: 'M2.5 9.5a14 14 0 0 1 19 0 M5.5 12.8a9.5 9.5 0 0 1 13 0 M8.6 16a5 5 0 0 1 6.8 0 M12 19.2h.01',
  wifiOff: 'M2.5 9.5a14 14 0 0 1 5-3 M21.5 9.5a14 14 0 0 0-8.5-3.7 M8.6 16a5 5 0 0 1 6.8 0 M12 19.2h.01 M3.5 3.5l17 17',
  bluetooth: 'M7 7.5l10 9-5 4.5V3l5 4.5-10 9',
  moon: 'M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z',
  sun: 'M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8Z M12 2.5v2 M12 19.5v2 M2.5 12h2 M19.5 12h2 M5.3 5.3l1.4 1.4 M17.3 17.3l1.4 1.4 M5.3 18.7l1.4-1.4 M17.3 6.7l1.4-1.4',
  contrast: 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17Z M12 3.5v17',
  sunset: 'M4 17.5h16 M7 17.5a5 5 0 0 1 10 0 M12 5.5v3 M5.6 10.4l1.6 1.2 M18.4 10.4l-1.6 1.2 M8 20.5h8',
  volume: 'M4 9.5h3.5L12 6v12l-4.5-3.5H4Z M15.5 9a4 4 0 0 1 0 6 M18 6.5a7.5 7.5 0 0 1 0 11',
  volumeMute: 'M4 9.5h3.5L12 6v12l-4.5-3.5H4Z M16 9.5l5 5 M21 9.5l-5 5',
  brightness: 'M12 8.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7Z M12 3v2.2 M12 18.8V21 M3 12h2.2 M18.8 12H21 M5.6 5.6l1.6 1.6 M16.8 16.8l1.6 1.6 M5.6 18.4l1.6-1.6 M16.8 7.2l1.6-1.6',
  battery: 'M3.5 8.5A1.5 1.5 0 0 1 5 7h12a1.5 1.5 0 0 1 1.5 1.5v7A1.5 1.5 0 0 1 17 17H5a1.5 1.5 0 0 1-1.5-1.5Z M21 10.5v3',
  power: 'M12 3.5v8 M7 6.5a7.5 7.5 0 1 0 10 0',
  sliders: 'M4 7h9 M17 7h3 M4 17h3 M11 17h9 M15 5v4 M9 15v4',
  controls: 'M4 7.5A3.5 3.5 0 0 1 7.5 4h9a3.5 3.5 0 0 1 0 7h-9A3.5 3.5 0 0 1 4 7.5Z M16.5 6a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3Z M4 16.5A3.5 3.5 0 0 1 7.5 13h9a3.5 3.5 0 0 1 0 7h-9A3.5 3.5 0 0 1 4 16.5Z M7.5 15a1.5 1.5 0 1 0 0 3a1.5 1.5 0 1 0 0-3Z',
  logout: 'M14 4h3.5A1.5 1.5 0 0 1 19 5.5v13a1.5 1.5 0 0 1-1.5 1.5H14 M10 8l-4 4 4 4 M6 12h9',
  restart: 'M4.5 12a7.5 7.5 0 1 0 2.2-5.3 M4.5 4.5v4h4',
  apps: 'M5 5h4.5v4.5H5Z M14.5 5H19v4.5h-4.5Z M5 14.5h4.5V19H5Z M14.5 14.5H19V19h-4.5Z',
  keyboard: 'M3.5 7.5A1.5 1.5 0 0 1 5 6h14a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 19 18H5a1.5 1.5 0 0 1-1.5-1.5Z M7 10h.01 M10 10h.01 M13 10h.01 M16 10h.01 M8 14h8',
  info: 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17Z M12 11v5 M12 8h.01',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  checkCircle: 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17Z M8.5 12.2l2.4 2.4 4.6-5',
  alert: 'M12 4l9 15.5H3Z M12 10v4 M12 17h.01',
  xCircle: 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17Z M9.5 9.5l5 5 M14.5 9.5l-5 5',
  download: 'M12 4v11 M7.5 10.5L12 15l4.5-4.5 M5 19.5h14',
  trash: 'M4.5 7h15 M9.5 7V5h5v2 M6.5 7l1 12.5h9l1-12.5 M10 11v5 M14 11v5',
  refresh: 'M19.5 12a7.5 7.5 0 1 1-2.2-5.3 M19.5 4.5v4h-4',
  arrowLeft: 'M19 12H5 M11 6l-6 6 6 6',
  arrowRight: 'M5 12h14 M13 6l6 6-6 6',
  arrowUp: 'M12 19V5 M6 11l6-6 6 6',
  chevronRight: 'M9.5 6l6 6-6 6',
  chevronLeft: 'M14.5 6l-6 6 6 6',
  chevronDown: 'M6 9.5l6 6 6-6',
  folder: 'M3.5 7A1.5 1.5 0 0 1 5 5.5h4.3l2 2H19A1.5 1.5 0 0 1 20.5 9v8.5A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5Z',
  file: 'M6.5 3.5h7l4 4v12a1 1 0 0 1-1 1h-10a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1Z M13.5 3.5v4h4',
  text: 'M6.5 3.5h7l4 4v12a1 1 0 0 1-1 1h-10a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1Z M13.5 3.5v4h4 M8.5 12h7 M8.5 15h7 M8.5 18h4',
  image: 'M4.5 6A1.5 1.5 0 0 1 6 4.5h12A1.5 1.5 0 0 1 19.5 6v12a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 18Z M4.5 16l4.5-4.5 4 4 2.5-2.5 4 4 M15 8.5h.01',
  music: 'M9 17.5a2.5 2.5 0 1 1-5 0a2.5 2.5 0 1 1 5 0Z M19 15.5a2.5 2.5 0 1 1-5 0a2.5 2.5 0 1 1 5 0Z M9 17.5V6l10-2v11.5',
  video: 'M4 7A1.5 1.5 0 0 1 5.5 5.5h9A1.5 1.5 0 0 1 16 7v10a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 4 17Z M16 10.5l4.5-3v9l-4.5-3',
  code: 'M8.5 7L3.5 12l5 5 M15.5 7l5 5-5 5 M13.5 5l-3 14',
  archive: 'M4 5.5h16v4H4Z M5.5 9.5v9h13v-9 M10 13h4',
  pdf: 'M6.5 3.5h7l4 4v12a1 1 0 0 1-1 1h-10a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1Z M13.5 3.5v4h4 M8.5 13h7 M8.5 16.5h5',
  home: 'M4 11l8-6.5 8 6.5 M6 9.5v10h4.5V14h3v5.5H18v-10',
  desktop: 'M3.5 5.5A1.5 1.5 0 0 1 5 4h14a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 19 16H5a1.5 1.5 0 0 1-1.5-1.5Z M9 20h6 M12 16v4',
  plus: 'M12 5v14 M5 12h14',
  edit: 'M4.5 19.5l1-4.5L15 5.5a2.1 2.1 0 0 1 3 3L8.5 18Z M13.5 7l3 3',
  eye: 'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6Z',
  list: 'M8.5 6.5h11 M8.5 12h11 M8.5 17.5h11 M4.5 6.5h.01 M4.5 12h.01 M4.5 17.5h.01',
  gridView: 'M4.5 4.5h6v6h-6Z M13.5 4.5h6v6h-6Z M4.5 13.5h6v6h-6Z M13.5 13.5h6v6h-6Z',
  copy: 'M8.5 8.5A1.5 1.5 0 0 1 10 7h8a1.5 1.5 0 0 1 1.5 1.5v10A1.5 1.5 0 0 1 18 20h-8a1.5 1.5 0 0 1-1.5-1.5Z M15.5 7V5.5A1.5 1.5 0 0 0 14 4H6a1.5 1.5 0 0 0-1.5 1.5v10A1.5 1.5 0 0 0 6 17h2.5',
  shield: 'M12 3.5l7 3v5.5c0 4.2-3 7.4-7 8.5-4-1.1-7-4.3-7-8.5V6.5Z',
  shieldCheck: 'M12 3.5l7 3v5.5c0 4.2-3 7.4-7 8.5-4-1.1-7-4.3-7-8.5V6.5Z M9 12l2 2 4-4',
  star: 'M12 4l2.4 5 5.4.7-4 3.8 1 5.4L12 16.3 7.2 18.9l1-5.4-4-3.8 5.4-.7Z',
  sparkle: 'M12 3.5l1.8 5.2 5.2 1.8-5.2 1.8L12 17.5l-1.8-5.2L5 10.5l5.2-1.8Z M18.5 16l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8Z',
  leaf: 'M5 19c0-8 5-13.5 14.5-14.5C19 14 13.5 19 5 19Z M5 19l7-7',
  pin: 'M9 4h6l-1 5 3 3H7l3-3Z M12 12v8',
  external: 'M14 4.5h5.5V10 M19.5 4.5L11 13 M17.5 13.5v4.5a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 18V8A1.5 1.5 0 0 1 6 6.5h4.5',
  link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1 M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  clock: 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17Z M12 7.5V12l3 2',
  cpu: 'M7 7h10v10H7Z M9.5 9.5h5v5h-5Z M9 3.5V7 M15 3.5V7 M9 17v3.5 M15 17v3.5 M3.5 9H7 M3.5 15H7 M17 9h3.5 M17 15h3.5',
  globe: 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17Z M3.5 12h17 M12 3.5c2.3 2.3 3.5 5.2 3.5 8.5S14.3 18.2 12 20.5C9.7 18.2 8.5 15.3 8.5 12S9.7 5.8 12 3.5Z',
  window: 'M4 6.5A1.5 1.5 0 0 1 5.5 5h13A1.5 1.5 0 0 1 20 6.5v11a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5Z M4 9h16',
  calculator: 'M6 3.5h12a1 1 0 0 1 1 1v15a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1Z M8 7h8v3H8Z M8.5 13.5h.01 M12 13.5h.01 M15.5 13.5h.01 M8.5 17h.01 M12 17h.01 M15.5 17h.01',
  bell: 'M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15Z M10 20.5a2 2 0 0 0 4 0',
  user: 'M12 4a4 4 0 1 0 0 8a4 4 0 1 0 0-8Z M4.5 20a7.5 7.5 0 0 1 15 0',
  wind: 'M3.5 9h11a2.5 2.5 0 1 0-2.5-2.5 M3.5 13h15a2.5 2.5 0 1 1-2.5 2.5 M3.5 17h7',
  compass: 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17Z M15.5 8.5l-2 5-5 2 2-5Z',
  installed: 'M12 4v9 M8 9.5l4 4 4-4 M4.5 15.5v2a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-2',
  activity: 'M3.5 12h4l2.5-6 4 12 2.5-6h4',
  lock: 'M7.5 10.5V8a4.5 4.5 0 0 1 9 0v2.5 M5.5 12A1.5 1.5 0 0 1 7 10.5h10a1.5 1.5 0 0 1 1.5 1.5v6.5A1.5 1.5 0 0 1 17 20H7a1.5 1.5 0 0 1-1.5-1.5Z M12 14.2v2.6',
  headphones: 'M4 15v-3a8 8 0 0 1 16 0v3 M4 14.5A1.5 1.5 0 0 1 5.5 13H7a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1H5.5A1.5 1.5 0 0 1 4 18.5Z M20 14.5a1.5 1.5 0 0 0-1.5-1.5H17a1 1 0 0 0-1 1v5a1 1 0 0 0 1 1h1.5a1.5 1.5 0 0 0 1.5-1.5Z',
  mic: 'M12 3.5a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0v-5a3 3 0 0 0-3-3Z M6 11a6 6 0 0 0 12 0 M12 17v3.5 M9 20.5h6',
  mouse: 'M12 3.5a5.5 5.5 0 0 0-5.5 5.5v6a5.5 5.5 0 0 0 11 0V9A5.5 5.5 0 0 0 12 3.5Z M12 7v3',
  phone: 'M8 3.5h8a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5H8A1.5 1.5 0 0 1 6.5 19V5A1.5 1.5 0 0 1 8 3.5Z M11 17.5h2',
  speaker: 'M7 3.5h10a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5H7A1.5 1.5 0 0 1 5.5 19V5A1.5 1.5 0 0 1 7 3.5Z M12 10a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7Z M12 6.5h.01',
  moonClock: 'M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z M15.5 3.5v2 M19 6.5h2',
  // categorías de la tienda
  audiovideo: 'M5 5.5h14A1.5 1.5 0 0 1 20.5 7v10a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 17V7A1.5 1.5 0 0 1 5 5.5Z M10 9l5 3-5 3Z',
  development: 'M8.5 7L3.5 12l5 5 M15.5 7l5 5-5 5 M13.5 5l-3 14',
  education: 'M2.5 9.5L12 5l9.5 4.5L12 14Z M6.5 11.5v4.5c3.5 2.5 7.5 2.5 11 0v-4.5 M21.5 9.5v5',
  game: 'M7 8h10a4.5 4.5 0 0 1 4.3 5.9l-.9 2.7a2.2 2.2 0 0 1-3.8.6L15 15H9l-1.6 2.2a2.2 2.2 0 0 1-3.8-.6l-.9-2.7A4.5 4.5 0 0 1 7 8Z M8 10.5v3 M6.5 12h3 M15.5 11h.01 M17.5 13h.01',
  graphics: 'M12 3.5a8.5 8.5 0 0 0 0 17c1.4 0 1.8-1 1.4-2.1-.5-1.2.2-2.4 1.6-2.4h1.5a4 4 0 0 0 4-4c0-4.7-3.8-8.5-8.5-8.5Z M7.5 11h.01 M10 7.5h.01 M14.5 7.5h.01',
  healthfitness: 'M12 19.5s-7.5-4.4-7.5-10A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 7.5 2.5c0 5.6-7.5 10-7.5 10Z',
  network: 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17Z M3.5 12h17 M12 3.5c2.3 2.3 3.5 5.2 3.5 8.5S14.3 18.2 12 20.5C9.7 18.2 8.5 15.3 8.5 12S9.7 5.8 12 3.5Z',
  office: 'M8 6.5V5a1.5 1.5 0 0 1 1.5-1.5h5A1.5 1.5 0 0 1 16 5v1.5 M4.5 8A1.5 1.5 0 0 1 6 6.5h12A1.5 1.5 0 0 1 19.5 8v10a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 18Z M4.5 12.5h15',
  science: 'M9.5 3.5h5 M10.5 3.5v6L5 19a1 1 0 0 0 .9 1.5h12.2A1 1 0 0 0 19 19l-5.5-9.5v-6 M7.5 15h9',
  system: 'M7 7h10v10H7Z M9.5 9.5h5v5h-5Z M9 3.5V7 M15 3.5V7 M9 17v3.5 M15 17v3.5 M3.5 9H7 M3.5 15H7 M17 9h3.5 M17 15h3.5',
  usb: 'M9.5 3.5h5v4.5h-5Z M7.5 8h9v9a3 3 0 0 1-3 3h-3a3 3 0 0 1-3-3Z M11 5.5h.01 M13 5.5h.01',
  eject: 'M12 5.5l6.5 7.5h-13Z M5.5 17.5h13',
  cut: 'M7 14.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5Z M17 14.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5Z M8.6 15.2L17.5 4 M15.4 15.2L6.5 4',
  paste: 'M9 4h6v3H9Z M8 5.5H6.5A1.5 1.5 0 0 0 5 7v12a1.5 1.5 0 0 0 1.5 1.5h11A1.5 1.5 0 0 0 19 19V7a1.5 1.5 0 0 0-1.5-1.5H16 M8.5 12h7 M8.5 15.5h5',
  undo: 'M9 6.5L4.5 11 9 15.5 M4.5 11h10a4.5 4.5 0 0 1 0 9H12',
  drive: 'M4 13.5l2-7A1.5 1.5 0 0 1 7.5 5.5h9A1.5 1.5 0 0 1 18 6.5l2 7 M4 13.5h16v4a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5Z M16.5 16.2h.01',
  screenshot: 'M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8 M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8 M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16 M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16 M12 9.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5Z',
  monitor: 'M3.5 5.5A1.5 1.5 0 0 1 5 4h14a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 19 16H5a1.5 1.5 0 0 1-1.5-1.5Z M9 20h6 M12 16v4',
  play: 'M8 5.5v13l10.5-6.5Z',
  pause: 'M8.5 5.5v13 M15.5 5.5v13',
  next: 'M6 5.5v13l9-6.5Z M18 5.5v13',
  prev: 'M18 5.5v13l-9-6.5Z M6 5.5v13',
  calendar: 'M4.5 7A1.5 1.5 0 0 1 6 5.5h12A1.5 1.5 0 0 1 19.5 7v11.5A1.5 1.5 0 0 1 18 20H6a1.5 1.5 0 0 1-1.5-1.5Z M4.5 10h15 M8.5 3.5v4 M15.5 3.5v4',
  key: 'M14.5 4a5.5 5.5 0 1 0 0 11a5.5 5.5 0 1 0 0-11Z M10.6 13.4L4 20 M7 17l2.5 2.5 M15.5 8.5h.01',
  vpn: 'M12 3.5l7 3v5c0 4.3-3 7.6-7 9-4-1.4-7-4.7-7-9v-5Z M9.5 11.5h5v4h-5Z M10.5 11.5V10a1.5 1.5 0 0 1 3 0v1.5',
  update: 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17Z M12 16V8.5 M8.5 11.5L12 8l3.5 3.5',
  touchpad: 'M4.5 6A1.5 1.5 0 0 1 6 4.5h12A1.5 1.5 0 0 1 19.5 6v12a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 18Z M4.5 15h15 M12 15v4.5',
  switcher: 'M4 7.5A1.5 1.5 0 0 1 5.5 6H14a1.5 1.5 0 0 1 1.5 1.5V16a1.5 1.5 0 0 1-1.5 1.5H5.5A1.5 1.5 0 0 1 4 16Z M18.5 8.5v8a3 3 0 0 1-3 3H7.5',
  gauge: 'M4.5 16a7.5 7.5 0 1 1 15 0 M12 16l3.5-4.5 M7 16h.01 M17 16h.01',
  zap: 'M13 3.5L5.5 13.5h6l-1 7 7.5-10h-6Z',
  hand: 'M8 12V6.5a1.5 1.5 0 0 1 3 0V11 M11 10V5a1.5 1.5 0 0 1 3 0v5 M14 10V6.5a1.5 1.5 0 0 1 3 0V14a6 6 0 0 1-6 6h-.5a5.5 5.5 0 0 1-4.6-2.5L4 14.5a1.5 1.5 0 0 1 2.4-1.8L8 14.5',
  language: 'M4 5.5h9 M8.5 4v1.5 M11 5.5c-.8 3.6-3.2 6.4-6.5 8 M6.5 9c1 1.9 2.6 3.4 4.5 4.5 M13 20l3.5-8.5L20 20 M14.2 17.2h4.6',
  utility: 'M14.5 4.5a4.5 4.5 0 0 0-4.2 6.1L4.5 16.4a2.1 2.1 0 0 0 3 3l5.8-5.8a4.5 4.5 0 0 0 6.1-4.2l-2.6 2.6-3.1-.9-.9-3.1Z',
};
P.documents = P.text;
P.downloads = P.download;
P.pictures = P.image;
P.videos = P.video;
P.document = P.pdf;
P.audio = P.music;

export function Icon({ name, class: cls = '', title }) {
  const d = P[name] || P.info;
  return html`<svg class=${cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
    stroke-linecap="round" stroke-linejoin="round" aria-hidden=${title ? undefined : 'true'} role=${title ? 'img' : undefined}>
    ${title ? html`<title>${title}</title>` : null}
    <path d=${d} />
    ${name === 'contrast' ? html`<path d="M12 3.5a8.5 8.5 0 0 1 0 17Z" fill="currentColor" stroke="none" />` : null}
  </svg>`;
}

export const icon = (name, cls) => html`<${Icon} name=${name} class=${cls} />`;

export function BatteryIcon({ percent = 100, charging = false }) {
  const w = Math.max(1, Math.round((Math.min(100, percent) / 100) * 11));
  return html`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path d=${P.battery} />
    <rect x="5.5" y="9" width=${w} height="6" rx="1" fill="currentColor" stroke="none" opacity=${percent <= 15 ? 1 : 0.85} />
    ${charging ? html`<path d="M11.5 8.5l-2 3.5h3l-2 3.5" stroke="var(--panel-solid)" stroke-width="1.4" />` : null}
  </svg>`;
}

/** Intensidad de una red Wi‑Fi: tres arcos que se encienden según el nivel (0–3). */
export function WifiBars({ level = 3, locked = false }) {
  const arc = (d, on) => html`<path d=${d} opacity=${on ? 1 : 0.25} />`;
  return html`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    ${arc('M2.5 9.5a14 14 0 0 1 19 0', level >= 3)}
    ${arc('M5.5 12.8a9.5 9.5 0 0 1 13 0', level >= 2)}
    ${arc('M8.6 16a5 5 0 0 1 6.8 0', level >= 1)}
    <path d="M12 19.2h.01" />
    ${locked ? html`<path d="M17.6 18.2v-1.1a1.6 1.6 0 0 1 3.2 0v1.1 M16.9 18.2h4.6v3.3h-4.6Z" stroke-width="1.5" />` : null}
  </svg>`;
}

/** Icono de un dispositivo Bluetooth según su tipo de BlueZ (audio-headphones, input-mouse…). */
export function bluetoothIcon(kind = '') {
  if (/headphone|headset|audio-card/.test(kind)) return 'headphones';
  if (/speaker/.test(kind)) return 'speaker';
  if (/mouse/.test(kind)) return 'mouse';
  if (/keyboard/.test(kind)) return 'keyboard';
  if (/gaming|joystick/.test(kind)) return 'game';
  if (/phone/.test(kind)) return 'phone';
  if (/computer|display/.test(kind)) return 'desktop';
  return 'bluetooth';
}
