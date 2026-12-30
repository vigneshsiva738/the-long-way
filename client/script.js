(() => {
  'use strict';

  const $ = (sel, ctx = document) => ctx.querySelector(sel);
  const $$ = (sel, ctx = document) => Array.from(ctx.querySelectorAll(sel));
  // Override for split hosting: <html data-api-base="https://api.example.com/api/v1">
  // or set window.TLW_API_BASE before this script loads.
  const API_BASE = window.TLW_API_BASE
    || document.documentElement.dataset.apiBase
    || '/api/v1';

  /* ---------- Toast ---------- */
  const toastEl = $('#toast');
  let toastTimer;
  function toast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove('is-visible'), 4600);
  }

  /* ---------- Trip data (static fallback; replaced by the live API) ---------- */
  const STATIC_TRIPS = [
    {
      id: 'patagonia',
      title: 'The Patagonia Traverse',
      location: 'Patagonia · Chile & Argentina',
      category: 'mountains',
      seasons: ['summer', 'autumn'],
      pace: 'active',
      duration: '12 Days',
      group: 'Max 12',
      price: 4290,
      badge: '3 spots left',
      rating: '4.98',
      image: 'assets/patagonia.jpg',
      desc: 'Granite towers, turquoise glacial lakes, and wild campsites beneath the Southern Ice Field. Our most requested expedition.',
      includes: ['11 nights accommodation', 'All ground transport', 'Local guide & cook', 'Park fees & boat crossings', 'Most meals']
    },
    {
      id: 'dolomites',
      title: 'Dolomites Alpine Passes',
      location: 'Dolomites · Italy',
      category: 'mountains',
      seasons: ['summer', 'autumn'],
      pace: 'active',
      duration: '8 Days',
      group: 'Max 10',
      price: 3180,
      badge: '5 spots left',
      rating: '4.94',
      image: 'assets/dolomites.jpg',
      desc: 'Hut-to-hut trails through pale limestone peaks, with long lunches in mountain rifugi and sunsets over the valleys.',
      includes: ['7 nights mountain huts', 'Luggage transfer', 'Certified alpine guide', 'Half-board meals', 'Train & bus transfers']
    },
    {
      id: 'morocco',
      title: 'Sahara & Atlas',
      location: 'Merzouga & Atlas · Morocco',
      category: 'desert',
      seasons: ['spring', 'autumn', 'winter'],
      pace: 'slow',
      duration: '9 Days',
      group: 'Max 12',
      price: 2650,
      badge: '4 spots left',
      rating: '4.97',
      image: 'assets/morocco.jpg',
      desc: 'From cedar forests and Berber villages to two nights camping in the high dunes of Erg Chebbi, led by guides born in the sand.',
      includes: ['8 nights incl. desert camp', '4x4 & camel support', 'Local Berber guide', 'Most meals', 'Cooking workshop']
    },
    {
      id: 'japan',
      title: 'Japan, Off the Map',
      location: 'Kyoto & Japanese Alps · Japan',
      category: 'culture',
      seasons: ['spring', 'autumn'],
      pace: 'slow',
      duration: '11 Days',
      group: 'Max 10',
      price: 4890,
      badge: '2 spots left',
      rating: '4.99',
      image: 'assets/japan.jpg',
      desc: 'Temples before the crowds, a night in a mountain ryokan, and walking the old Nakasendo post road with a local historian.',
      includes: ['10 nights incl. ryokan', 'Rail pass & transfers', 'Bilingual local guide', 'Onsen & tea ceremony', 'Breakfast daily']
    },
    {
      id: 'iceland',
      title: 'Iceland: Ring of Fire',
      location: 'South Coast · Iceland',
      category: 'coast',
      seasons: ['summer', 'winter'],
      pace: 'wild',
      duration: '7 Days',
      group: 'Max 12',
      price: 3690,
      badge: '3 spots left',
      rating: '4.95',
      image: 'assets/iceland.jpg',
      desc: 'Black sand beaches, glacier lagoons, geothermal hot springs and a night under the aurora on the edge of the Atlantic.',
      includes: ['6 nights accommodation', 'Super-jeep transport', 'Glacier walk & guidance', 'Thermal baths entry', 'Breakfast daily']
    },
    {
      id: 'azores',
      title: 'Azores: Atlantic Wilds',
      location: 'São Miguel & Pico · Portugal',
      category: 'mountains',
      seasons: ['spring', 'summer'],
      pace: 'wild',
      duration: '8 Days',
      group: 'Max 10',
      price: 2940,
      badge: '6 spots left',
      rating: '4.93',
      image: 'assets/azores.jpg',
      desc: 'Emerald crater lakes, whale watching with local biologists, and summit trails above a sea of clouds in the mid-Atlantic.',
      includes: ['7 nights accommodation', 'Inter-island flights', 'Marine biologist guide', 'Whale watching trip', 'Most meals']
    }
  ];

  let trips = STATIC_TRIPS;

  const grid = $('#tripsGrid');
  const emptyState = $('#emptyState');
  const filterBar = $('#filterBar');
  let activeCategory = 'all';

  function cardHTML(trip) {
    return `
      <article class="trip-card reveal is-visible" data-id="${esc(trip.id)}" data-category="${esc(trip.category)}">
        <div class="trip-media">
          <img src="${esc(trip.image)}" alt="${esc(trip.title)}" loading="lazy" />
          <span class="trip-badge">${esc(trip.badge)}</span>
          <span class="trip-rating">★ ${esc(trip.rating)}</span>
        </div>
        <div class="trip-body">
          <span class="trip-location">${esc(trip.location)}</span>
          <h3>${esc(trip.title)}</h3>
          <p class="trip-desc">${esc(trip.desc)}</p>
          <div class="trip-specs"><span>${esc(trip.duration)}</span><span>·</span><span>${esc(trip.group)}</span></div>
          <div class="trip-bottom">
            <div><span>From / person</span><strong>$${trip.price.toLocaleString()}</strong></div>
            <button class="trip-open" data-open-trip="${esc(trip.id)}">View itinerary &#8594;</button>
          </div>
        </div>
      </article>`;
  }
  function renderGrid() {
    grid.innerHTML = trips.map(cardHTML).join('');
  }
  renderGrid();

  function applyFilters() {
    const query = $('#destination').value.trim().toLowerCase();
    const season = $('#season').value;
    let count = 0;
    $$('.trip-card', grid).forEach(card => {
      const trip = trips.find(t => t.id === card.dataset.id);
      const matchCat = activeCategory === 'all' || trip.category === activeCategory;
      const matchQuery = !query || `${trip.title} ${trip.location} ${trip.desc} ${trip.category}`.toLowerCase().includes(query);
      const matchSeason = season === 'any' || trip.seasons.includes(season);
      const show = matchCat && matchQuery && matchSeason;
      card.classList.toggle('is-hidden', !show);
      if (show) count++;
    });
    emptyState.hidden = count > 0;
    return count;
  }

  filterBar.addEventListener('click', e => {
    const chip = e.target.closest('.chip');
    if (!chip) return;
    $$('.chip', filterBar).forEach(c => { c.classList.remove('is-active'); c.setAttribute('aria-selected', 'false'); });
    chip.classList.add('is-active');
    chip.setAttribute('aria-selected', 'true');
    activeCategory = chip.dataset.filter;
    applyFilters();
  });

  $('#searchForm').addEventListener('submit', e => {
    e.preventDefault();
    $$('.chip', filterBar).forEach(c => { c.classList.toggle('is-active', c.dataset.filter === 'all'); c.setAttribute('aria-selected', String(c.dataset.filter === 'all')); });
    activeCategory = 'all';
    const count = applyFilters();
    const q = $('#destination').value.trim();
    const s = $('#season').value;
    const n = $('#travelers').value;
    const context = [q || 'everywhere', s === 'any' ? 'any season' : s, n === '1' ? 'solo' : n + ' travelers'].join(' · ');
    if (count === 0) toast(`No journeys match ${context}. Try clearing a filter below.`);
    else toast(`${count} ${count === 1 ? 'journey' : 'journeys'} found for ${context}.`);
    $('#journeys').scrollIntoView({ behavior: 'smooth' });
  });

  $('#resetFilters').addEventListener('click', () => {
    $('#destination').value = '';
    $('#season').value = 'any';
    $$('.chip', filterBar).forEach(c => { c.classList.toggle('is-active', c.dataset.filter === 'all'); c.setAttribute('aria-selected', String(c.dataset.filter === 'all')); });
    activeCategory = 'all';
    applyFilters();
  });

  /* ---------- Trip modal ---------- */
  const tripModal = $('#tripModal');
  let lastFocused = null;
  let modalTrip = null;
  function openTrip(id) {
    const trip = trips.find(t => t.id === id);
    if (!trip) return;
    modalTrip = trip;
    lastFocused = document.activeElement;
    $('#tripModalImage').src = trip.image;
    $('#tripModalImage').alt = trip.title;
    $('#tripModalMeta').textContent = `${trip.location.toUpperCase()} · ${trip.duration.toUpperCase()}`;
    $('#tripModalTitle').textContent = trip.title;
    $('#tripModalDesc').textContent = trip.desc;
    $('#tripModalIncludes').innerHTML = trip.includes.map(i => `<span>${esc(i)}</span>`).join('');
    $('#tripModalPrice').textContent = `$${trip.price.toLocaleString()}`;
    tripModal.hidden = false;
    document.body.style.overflow = 'hidden';
    if (window.TLW_BOOKING && window.TLW_BOOKING.onOpen) window.TLW_BOOKING.onOpen();
    $('.modal-close').focus();
  }
  function closeTrip() {
    tripModal.hidden = true;
    document.body.style.overflow = '';
    if (lastFocused) lastFocused.focus();
  }
  document.addEventListener('click', e => {
    const openBtn = e.target.closest('[data-open-trip]');
    if (openBtn) openTrip(openBtn.dataset.openTrip);
    if (e.target.closest('[data-close-trip]')) closeTrip();
  });
  $('#tripModalBook').addEventListener('click', () => {
    if (window.TLW_BOOKING && window.TLW_BOOKING.start) {
      window.TLW_BOOKING.start(modalTrip);
      return;
    }
    closeTrip();
    toast(`${modalTrip.title}: 2027 dates are open with ${modalTrip.badge}. Our trip team will hold a spot for you.`);
  });
  $('#spotlightBook').addEventListener('click', () => toast('The Patagonia Traverse departs 14 Nov 2027 — 3 spots remaining. Ask us to hold yours!'));

  /* ---------- Trip Finder ---------- */
  const finderState = { pace: 'active', landscape: 'mountains', season: 'summer' };
  const paceLabels = { slow: 'Unhurried', active: 'Active', wild: 'Wild & remote' };
  function recommendTrip() {
    const scored = trips.map(trip => {
      let score = 0;
      if (trip.category === finderState.landscape) score += 50;
      if (trip.seasons.includes(finderState.season)) score += 26;
      if (trip.pace === finderState.pace) score += 24;
      else if ((finderState.pace === 'wild' && trip.pace === 'active') || (finderState.pace === 'active' && trip.pace === 'wild')) score += 10;
      return { trip, score };
    }).sort((a, b) => b.score - a.score);
    const best = scored[0].trip;
    const match = Math.min(99, 78 + Math.round(scored[0].score / 2.4));
    $('#finderResult').innerHTML = `
      <img src="${esc(best.image)}" alt="${esc(best.title)}" />
      <div class="finder-result-body">
        <span class="finder-match">✳ ${match}% MATCH FOR YOU</span>
        <h3>${esc(best.title)}</h3>
        <p>${esc(best.location)} · ${esc(best.duration)} · ${paceLabels[finderState.pace]} pace</p>
        <div class="finder-result-foot">
          <div><small>FROM / PERSON</small><strong>$${best.price.toLocaleString()}</strong></div>
          <button class="btn btn-lime" data-open-trip="${esc(best.id)}">View trip &#8599;</button>
        </div>
      </div>`;
  }
  $$('.pill-row').forEach(row => {
    row.addEventListener('click', e => {
      const pill = e.target.closest('.pill');
      if (!pill) return;
      $$('.pill', row).forEach(p => p.classList.remove('is-active'));
      pill.classList.add('is-active');
      finderState[row.dataset.group] = pill.dataset.value;
      recommendTrip();
    });
  });
  recommendTrip();

  /* ---------- Accordions ---------- */
  $$('.accordion').forEach(acc => {
    acc.addEventListener('click', e => {
      const trigger = e.target.closest('.acc-trigger');
      if (!trigger) return;
      const item = trigger.parentElement;
      const wasOpen = item.classList.contains('is-open');
      $$('.acc-item', acc).forEach(i => { i.classList.remove('is-open'); $('.acc-trigger', i).setAttribute('aria-expanded', 'false'); });
      if (!wasOpen) { item.classList.add('is-open'); trigger.setAttribute('aria-expanded', 'true'); }
    });
  });

  /* ---------- Live catalogue (falls back to the static data offline) ---------- */
  const money = cents => Math.round(cents / 100);

  function mapApiTrip(t) {
    const seats = t.seats_left;
    return {
      id: t.slug,
      slug: t.slug,
      title: t.title,
      location: `${t.destination} · ${t.country}`,
      category: t.category,
      seasons: t.seasons || [],
      pace: t.pace,
      duration: `${t.duration_days} Days`,
      group: `Max ${t.max_group_size}`,
      price: money(t.base_price_cents),
      badge: t.badge || (seats != null ? `${seats} spots left` : '2027 dates open'),
      rating: Number(t.rating_avg || 0).toFixed(2),
      image: t.hero_image,
      desc: t.summary,
      includes: [],
      next_departure: t.next_departure,
    };
  }

  async function hydrateCatalogue() {
    try {
      const response = await fetch(`${API_BASE}/trips?per_page=50`, {
        headers: { Accept: 'application/json' },
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      if (!data.items || !data.items.length) return;
      const mapped = data.items.map(mapApiTrip);
      window.TLW.setTrips(mapped);
      // Keep the spotlight + finder copy in sync with live availability.
      const patagonia = mapped.find(t => t.id === 'patagonia');
      if (patagonia) {
        const priceEl = $('#tripModalPrice');
        if (priceEl && !priceEl.textContent) priceEl.textContent = `$${patagonia.price.toLocaleString()}`;
      }
      document.documentElement.classList.add('has-api');
    } catch (error) {
      document.documentElement.classList.remove('has-api');
    }
  }
  hydrateCatalogue();

  /* ---------- Counter animation ---------- */
  const counters = $$('[data-count]');
  if ('IntersectionObserver' in window) {
    const counterObs = new IntersectionObserver((entries, obs) => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        const el = entry.target;
        const target = Number(el.dataset.count);
        const suffix = el.dataset.suffix || '';
        const start = performance.now();
        const tick = now => {
          const p = Math.min(1, (now - start) / 1300);
          const eased = 1 - Math.pow(1 - p, 3);
          el.textContent = Math.round(target * eased).toLocaleString() + suffix;
          if (p < 1) requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
        obs.unobserve(el);
      });
    }, { threshold: 0.5 });
    counters.forEach(c => counterObs.observe(c));
  } else {
    counters.forEach(c => { c.textContent = Number(c.dataset.count).toLocaleString() + (c.dataset.suffix || ''); });
  }

  /* ---------- Header, menu, reveals ---------- */
  const header = $('#header');
  const onScroll = () => header.classList.toggle('is-scrolled', window.scrollY > 80);
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  const menuToggle = $('#menuToggle');
  const mainNav = $('#mainNav');
  function closeMenu() {
    mainNav.classList.remove('is-open');
    menuToggle.setAttribute('aria-expanded', 'false');
    document.body.style.overflow = '';
  }
  menuToggle.addEventListener('click', () => {
    const open = mainNav.classList.toggle('is-open');
    menuToggle.setAttribute('aria-expanded', String(open));
    document.body.style.overflow = open ? 'hidden' : '';
  });
  $$('#mainNav a').forEach(a => a.addEventListener('click', closeMenu));

  if ('IntersectionObserver' in window) {
    const revealObs = new IntersectionObserver((entries, obs) => {
      entries.forEach(entry => {
        if (entry.isIntersecting) { entry.target.classList.add('is-visible'); obs.unobserve(entry.target); }
      });
    }, { threshold: 0.1, rootMargin: '0px 0px -40px 0px' });
    $$('.reveal').forEach(el => { if (!el.classList.contains('is-visible')) revealObs.observe(el); });
  } else {
    $$('.reveal').forEach(el => el.classList.add('is-visible'));
  }

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      if (!tripModal.hidden) closeTrip();
      else if (mainNav.classList.contains('is-open')) closeMenu();
    }
  });

  /* ---------- Public hooks for booking.js ---------- */
  window.TLW = {
    toast,
    openTrip,
    closeTrip,
    getTrips: () => trips,
    getTrip: id => trips.find(t => t.id === id),
    setTrips(next) {
      trips = next;
      renderGrid();
      applyFilters();
    },
    API_BASE,
  };

  /* ---------- Newsletter ---------- */
  $('#newsletterForm').addEventListener('submit', e => {
    e.preventDefault();
    const input = $('#newsletterEmail');
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(input.value.trim())) {
      toast('Please enter a valid email address.');
      input.focus();
      return;
    }
    if (window.TLW_BOOKING && window.TLW_BOOKING.subscribe) {
      window.TLW_BOOKING.subscribe(input.value.trim());
      input.value = '';
      return;
    }
    input.value = '';
    toast('You’re on the list. Field Notes arrive once a month — no noise.');
  });
})();
