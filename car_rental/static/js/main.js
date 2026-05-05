// Subtle card entrance animation re-trigger on search
document.addEventListener('DOMContentLoaded', () => {
  const cards = document.querySelectorAll('.animate-card');
  cards.forEach((card, i) => {
    card.style.animationDelay = `${i * 0.06}s`;
  });
});
