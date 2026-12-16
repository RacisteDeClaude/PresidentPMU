/* ==========================================================================
   KAIROS — interactions & mouvement (anime.js v4)
   Le mouvement explique quelque chose ou ne bouge pas :
   une entrée au chargement, les jauges qui se remplissent, les chiffres
   qui défilent, la pression d'un bouton et la démo du hero.
   Tout est désactivé si l'utilisateur préfère un mouvement réduit,
   ou si anime.js n'a pas pu être chargé.
   ========================================================================== */
const K_EASE = 'outQuint'; // = cubic-bezier(0.22, 1, 0.36, 1), la courbe du CSS

document.addEventListener('DOMContentLoaded', () => {
  if (window.lucide) window.lucide.createIcons();

  const root = document.documentElement;
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const A = !reduceMotion && window.anime ? window.anime : null;

  initGauges(A);
  initCounters(A);
  initPayoutPreview(A);
  initDemo(A);

  if (!A) {
    root.classList.remove('anim-ready');
    return;
  }

  try {
    enterPage(A);
    initPress(A);
  } catch (err) {
    // Une erreur d'animation ne doit jamais masquer le contenu.
    console.error('[KAIROS] animation désactivée :', err);
    root.classList.remove('anim-ready');
  }
});

/* --------------------------------------------------------------------------
   Entrée unique : fondu et montée de 8px, petit décalage, six éléments max
   -------------------------------------------------------------------------- */
function enterPage(A) {
  const main = document.querySelector('main');
  if (!main) return;
  const targets = [...main.querySelectorAll(':scope > *:not(:has([data-enter])), [data-enter]')];
  targets.forEach((el) => { el.dataset.shown = '1'; });
  A.animate(targets, {
    opacity: [0, 1],
    translateY: [8, 0],
    duration: 420,
    delay: (_, i) => Math.min(i, 5) * 50,
    ease: K_EASE,
  });
}

/* --------------------------------------------------------------------------
   Jauges de probabilité : remplies en transform (scaleX), jamais en width
   -------------------------------------------------------------------------- */
function initGauges(A) {
  const bars = [...document.querySelectorAll('.probability-bar')];
  bars.forEach((bar) => {
    const pct = parseFloat(bar.style.width) || 0;
    bar.dataset.fill = String(pct);
    bar.style.width = '100%';
    bar.style.transform = `scaleX(${A ? 0 : pct / 100})`;
  });
  if (!A) return;

  const io = new IntersectionObserver((entries) => {
    const visible = entries.filter((e) => e.isIntersecting).map((e) => e.target);
    if (!visible.length) return;
    visible.forEach((b) => io.unobserve(b));
    A.animate(visible, {
      scaleX: (el) => [0, parseFloat(el.dataset.fill) / 100],
      duration: 600,
      delay: (_, i) => 120 + Math.min(i, 5) * 40,
      ease: K_EASE,
    });
  }, { threshold: 0.4 });
  bars.forEach((b) => io.observe(b));
}

function setGauge(A, bar, pct) {
  bar.dataset.fill = String(pct);
  if (A) A.animate(bar, { scaleX: pct / 100, duration: 420, ease: K_EASE });
  else bar.style.transform = `scaleX(${pct / 100})`;
}

/* --------------------------------------------------------------------------
   Chiffres qui défilent jusqu'à leur valeur
   -------------------------------------------------------------------------- */
function initCounters(A) {
  document.querySelectorAll('[data-counter]').forEach((el) => {
    const target = parseInt(el.getAttribute('data-counter'), 10) || 0;
    if (!A) { el.textContent = target.toLocaleString('fr-FR'); return; }
    tweenNumber(A, el, 0, target, 700);
  });
}

