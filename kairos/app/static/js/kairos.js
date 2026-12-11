document.addEventListener('DOMContentLoaded', () => {
  if (window.lucide) {
    window.lucide.createIcons();
  }

  document.querySelectorAll('[data-counter]').forEach((el) => {
    const target = parseInt(el.getAttribute('data-counter'), 10) || 0;
    const duration = 700;
    const start = performance.now();
    const step = (now) => {
      const progress = Math.min((now - start) / duration, 1);
      el.textContent = Math.floor(progress * target).toLocaleString('fr-FR');
      if (progress < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });

  const stakeInput = document.getElementById('stake-input');
  const payoutDisplay = document.getElementById('potential-payout-preview');
  const optionRadios = document.querySelectorAll('input[name="option_id"]');

  function updatePayoutPreview() {
    if (!stakeInput || !payoutDisplay) return;
    const stake = parseInt(stakeInput.value, 10) || 0;
    const selected = document.querySelector('input[name="option_id"]:checked');
    const mult = selected ? parseFloat(selected.dataset.multiplier || '1.8') : 1.8;
    payoutDisplay.textContent = Math.round(stake * mult).toLocaleString('fr-FR') + ' pts';
  }

  if (stakeInput) {
    stakeInput.addEventListener('input', updatePayoutPreview);
    optionRadios.forEach((r) => r.addEventListener('change', updatePayoutPreview));
    updatePayoutPreview();
  }
});
