'use strict';
(() => {
  const search = document.querySelector('#app-search');
  if (!search) return;
  const cards = Array.from(document.querySelectorAll('.app-card'));
  const categories = Array.from(document.querySelectorAll('.category-button'));
  const clear = document.querySelector('#clear-search');
  const count = document.querySelector('#match-count');
  const empty = document.querySelector('#empty-state');
  let category = '';
  const normalize = value => String(value).toLocaleLowerCase('tr-TR').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ı/g, 'i').trim();
  const entries = cards.map(card => ({card, category: normalize(card.dataset.category), text: normalize([card.dataset.name, card.dataset.description, card.dataset.category, card.dataset.formats].join(' '))}));
  function render() {
    const query = normalize(search.value);
    const words = query.split(/\s+/).filter(Boolean);
    let matches = 0;
    for (const entry of entries) {
      const visible = (!category || entry.category === category) && words.every(word => entry.text.includes(word));
      entry.card.hidden = !visible;
      if (visible) matches += 1;
    }
    for (const button of categories) {
      const selected = normalize(button.dataset.category) === category;
      button.classList.toggle('selected', selected);
      button.setAttribute('aria-pressed', String(selected));
    }
    count.textContent = query || category ? matches + ' / ' + cards.length + ' uygulama' : matches + ' uygulama';
    empty.hidden = matches !== 0;
    clear.hidden = search.value.length === 0;
  }
  document.querySelector('#search-form').addEventListener('submit', event => event.preventDefault());
  search.addEventListener('input', render);
  categories.forEach(button => button.addEventListener('click', () => {category = normalize(button.dataset.category); render();}));
  clear.addEventListener('click', () => {search.value = ''; render(); search.focus();});
  document.querySelector('#reset-filters').addEventListener('click', () => {category = ''; search.value = ''; render(); search.focus();});
  render();
})();
