import './style.css';
import Map from 'ol/Map.js';
import View from 'ol/View.js';
import TileLayer from 'ol/layer/Tile.js';
import VectorLayer from 'ol/layer/Vector.js';
import XYZ from 'ol/source/XYZ.js';
import VectorSource from 'ol/source/Vector.js';
import Feature from 'ol/Feature.js';
import Point from 'ol/geom/Point.js';
import { fromLonLat } from 'ol/proj.js';
import Overlay from 'ol/Overlay.js';
import { Style, Fill, Stroke, Circle as CircleStyle } from 'ol/style.js';

const API = 'http://localhost:8002';

// ── Country centroids (ISO-2 and FIPS codes → [lon, lat]) ────────────────────
const COORDS = {
  // ISO-2 codes
  US:[-95.7,37.1],GB:[-3.4,55.4],FR:[2.2,46.2],DE:[10.5,51.2],CN:[104.2,35.9],
  RU:[105.3,61.5],IN:[79.0,20.6],AU:[133.8,-25.3],CA:[-96.8,56.1],BR:[-51.9,-14.2],
  MX:[-102.6,23.6],JP:[138.3,36.2],KR:[127.8,35.9],ZA:[25.1,-29.0],NG:[8.7,9.1],
  EG:[30.8,26.8],SA:[45.1,23.9],IR:[53.7,32.4],TR:[35.2,39.0],IT:[12.6,41.9],
  ES:[-3.7,40.5],PL:[19.1,51.9],UA:[31.2,48.4],PK:[69.4,30.4],AF:[67.7,33.9],
  IQ:[43.7,33.2],SY:[38.3,34.8],IL:[34.8,31.1],PS:[35.1,32.0],ID:[113.9,-0.8],
  PH:[121.8,12.9],VN:[108.3,14.1],TH:[101.0,15.9],MY:[109.7,4.2],MM:[96.0,16.9],
  BD:[90.4,23.7],KE:[37.9,0.0],ET:[40.5,9.1],GH:[-1.0,8.0],TZ:[34.9,-6.4],
  AR:[-63.6,-38.4],CO:[-74.3,4.6],VE:[-66.6,6.4],CL:[-71.5,-35.7],PE:[-75.0,-9.2],
  AT:[14.6,47.5],BE:[4.5,50.5],NL:[5.3,52.1],SE:[18.6,60.1],NO:[8.5,60.5],
  DK:[10.0,56.3],FI:[25.8,61.9],PT:[-8.2,39.4],GR:[21.8,39.1],RO:[25.0,45.9],
  HU:[19.5,47.2],CZ:[15.5,49.8],AE:[53.8,23.4],QA:[51.2,25.4],
  KW:[47.5,29.3],LB:[35.9,33.9],JO:[36.2,31.2],LY:[17.2,26.3],TN:[9.5,33.9],
  DZ:[1.7,28.0],MA:[-7.1,31.8],SD:[30.0,12.9],SO:[46.2,5.2],YE:[47.6,15.6],
  NZ:[174.9,-40.9],SG:[103.8,1.4],HK:[114.1,22.4],TW:[120.9,23.7],IE:[-8.2,53.1],
  CH:[8.2,46.8],SK:[19.7,48.7],HR:[15.2,45.1],RS:[21.0,44.0],BG:[25.5,42.7],
  LK:[80.8,7.9],UG:[32.3,1.4],MZ:[35.5,-18.7],ZW:[29.2,-19.0],CI:[-5.6,7.5],
  KH:[105.0,12.6],LA:[103.0,17.9],KP:[127.5,40.3],
  // FIPS codes stored as-is in the DB
  AJ:[47.4,40.1],AM:[45.0,40.2],AO:[17.9,-11.2],BF:[-1.6,12.4],CD:[18.7,15.5],
  CS:[-84.1,9.7],CT:[20.9,6.6],CU:[-77.8,21.5],CY:[33.4,35.1],DJ:[42.6,11.8],
  GA:[-15.3,13.4],GJ:[-61.7,12.1],JM:[-77.3,18.1],KV:[20.9,42.6],LS:[28.2,-29.6],
  MG:[103.8,46.9],MI:[34.3,-13.3],ML:[-2.0,17.6],MT:[14.4,35.9],NP:[84.1,28.4],
  NU:[-85.2,12.9],OM:[57.5,21.5],PP:[143.9,-6.3],RQ:[-66.6,18.2],RW:[29.9,-1.9],
  SF:[25.1,-29.0],ST:[-61.0,13.9],WA:[18.5,-22.0],
  // ISO-2 for future pipeline runs
  AZ:[47.4,40.1],TD:[18.7,15.5],CR:[-84.1,9.7],CF:[20.9,6.6],GM:[-15.3,13.4],
  GD:[-61.7,12.1],XK:[20.9,42.6],MN:[103.8,46.9],MW:[34.3,-13.3],NI:[-85.2,12.9],
  PG:[143.9,-6.3],PR:[-66.6,18.2],LC:[-61.0,13.9],NA:[18.5,-22.0],ZM:[28.3,-13.1],
  CM:[12.3,5.7],TG:[0.8,8.7],
};