function formatNumber(v, decimals) {
  return v.toLocaleString('fr-FR', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

function tweenNumber(A, el, from, to, duration, decimals = 0) {
  const state = { v: from };
  A.animate(state, {
    v: to,
    duration,
    ease: K_EASE,
    modifier: A.utils.round(decimals),
    onUpdate: () => { el.textContent = formatNumber(state.v, decimals); },
  });
}

/* --------------------------------------------------------------------------
   Pression d'un bouton : 0.97 puis retour, sans rebond
   -------------------------------------------------------------------------- */
function initPress(A) {
  document.addEventListener('pointerdown', (e) => {
    const btn = e.target.closest('.btn-kairos-primary, .btn-kairos-ghost, button[type="submit"]');
    if (!btn || btn.disabled) return;
    A.animate(btn, { scale: [{ to: 0.97, duration: 90 }, { to: 1, duration: 180 }], ease: K_EASE });
  });
}

/* --------------------------------------------------------------------------
   Démo du hero : choisir une réponse simule une mise de 100 pts
   et montre comment la cote se déplace dans la cagnotte.
   -------------------------------------------------------------------------- */
function initDemo(A) {
  const demo = document.querySelector('[data-demo]');
  if (!demo) return;
  const pool = parseFloat(demo.dataset.pool) || 1000;
  const stake = parseFloat(demo.dataset.stake) || 100;
  const note = demo.querySelector('[data-demo-note]');
  const options = [...demo.querySelectorAll('[data-option]')];
  const base = options.map((o) => parseFloat(o.dataset.p) || 0);

  options.forEach((opt, k) => {
    opt.querySelector('input').addEventListener('change', () => {
      // Part de chaque réponse une fois la mise ajoutée à la cagnotte,
      // au dixième près : sur une grosse cagnotte, 100 pts ne bougent la cote que de peu.
      const next = base.map((p, i) => Math.round(((p / 100) * pool + (i === k ? stake : 0)) / (pool + stake) * 1000) / 10);

      options.forEach((o, i) => {
        const pctEl = o.querySelector('[data-pct]');
        const from = parseFloat(pctEl.textContent.replace(',', '.')) || 0;
        if (A) tweenNumber(A, pctEl, from, next[i], 420, 1);
        else pctEl.textContent = formatNumber(next[i], 1);
        setGauge(A, o.querySelector('.probability-bar'), next[i]);
      });

      const mult = parseFloat(opt.dataset.mult) || 1;
      const gain = Math.round(stake * mult).toLocaleString('fr-FR');
      note.textContent = `${stake} pts sur « ${opt.dataset.label} » rapporteraient ${gain} pts si c'est la bonne réponse`;
      note.classList.remove('text-slate-400');
      note.classList.add('text-slate-200');
    });
  });
}

/* --------------------------------------------------------------------------
   Aperçu du gain potentiel sur la page d'un pronostic
   -------------------------------------------------------------------------- */
function initPayoutPreview(A) {
  const stakeInput = document.getElementById('stake-input');
  const payoutDisplay = document.getElementById('potential-payout-preview');
  if (!stakeInput || !payoutDisplay) return;
  const optionRadios = document.querySelectorAll('input[name="option_id"]');
  let last = null;

  function update() {
    const stake = parseInt(stakeInput.value, 10) || 0;
    const selected = document.querySelector('input[name="option_id"]:checked');
    if (!selected) { payoutDisplay.textContent = '–'; last = null; return; }
    const mult = parseFloat(selected.dataset.multiplier) || 1;
    const value = Math.round(stake * mult);
    if (A && last !== null && value !== last) {
      const state = { v: last };
      A.animate(state, {
        v: value,
        duration: 240,
        ease: K_EASE,
        modifier: A.utils.round(0),
        onUpdate: () => { payoutDisplay.textContent = state.v.toLocaleString('fr-FR') + ' pts'; },
      });
    } else {
      payoutDisplay.textContent = value.toLocaleString('fr-FR') + ' pts';
    }
    last = value;
  }

  stakeInput.addEventListener('input', update);
  optionRadios.forEach((r) => r.addEventListener('change', update));
  update();
}