// ── Country display names ─────────────────────────────────────────────────────
const COUNTRY_NAMES = {
  US:'United States',GB:'United Kingdom',FR:'France',DE:'Germany',CN:'China',
  RU:'Russia',IN:'India',AU:'Australia',CA:'Canada',BR:'Brazil',MX:'Mexico',
  JP:'Japan',KR:'South Korea',ZA:'South Africa',NG:'Nigeria',EG:'Egypt',
  SA:'Saudi Arabia',IR:'Iran',TR:'Turkey',IT:'Italy',ES:'Spain',PL:'Poland',
  UA:'Ukraine',PK:'Pakistan',AF:'Afghanistan',IQ:'Iraq',SY:'Syria',IL:'Israel',
  PS:'Palestine',ID:'Indonesia',PH:'Philippines',VN:'Vietnam',TH:'Thailand',
  MY:'Malaysia',MM:'Myanmar',BD:'Bangladesh',KE:'Kenya',ET:'Ethiopia',GH:'Ghana',
  TZ:'Tanzania',AR:'Argentina',CO:'Colombia',VE:'Venezuela',CL:'Chile',PE:'Peru',
  AT:'Austria',BE:'Belgium',NL:'Netherlands',SE:'Sweden',NO:'Norway',DK:'Denmark',
  FI:'Finland',PT:'Portugal',GR:'Greece',RO:'Romania',HU:'Hungary',CZ:'Czechia',
  AE:'UAE',QA:'Qatar',KW:'Kuwait',LB:'Lebanon',JO:'Jordan',LY:'Libya',
  TN:'Tunisia',DZ:'Algeria',MA:'Morocco',SD:'Sudan',SO:'Somalia',YE:'Yemen',
  NZ:'New Zealand',SG:'Singapore',HK:'Hong Kong',TW:'Taiwan',IE:'Ireland',
  CH:'Switzerland',SK:'Slovakia',HR:'Croatia',RS:'Serbia',BG:'Bulgaria',
  LK:'Sri Lanka',UG:'Uganda',MZ:'Mozambique',ZW:'Zimbabwe',CI:"Côte d'Ivoire",
  KH:'Cambodia',LA:'Laos',KP:'North Korea',
  AJ:'Azerbaijan',AM:'Armenia',AO:'Angola',BF:'Burkina Faso',CD:'Chad',
  CS:'Costa Rica',CT:'C. African Rep.',CU:'Cuba',CY:'Cyprus',DJ:'Djibouti',
  GA:'Gambia',GJ:'Grenada',JM:'Jamaica',KV:'Kosovo',LS:'Lesotho',
  MG:'Mongolia',MI:'Malawi',ML:'Mali',MT:'Malta',NP:'Nepal',NU:'Nicaragua',
  OM:'Oman',PP:'Papua New Guinea',RQ:'Puerto Rico',RW:'Rwanda',
  SF:'South Africa',ST:'Saint Lucia',WA:'Namibia',
  AZ:'Azerbaijan',TD:'Chad',CR:'Costa Rica',CF:'C. African Rep.',GM:'Gambia',
  GD:'Grenada',XK:'Kosovo',MN:'Mongolia',MW:'Malawi',NI:'Nicaragua',
  PG:'Papua New Guinea',PR:'Puerto Rico',LC:'Saint Lucia',NA:'Namibia',ZM:'Zambia',
};

function countryName(code) { return COUNTRY_NAMES[code] || code; }

// ── All 15 MFC frames → CSS class ─────────────────────────────────────────────
function frameClass(f) {
  if (!f) return 'frame-default';
  const fl = f.toLowerCase();
  if (fl === 'economic') return 'frame-economy';
  if (fl === 'capacity and resources') return 'frame-capacity';
  if (fl === 'morality') return 'frame-morality';
  if (fl === 'fairness and equality') return 'frame-rights';
  if (fl === 'legality, constitutionality and jurisprudence') return 'frame-legal';
  if (fl === 'policy prescription and evaluation') return 'frame-policy';
  if (fl === 'crime and punishment') return 'frame-crime';
  if (fl === 'security and defense') return 'frame-security';
  if (fl === 'health and safety') return 'frame-health';
  if (fl === 'quality of life') return 'frame-quality';
  if (fl === 'cultural identity') return 'frame-culture';
  if (fl === 'public opinion') return 'frame-opinion';
  if (fl === 'political') return 'frame-political';
  if (fl === 'external regulation and reputation') return 'frame-external';
  return 'frame-default';
}

// Short display labels
function frameShort(f) {
  const map = {
    'economic': 'Economic',
    'capacity and resources': 'Resources',
    'morality': 'Morality',
    'fairness and equality': 'Equality',
    'legality, constitutionality and jurisprudence': 'Legal',
    'policy prescription and evaluation': 'Policy',
    'crime and punishment': 'Crime',
    'security and defense': 'Security',
    'health and safety': 'Health',
    'quality of life': 'Quality of Life',
    'cultural identity': 'Culture',
    'public opinion': 'Public Opinion',
    'political': 'Political',
    'external regulation and reputation': 'International',
    'other': 'Other',
  };
  if (!f) return '';
  return map[f.toLowerCase()] || f.split(' ').slice(0,2).map(w => w[0].toUpperCase()+w.slice(1)).join(' ');
}

// Frame gradient backgrounds (for cards without images)
function frameGradient(f) {
  const g = {
    'economic':                                         'linear-gradient(145deg,#052e16,#15803d)',
    'capacity and resources':                           'linear-gradient(145deg,#1c0533,#7c3aed)',
    'morality':                                         'linear-gradient(145deg,#2e1065,#a855f7)',
    'fairness and equality':                            'linear-gradient(145deg,#0c1a4a,#2563eb)',
    'legality, constitutionality and jurisprudence':    'linear-gradient(145deg,#1e1b4b,#6366f1)',
    'policy prescription and evaluation':               'linear-gradient(145deg,#0f172a,#475569)',
    'crime and punishment':                             'linear-gradient(145deg,#431407,#c2410c)',
    'security and defense':                             'linear-gradient(145deg,#450a0a,#dc2626)',
    'health and safety':                                'linear-gradient(145deg,#042f2e,#0d9488)',
    'quality of life':                                  'linear-gradient(145deg,#022c22,#059669)',
    'cultural identity':                                'linear-gradient(145deg,#451a03,#d97706)',
    'public opinion':                                   'linear-gradient(145deg,#082f49,#0284c7)',
    'political':                                        'linear-gradient(145deg,#1e1b4b,#4338ca)',
    'external regulation and reputation':               'linear-gradient(145deg,#042f45,#0e7490)',
  };
  return g[(f || '').toLowerCase()] || 'linear-gradient(145deg,#0f172a,#334155)';
}

function sentimentColor(s) {
  if (s === 'positive') return 'rgba(34,197,94,0.75)';
  if (s === 'negative') return 'rgba(244,63,94,0.75)';
  return 'rgba(100,116,139,0.6)';
}

function sentimentPct(score) {
  return Math.round(((score ?? 0) + 1) / 2 * 100);
}

function formatDate(str) {
  if (!str) return '';
  return new Date(str).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
}

function displayTitle(a) {
  if (a.scraped_title && a.scraped_title.trim()) return a.scraped_title.trim();
  return (a.title || '').trim() || 'Untitled';
}

function escHtml(s) {
  return (s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

// Map frame name → highlight CSS class
function frameHlClass(f) {
  const m = {
    'economic': 'hl-economy',
    'capacity and resources': 'hl-capacity',
    'morality': 'hl-morality',
    'fairness and equality': 'hl-rights',
    'legality, constitutionality and jurisprudence': 'hl-legal',
    'policy prescription and evaluation': 'hl-policy',
    'crime and punishment': 'hl-crime',
    'security and defense': 'hl-security',
    'health and safety': 'hl-health',
    'quality of life': 'hl-quality',
    'cultural identity': 'hl-culture',
    'public opinion': 'hl-opinion',
    'political': 'hl-political',
    'external regulation and reputation': 'hl-external',
  };
  return m[(f || '').toLowerCase()] || 'hl-policy';
}

// Multi-frame highlight: each frame's keywords get their own colour
function highlightMultiframe(text, frameKeywords) {
  if (!text || !frameKeywords || !Object.keys(frameKeywords).length) return escHtml(text);
  const kwMap = {};
  for (const [frame, kws] of Object.entries(frameKeywords)) {
    for (const kw of kws) {
      if (!kwMap[kw.toLowerCase()]) kwMap[kw.toLowerCase()] = frame;
    }
  }
  const allKws = Object.keys(kwMap).sort((a, b) => b.length - a.length);
  if (!allKws.length) return escHtml(text);
  const safe = escHtml(text);
  const pattern = allKws.map(k => escHtml(k).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
  return safe.replace(new RegExp(`\\b(${pattern})\\b`, 'gi'), match => {
    const frame = kwMap[match.toLowerCase()];
    if (!frame) return match;
    return `<mark class="kw-hl ${frameHlClass(frame)}" title="${escHtml(frameShort(frame))}">${match}</mark>`;
  });
}

function highlightKeywords(text, keywords) {
  if (!text || !keywords || !keywords.length) return escHtml(text);
  const safe = escHtml(text);
  const sorted = [...keywords].sort((a, b) => b.length - a.length);
  const pattern = sorted.map(k => k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
  return safe.replace(new RegExp(`\\b(${pattern})\\b`, 'gi'), '<mark class="kw">$1</mark>');
}

function zoomToCountry(code) {
  if (!code || !COORDS[code]) return;
  map.getView().animate({ center: fromLonLat(COORDS[code]), zoom: 5, duration: 800 });
}

// ── Map setup ─────────────────────────────────────────────────────────────────
const bubbleSrc = new VectorSource();
const bubbleLayer = new VectorLayer({
  source: bubbleSrc,
  style: f => new Style({
    image: new CircleStyle({
      radius: Math.max(5, Math.min(28, Math.sqrt(f.get('count') || 1) * 3.2)),
      fill: new Fill({ color: sentimentColor(f.get('sentiment')) }),
      stroke: new Stroke({ color: 'rgba(255,255,255,0.18)', width: 1 }),
    }),
  }),
});

const TILE_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright">OSM</a> &copy; <a href="https://carto.com/">CARTO</a>';
const TILE_DARK  = 'https://{a-d}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png';
const TILE_LIGHT = 'https://{a-d}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png';

const tileLayer = new TileLayer({
  source: new XYZ({ url: TILE_DARK, attributions: TILE_ATTR }),
});

const map = new Map({
  target: 'map',
  layers: [tileLayer, bubbleLayer],
  view: new View({ center: fromLonLat([20, 20]), zoom: 2.2 }),
});

// ── Map popup ─────────────────────────────────────────────────────────────────
const popupEl = document.createElement('div');
popupEl.className = 'ol-popup';
popupEl.innerHTML = `<button class="popup-close" id="pc">&#10005;</button><div id="popup-body"></div>`;
document.querySelector('.map-section').appendChild(popupEl);

const popupOverlay = new Overlay({ element: popupEl, autoPan: { animation: { duration: 200 } } });
map.addOverlay(popupOverlay);

document.getElementById('pc').onclick = () => {
  popupEl.classList.remove('open');
  popupOverlay.setPosition(undefined);
};

map.on('pointermove', e => {
  map.getViewport().style.cursor = map.hasFeatureAtPixel(e.pixel) ? 'pointer' : '';
});

map.on('singleclick', e => {
  const f = map.forEachFeatureAtPixel(e.pixel, x => x);
  if (!f) { popupEl.classList.remove('open'); popupOverlay.setPosition(undefined); return; }

  const country = f.get('country');
  const sentiment = f.get('sentiment') || 'neutral';
  const frame = f.get('frame') || '—';
  const count = f.get('count');
  const gs = f.get('goldstein');

  document.getElementById('popup-body').innerHTML = `
    <div class="popup-country">${countryName(country)}</div>
    <div class="popup-row"><span>Stories</span><strong>${count}</strong></div>
    <div class="popup-row"><span>Sentiment</span>
      <strong style="color:${sentiment==='positive'?'#22c55e':sentiment==='negative'?'#f43f5e':'#64748b'}">${sentiment}</strong>
    </div>
    <div class="popup-row"><span>Top Frame</span><strong>${frameShort(frame)}</strong></div>
    ${gs != null ? `<div class="popup-row"><span>Goldstein</span><strong>${parseFloat(gs).toFixed(1)}</strong></div>` : ''}
    <button class="popup-btn" data-country="${country}">View stories from ${countryName(country)} &rarr;</button>
  `;
  popupEl.classList.add('open');
  popupOverlay.setPosition(e.coordinate);

  popupEl.querySelector('.popup-btn').onclick = () => {
    setCountryFilter(country);
    popupEl.classList.remove('open');
    popupOverlay.setPosition(undefined);
    document.querySelector('.stories-section').scrollIntoView({ behavior: 'smooth' });
  };
});

// ── Filter state ───────────────────────────────────────────────────────────────
let activeTopic     = '';
let activeSentiment = '';
let activeCountry   = '';
let activeDateFrom  = '';
let activeDateTo    = '';
let activeFrame     = '';
let activeSort      = 'desc';

function setCountryFilter(country) {
  activeCountry = country;
  document.getElementById('country-select').value = country;
  showFilterBadge(country);
  loadStories();
}

function showFilterBadge(country) {
  const badge = document.getElementById('map-filter-badge');
  const label = document.getElementById('map-filter-label');
  if (country) {
    label.textContent = countryName(country);
    badge.style.display = 'flex';
  } else {
    badge.style.display = 'none';
  }
}

document.getElementById('map-filter-clear').onclick = () => {
  activeCountry = '';
  document.getElementById('country-select').value = '';
  showFilterBadge('');
  loadStories();
};

// ── Load map bubbles ───────────────────────────────────────────────────────────
async function loadMap() {
  try {
    const data = await fetch(`${API}/map/data`).then(r => r.json());
    const byCountry = {};
    for (const d of data) {
      if (!COORDS[d.country]) continue;
      if (!byCountry[d.country]) {
        byCountry[d.country] = { count:0, frame:d.dominant_frame, goldstein:null, neg:0, pos:0 };
      }
      byCountry[d.country].count += d.article_count;
      if (d.sentiment === 'negative') byCountry[d.country].neg += d.article_count;
      if (d.sentiment === 'positive') byCountry[d.country].pos += d.article_count;
    }

    for (const d of Object.values(byCountry)) {
      const neutral = d.count - d.neg - d.pos;
      d.sentiment = d.neg >= d.pos && d.neg >= neutral ? 'negative'
                  : d.pos >= d.neg && d.pos >= neutral ? 'positive'
                  : 'neutral';
    }

    bubbleSrc.clear();
    for (const [country, d] of Object.entries(byCountry)) {
      bubbleSrc.addFeature(new Feature({
        geometry: new Point(fromLonLat(COORDS[country])),
        country, count: d.count, sentiment: d.sentiment, frame: d.frame, goldstein: d.goldstein,
      }));
    }
    document.getElementById('stat-countries').textContent = Object.keys(byCountry).length;
  } catch { console.warn('Map data unavailable'); }
}

// ── Populate country dropdown ──────────────────────────────────────────────────
async function loadCountryOptions() {
  try {
    const data = await fetch(`${API}/map/data`).then(r => r.json());
    const countries = [...new Set(data.map(d => d.country).filter(Boolean))].sort();
    const sel = document.getElementById('country-select');
    countries.forEach(c => {
      const opt = document.createElement('option');
      opt.value = c; opt.textContent = countryName(c);
      sel.appendChild(opt);
    });
  } catch {}
}

// ── Render story card (newspaper style) ───────────────────────────────────────
function renderCard(a) {
  // Use pre-computed VADER score first; fall back to GDELT avg_tone for events without it
  const sentNum = a.sentiment_score != null
    ? parseFloat(a.sentiment_score)
    : (a.avg_tone != null ? (t => t / (Math.abs(t) + 10))(parseFloat(a.avg_tone)) : null);
  const sentPct = sentNum != null ? sentimentPct(sentNum) : 50;
  const hasSent = sentNum != null;
  const fc = frameClass(a.dominant_frame);
  const fl = frameShort(a.dominant_frame);
  // Prefer pre-computed label; fall back to avg_tone-derived label for GDELT articles
  const sentiment = a.sentiment_label ||
    (sentNum != null ? (sentNum >= 0.05 ? 'positive' : sentNum <= -0.05 ? 'negative' : 'neutral') : 'neutral');
  const mentions = a.num_mentions ? `${a.num_mentions} source${a.num_mentions > 1 ? 's' : ''}` : '';
  const gradient = frameGradient(a.dominant_frame);
  const desc = escHtml((a.description || '').replace(/\|.*$/,'').trim());

  const card = document.createElement('div');
  card.className = 'story-card';
  card.dataset.id = a.id;

  const imgStyle = a.image_url ? '' : `background:${gradient}`;
  const directImg  = a.image_url || null;
  const proxyImg   = a.image_url ? `${API}/proxy/image?url=${encodeURIComponent(a.image_url)}` : null;

  card.innerHTML = `
    <div class="card-image" style="${imgStyle}">
      ${directImg
        ? `<img src="${escHtml(proxyImg)}" loading="lazy" alt=""
               referrerpolicy="no-referrer"
               data-direct="${escHtml(directImg)}"
               data-gradient="${gradient}"
               onerror="this.parentElement.style.background=this.dataset.gradient;this.remove();">`
        : `<div class="card-image-pattern"></div>`}
      <div class="card-hover-overlay">
        <p class="card-hover-text">${desc || 'Click to read more.'}</p>
        <span class="card-hover-cta">Read article &rarr;</span>
      </div>
      <div class="card-badges">
        ${fl ? `<span class="frame-chip ${fc}">${fl}</span>` : ''}
        <span class="sentiment-dot ${sentiment} card-sentiment-dot"></span>
      </div>
    </div>

    <div class="card-body">
      ${a.country && a.country !== 'Unknown'
        ? `<span class="country-chip">${countryName(a.country)}</span>` : ''}
      <h3 class="card-title">${escHtml(displayTitle(a))}</h3>

      <div class="sent-meter-wrap">
        <div class="sent-meter-labels"><span>Negative</span><span>Positive</span></div>
        <div class="sent-meter-track${hasSent ? ' active' : ''}">
          <div class="sent-meter-needle" style="left:${sentPct}%"></div>
        </div>
      </div>

      <div class="card-footer">
        <span class="footer-source">${escHtml(a.source_name || 'GDELT')}</span>
        ${mentions ? `<span class="footer-mentions">${mentions}</span>` : ''}
        <span class="footer-date">${formatDate(a.published_at)}</span>
      </div>
    </div>
  `;

  card.addEventListener('click', () => openPanel(a));
  return card;
}

// ── Pagination state ───────────────────────────────────────────────────────────
const PAGE_SIZE = 48;
let _offset    = 0;
let _loading   = false;
let _hasMore   = true;

function _buildParams() {
  const p = new URLSearchParams({ limit: PAGE_SIZE, offset: _offset });
  if (activeTopic)     p.set('topic',     activeTopic);
  if (activeSentiment) p.set('sentiment', activeSentiment);
  if (activeCountry)   p.set('country',   activeCountry);
  if (activeFrame)     p.set('frame',     activeFrame);
  if (activeDateFrom)  p.set('date_from', activeDateFrom);
  if (activeDateTo)    p.set('date_to',   activeDateTo);
  if (activeSort !== 'desc') p.set('sort', activeSort);
  return p;
}

function _updateCount() {
  const label = _offset + (_hasMore ? '+' : '');
  document.getElementById('stories-count').textContent = label;
  document.getElementById('stat-count').textContent    = label;
}

// ── Load stories ───────────────────────────────────────────────────────────────
// reset=true  → filter/sort changed: clear grid, start from offset 0
// reset=false → scroll reached sentinel: append next page
async function loadStories(reset = true) {
  if (_loading) return;
  if (!reset && !_hasMore) return;

  const grid    = document.getElementById('story-grid');
  const spinner = document.getElementById('load-spinner');

  if (reset) {
    _offset  = 0;
    _hasMore = true;
    grid.innerHTML = '';
    for (let i = 0; i < 9; i++) {
      const sk = document.createElement('div');
      sk.className = 'skeleton-card';
      grid.appendChild(sk);
    }
    // Remove any previous "all loaded" banner
    document.querySelectorAll('.load-end').forEach(el => el.remove());
  } else {
    spinner.classList.add('active');
  }

  _loading = true;

  try {
    const articles = await fetch(`${API}/articles?${_buildParams()}`).then(r => r.json());

    if (reset) grid.innerHTML = '';
    spinner.classList.remove('active');

    if (!articles.length && reset) {
      grid.innerHTML = '<p class="empty-msg">No stories match these filters.</p>';
      _hasMore = false;
    } else {
      articles.forEach(a => grid.appendChild(renderCard(a)));
      _offset  += articles.length;
      _hasMore  = articles.length === PAGE_SIZE;
      _updateCount();

      if (!_hasMore && _offset > 0) {
        const endEl = document.createElement('p');
        endEl.className = 'load-end';
        endEl.textContent = `All ${_offset} stories loaded`;
        document.getElementById('load-sentinel').after(endEl);
      }
    }
  } catch {
    spinner.classList.remove('active');
    if (reset) {
      grid.innerHTML = '<p class="empty-msg">Could not reach API &mdash; is the server running?</p>';
    }
  }

  _loading = false;
}

// ── Infinite scroll ────────────────────────────────────────────────────────────
new IntersectionObserver(
  entries => { if (entries[0].isIntersecting) loadStories(false); },
  { rootMargin: '400px' }   // start fetching 400 px before the sentinel
).observe(document.getElementById('load-sentinel'));

// ── Story detail side panel ────────────────────────────────────────────────────
const ALL_FRAMES = [
  'economic','capacity and resources','morality','fairness and equality',
  'legality, constitutionality and jurisprudence','policy prescription and evaluation',
  'crime and punishment','security and defense','health and safety','quality of life',
  'cultural identity','public opinion','political','external regulation and reputation',
];

function renderSentMeter(score, label) {
  const pct   = sentimentPct(score);
  const color = label === 'positive' ? 'var(--positive)' : label === 'negative' ? 'var(--negative)' : 'var(--neutral)';
  const cls   = label === 'positive' ? 'cooperation' : label === 'negative' ? 'conflict' : 'neutral';
  return `
    <div class="panel-gs-value ${cls}">${score >= 0 ? '+' : ''}${score.toFixed(2)}</div>
    <div class="panel-sent-badge-row">
      <span class="panel-sent-badge" style="color:${color};border-color:${color}">${label}</span>
    </div>
    <div class="panel-gs-track"><div class="panel-gs-needle" style="left:${pct}%"></div></div>
    <div class="panel-gs-labels">
      <span style="color:var(--negative)">Negative (−1)</span>
      <span style="color:var(--text3)">Neutral</span>
      <span style="color:var(--positive)">Positive (+1)</span>
    </div>`;
}

async function openPanel(a) {
  const sent0 = a.sentiment_score != null
    ? parseFloat(a.sentiment_score)
    : (a.avg_tone != null ? (t => t / (Math.abs(t) + 10))(parseFloat(a.avg_tone)) : 0);
  const sentLbl0 = sent0 > 0.05 ? 'positive' : sent0 < -0.05 ? 'negative' : 'neutral';
  const fc = frameClass(a.dominant_frame);
  const fl = frameShort(a.dominant_frame);
  const sentiment = a.sentiment_label || 'neutral';

  // Banner
  const proxyImg = a.image_url ? `${API}/proxy/image?url=${encodeURIComponent(a.image_url)}` : null;
  document.getElementById('panel-banner').innerHTML = proxyImg
    ? `<img src="${escHtml(proxyImg)}" alt=""
           data-direct="${escHtml(a.image_url)}"
           data-gradient="${frameGradient(a.dominant_frame)}"
           onerror="this.parentElement.style.background=this.dataset.gradient;this.remove();">`
    : `<div class="panel-banner-gradient" style="background:${frameGradient(a.dominant_frame)}"></div>`;

  // Meta row
  document.getElementById('panel-meta').innerHTML = `
    ${a.country && a.country !== 'Unknown' ? `<span class="country-chip">${countryName(a.country)}</span>` : ''}
    ${fl ? `<span class="frame-chip ${fc}">${fl}</span>` : ''}
    <span class="sentiment-dot ${sentiment}" style="width:8px;height:8px"></span>
    <span class="panel-source">${escHtml(a.source_name || 'GDELT')} &middot; ${formatDate(a.published_at)}</span>
  `;
  document.getElementById('panel-title').textContent = displayTitle(a);

  // Sentiment meter (immediate render from avg_tone)
  document.getElementById('panel-goldstein').innerHTML = renderSentMeter(sent0, sentLbl0);

  // Placeholders while async data loads
  document.getElementById('panel-tone').innerHTML = '<div class="panel-loading">Loading&hellip;</div>';
  document.getElementById('panel-frames').innerHTML = '<div class="panel-loading">Loading&hellip;</div>';
  document.getElementById('panel-legend').innerHTML = '';
  document.getElementById('panel-text').innerHTML = '<div class="panel-loading">Analysing&hellip;</div>';

  // Footer link
  document.getElementById('panel-footer').innerHTML = a.url
    ? `<a href="${escHtml(a.url)}" target="_blank" rel="noopener" class="panel-source-link">Read original article &rarr;</a>`
    : '';

  // Open panel + zoom map
  document.getElementById('side-panel').classList.add('open');
  document.getElementById('panel-overlay').classList.add('open');
  zoomToCountry(a.country);

  // Fetch all async data in parallel
  try {
    const [framesData, toneData, hlData] = await Promise.all([
      fetch(`${API}/articles/${a.id}/frames`).then(r => r.json()),
      fetch(`${API}/articles/${a.id}/tone`).then(r => r.json()),
      fetch(`${API}/articles/${a.id}/highlights`).then(r => r.json()),
    ]);

    // ── Refine sentiment meter with accurate DB data ──────────────────────────────
    const sentScore = toneData.sentiment_score ?? sent0;
    const sentLabel = toneData.sentiment_label || sentLbl0;
    const intLabel  = toneData.intensity_label || 'calm';
    const avgTone   = a.avg_tone != null ? parseFloat(a.avg_tone).toFixed(2) : null;
    document.getElementById('panel-goldstein').innerHTML = renderSentMeter(sentScore, sentLabel);

    // ── Tone Analysis — intensity only (sentiment shown above) ────────────────────
    document.getElementById('panel-tone').innerHTML = `
      <div class="tone-row">
        <span class="tone-lbl">Intensity</span>
        <div class="intensity-segs">
          ${['calm','moderate','intense'].map(l =>
            `<div class="int-seg${intLabel === l ? ' on' : ''}">${l}</div>`
          ).join('')}
        </div>
      </div>
      ${avgTone != null ? `
        <div class="tone-avgline">
          Raw score:&nbsp;<strong style="color:${parseFloat(avgTone)<0?'var(--negative)':parseFloat(avgTone)>0?'var(--positive)':'var(--text3)'}">${parseFloat(avgTone)>0?'+':''}${avgTone}</strong>
        </div>` : ''}
    `;

    // ── Frame Analysis bars (keyword-based multi-frame scores) ────────────────
    // hlData.frame_scores gives realistic scores for all 15 frames.
    // framesData still tells us which frame the classifier picked as dominant.
    const kwScores  = hlData.frame_scores || {};
    const dominantSet = new Set(framesData.filter(f => f.is_dominant).map(f => f.frame_label));
    if (hlData.dominant_frame) dominantSet.add(hlData.dominant_frame);
    const maxKwScore = Math.max(0.001, ...Object.values(kwScores));

    document.getElementById('panel-frames').innerHTML = ALL_FRAMES.map(frame => {
      const score = kwScores[frame] ?? 0;
      const barW  = Math.round((score / maxKwScore) * 100);
      const isDom = dominantSet.has(frame);
      return `
        <div class="frame-bar-row${isDom ? ' dominant' : ''}">
          <span class="frame-bar-label">${frameShort(frame)}</span>
          <div class="frame-bar-track">
            <div class="frame-bar-fill ${frameClass(frame)}" style="width:${barW}%"></div>
          </div>
          <span class="frame-bar-score">${score.toFixed(2)}</span>
        </div>`;
    }).join('');

    // ── Frame Explanation (multi-colour highlights) ────────────────────────────
    const frameKws   = hlData.highlights || {};
    const displayTxt = hlData.display_text || displayTitle(a);
    // Split into paragraphs, highlight each separately, re-join as <p> blocks
    const highlighted = displayTxt
      .split(/\n\n+/)
      .map(p => p.trim())
      .filter(p => p.length > 0)
      .map(p => `<p>${highlightMultiframe(p, frameKws)}</p>`)
      .join('');

    // Legend: one swatch per frame found in the text
    const legendFrames = Object.keys(frameKws).filter(f => frameKws[f].length > 0);
    document.getElementById('panel-legend').innerHTML = legendFrames.length ? `
      <div class="kw-legend">
        ${legendFrames.map(f => `
          <span class="kw-legend-item">
            <span class="kw-legend-swatch ${frameHlClass(f)}"></span>
            ${escHtml(frameShort(f))}
          </span>`).join('')}
      </div>` : '';

    document.getElementById('panel-text').innerHTML = highlighted
      ? `<div class="panel-desc-text panel-article-body">${highlighted}</div>`
      : '<em class="no-desc">No description available.</em>';

  } catch (err) {
    console.error('Panel data fetch failed:', err);
  }
}

function closePanel() {
  document.getElementById('side-panel').classList.remove('open');
  document.getElementById('panel-overlay').classList.remove('open');
  map.getView().animate({ center: fromLonLat([20, 20]), zoom: 2.2, duration: 700 });
}

document.getElementById('panel-close').onclick = closePanel;
document.getElementById('panel-overlay').onclick = closePanel;
document.addEventListener('keydown', e => { if (e.key === 'Escape') closePanel(); });

// ── Filter wiring ──────────────────────────────────────────────────────────────
document.getElementById('topic-nav').addEventListener('click', e => {
  const btn = e.target.closest('.topic-pill');
  if (!btn) return;
  document.querySelectorAll('.topic-pill').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  activeTopic = btn.dataset.topic;
  loadStories();
});

document.getElementById('sentiment-filter').addEventListener('click', e => {
  const btn = e.target.closest('.sf-btn');
  if (!btn) return;
  document.querySelectorAll('.sf-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  activeSentiment = btn.dataset.s;
  loadStories();
});

document.getElementById('country-select').addEventListener('change', e => {
  activeCountry = e.target.value;
  showFilterBadge(activeCountry);
  loadStories();
});

// ── Date preset helper ─────────────────────────────────────────────────────────
function localDateStr(d) {
  // Returns YYYY-MM-DD in the browser's LOCAL timezone (not UTC),
  // so "Today" means today for the user, not today in UTC.
  const y   = d.getFullYear();
  const m   = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function setDatePreset(days) {
  const now = new Date();
  const to  = localDateStr(now);
  let from;
  if (days === 0) {
    from = to;
  } else {
    const d = new Date(now);
    d.setDate(d.getDate() - days);
    from = localDateStr(d);
  }
  document.getElementById('date-from').value = from;
  document.getElementById('date-to').value   = to;
  activeDateFrom = from;
  activeDateTo   = to;
  loadStories();
}

// ── Populate frame filter ──────────────────────────────────────────────────────
function initFrameFilter() {
  const sel = document.getElementById('frame-filter');
  ALL_FRAMES.forEach(f => {
    const opt = document.createElement('option');
    opt.value = f;
    opt.textContent = frameShort(f);
    sel.appendChild(opt);
  });
}

// ── Advanced filter event wiring ───────────────────────────────────────────────
document.getElementById('date-from').addEventListener('change', e => {
  activeDateFrom = e.target.value;
  document.querySelectorAll('.fq-btn').forEach(b => b.classList.remove('active'));
  loadStories();
});
document.getElementById('date-to').addEventListener('change', e => {
  activeDateTo = e.target.value;
  document.querySelectorAll('.fq-btn').forEach(b => b.classList.remove('active'));
  loadStories();
});
document.getElementById('frame-filter').addEventListener('change', e => {
  activeFrame = e.target.value;
  loadStories();
});
document.getElementById('filter-row').addEventListener('click', e => {
  const btn = e.target.closest('.fq-btn');
  if (!btn) return;
  document.querySelectorAll('.fq-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  setDatePreset(parseInt(btn.dataset.days));
});
document.getElementById('adv-filter-clear').addEventListener('click', () => {
  activeDateFrom = '';
  activeDateTo   = '';
  activeFrame    = '';
  activeSort     = 'desc';
  document.getElementById('date-from').value    = '';
  document.getElementById('date-to').value      = '';
  document.getElementById('frame-filter').value = '';
  document.querySelectorAll('.fq-btn').forEach(b => b.classList.remove('active'));
  updateSortBtn();
  loadStories();
});

function updateSortBtn() {
  const btn = document.getElementById('sort-toggle');
  btn.textContent = activeSort === 'desc' ? '↓ Newest first' : '↑ Oldest first';
  btn.classList.toggle('sort-asc', activeSort === 'asc');
}

document.getElementById('sort-toggle').addEventListener('click', () => {
  activeSort = activeSort === 'desc' ? 'asc' : 'desc';
  updateSortBtn();
  loadStories();
});

// ── Theme toggle ───────────────────────────────────────────────────────────────
const themeBtn  = document.getElementById('theme-toggle');
const themeIcon = document.getElementById('theme-icon');
function applyTheme(t) {
  document.body.dataset.theme = t;
  themeIcon.textContent = t === 'dark' ? '☀' : '🌙';
  localStorage.setItem('gnis-theme', t);
  tileLayer.setSource(new XYZ({ url: t === 'dark' ? TILE_DARK : TILE_LIGHT, attributions: TILE_ATTR }));
}
themeBtn.addEventListener('click', () => {
  applyTheme(document.body.dataset.theme === 'dark' ? 'light' : 'dark');
});

// ── Init ───────────────────────────────────────────────────────────────────────
// Sync map tile to whatever theme was restored from localStorage on page load
applyTheme(document.body.dataset.theme || 'dark');
initFrameFilter();
loadMap();
loadCountryOptions();
loadStories();
