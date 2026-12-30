/* The Long Way — API client + checkout, auth and account UI.
   Talks to the FastAPI backend on the same origin (/api/v1).
   Fails soft: if the API is unreachable the site stays a static brochure. */
(() => {
  'use strict';

  const $ = (sel, ctx = document) => ctx.querySelector(sel);
  const API = (window.TLW && window.TLW.API_BASE) || '/api/v1';
  const SESSION_KEY = 'tlw.session';
  const toast = (msg) => (window.TLW && window.TLW.toast ? window.TLW.toast(msg) : console.log(msg));

  const money = (cents) =>
    cents == null ? '—' : '$' + (cents / 100).toLocaleString(undefined, {
      minimumFractionDigits: cents % 100 ? 2 : 0,
      maximumFractionDigits: 2,
    });

  const dateLabel = (iso) => {
    if (!iso) return '—';
    const d = new Date(iso.length > 10 ? iso : iso + 'T12:00:00');
    return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  };

  /* ---------- Session ---------- */
  let session = null;
  try {
    session = JSON.parse(localStorage.getItem(SESSION_KEY) || 'null');
  } catch (_) {
    session = null;
  }

  function saveSession(next) {
    session = next;
    if (next) localStorage.setItem(SESSION_KEY, JSON.stringify(next));
    else localStorage.removeItem(SESSION_KEY);
    paintAccountButton();
  }

  function paintAccountButton() {
    const label = $('#accountLabel');
    if (label) label.textContent = session && session.user ? session.user.full_name.split(' ')[0] : 'Sign in';
  }
  paintAccountButton();

  /* ---------- HTTP ---------- */
  async function api(path, { method = 'GET', body, headers = {}, retry = true } = {}) {
    const opts = { method, headers: { Accept: 'application/json', ...headers } };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    if (session && session.access) opts.headers.Authorization = `Bearer ${session.access}`;

    const response = await fetch(`${API}${path}`, opts);

    if (response.status === 401 && retry && session && session.refresh) {
      const refreshed = await refreshSession();
      if (refreshed) return api(path, { method, body, headers, retry: false });
    }

    let payload = null;
    try {
      payload = await response.json();
    } catch (_) {
      payload = null;
    }

    if (!response.ok) {
      const error = new Error(
        (payload && payload.error && payload.error.message) || `Request failed (${response.status})`
      );
      error.status = response.status;
      error.code = payload && payload.error ? payload.error.code : 'unknown';
      error.details = payload && payload.error ? payload.error.details : null;
      throw error;
    }
    return payload;
  }

  async function refreshSession() {
    try {
      const tokens = await api('/auth/refresh', {
        method: 'POST',
        body: { refresh_token: session.refresh },
        retry: false,
      });
      saveSession({ access: tokens.access_token, refresh: tokens.refresh_token, user: tokens.user });
      return true;
    } catch (_) {
      saveSession(null);
      return false;
    }
  }

  async function signIn(email, password) {
    const tokens = await api('/auth/login', { method: 'POST', body: { email, password }, retry: false });
    saveSession({ access: tokens.access_token, refresh: tokens.refresh_token, user: tokens.user });
    return tokens.user;
  }

  async function signUp(email, password, fullName) {
    const tokens = await api('/auth/register', {
      method: 'POST',
      body: { email, password, full_name: fullName },
      retry: false,
    });
    saveSession({ access: tokens.access_token, refresh: tokens.refresh_token, user: tokens.user });
    return tokens.user;
  }

  /** Create the account, or sign in if it already exists. */
  async function ensureSession({ email, password, fullName }) {
    if (session && session.access) return session.user;
    try {
      return await signUp(email, password, fullName);
    } catch (error) {
      if (error.status === 409) return await signIn(email, password);
      throw error;
    }
  }

  /* ---------- Modal plumbing ---------- */
  function openModal(el) {
    el.hidden = false;
    document.body.style.overflow = 'hidden';
  }
  function closeModal(el) {
    el.hidden = true;
    if (document.querySelector('.modal:not([hidden])') === null) document.body.style.overflow = '';
  }

  const tripModal = $('#tripModal');
  const authModal = $('#authModal');
  const accountModal = $('#accountModal');
  const detailsBody = tripModal ? $('#tripModal .modal-panel > .modal-body') : null;
  const bookingBody = $('#bookingBody');
  const successBody = $('#bookingSuccess');

  function showPanel(panel) {
    if (!detailsBody) return;
    [detailsBody, bookingBody, successBody].forEach((el) => {
      if (el) el.hidden = el !== panel;
    });
    const panelEl = tripModal.querySelector('.modal-panel');
    if (panelEl) {
      panelEl.classList.toggle('is-checkout', panel !== detailsBody);
      panelEl.scrollTop = 0;
    }
  }

  /* ---------- Checkout state ---------- */
  const state = { trip: null, detail: null, departure: null, travellers: 2, promo: '', quote: null, busy: false };

  function resetCheckout() {
    state.detail = null;
    state.departure = null;
    state.quote = null;
    state.travellers = 2;
    state.promo = '';
    const dep = $('#bookDeparture');
    if (dep) dep.innerHTML = '';
    const promos = $('#bookPromo');
    if (promos) promos.value = '';
    const tr = $('#bookTravellers');
    if (tr) tr.value = '2';
    const lines = $('#bookPriceLines');
    if (lines) lines.innerHTML = '<p class="muted">Loading live availability…</p>';
    paintContactFields();
  }

  function paintContactFields() {
    const authField = $('#bookAuthField');
    const nameField = $('#bookName');
    const emailField = $('#bookEmail');
    const phoneField = $('#bookPhone');
    if (!nameField) return;
    const user = session && session.user;
    if (user) {
      authField.hidden = true;
      nameField.value = nameField.value || user.full_name;
      emailField.value = emailField.value || user.email;
      emailField.readOnly = true;
      nameField.readOnly = true;
    } else {
      authField.hidden = false;
      emailField.readOnly = false;
      nameField.readOnly = false;
      const pw = $('#bookPassword');
      if (pw) pw.value = '';
    }
    if (phoneField && user && user.phone) phoneField.value = phoneField.value || user.phone;
  }

  function renderDepartures(departures) {
    const select = $('#bookDeparture');
    if (!select) return;
    const bookable = departures.filter((d) => d.status !== 'cancelled');
    if (!bookable.length) {
      select.innerHTML = '<option value="">No departures scheduled</option>';
      return;
    }
    select.innerHTML = bookable.map((d) => {
      const seats = d.seats_left;
      const short = (iso) => new Date(iso + 'T12:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
      const label = `${short(d.start_date)} → ${dateLabel(d.end_date)} · ${money(d.price_cents)} · ${seats} seat${seats === 1 ? '' : 's'} left`;
      return `<option value="${esc(d.id)}" ${seats === 0 ? 'disabled' : ''}>${esc(label)}${seats === 0 ? ' (sold out)' : ''}</option>`;
    }).join('');
    state.departure = bookable.find((d) => d.seats_left > 0) || bookable[0];
    select.value = state.departure.id;
    const travellersInput = $('#bookTravellers');
    if (state.departure && travellersInput) {
      travellersInput.max = String(Math.max(1, Math.min(12, state.departure.seats_left || 1)));
      if (Number(travellersInput.value) > Number(travellersInput.max)) {
        travellersInput.value = travellersInput.max;
      }
    }
  }

  async function loadQuote() {
    if (!state.trip || !state.departure) return;
    const travellers = Math.max(1, Number($('#bookTravellers').value) || 1);
    state.travellers = travellers;
    const lines = $('#bookPriceLines');
    try {
      const quote = await api('/quotes', {
        method: 'POST',
        body: {
          trip_id: state.detail ? state.detail.id : state.trip.id,
          departure_id: state.departure.id,
          travellers,
          promo_code: state.promo || null,
        },
      });
      state.quote = quote;
      renderQuote(quote);
    } catch (error) {
      if (lines) {
        lines.innerHTML = `<p class="price-error">${esc(error.message)}</p>`;
      }
      state.quote = null;
    }
  }

  function renderQuote(quote) {
    const lines = $('#bookPriceLines');
    if (!lines) return;
    const rows = [
      [`${quote.travellers} × ${money(quote.unit_price_cents)} per person`, money(quote.subtotal_cents)],
      quote.discount_cents ? [`Promo ${quote.promo_code} (${quote.promo_label})`, '−' + money(quote.discount_cents)] : null,
      [`Tax (${(quote.tax_rate_bps / 100).toFixed(0)}%)`, money(quote.tax_cents)],
    ].filter(Boolean);

    lines.innerHTML = `
      ${rows.map(([label, value]) => `<div class="price-line"><span>${esc(label)}</span><span>${esc(value)}</span></div>`).join('')}
      <div class="price-line price-total"><span>Total</span><span>${money(quote.total_cents)}</span></div>
      <p class="price-meta">Deposit option ${money(quote.deposit_cents)} · ${quote.seats_left} seat${quote.seats_left === 1 ? '' : 's'} left on this departure</p>`;
  }

  async function start(trip) {
    state.trip = trip;
    state.promo = '';
    resetCheckout();
    showPanel(bookingBody);
    const title = $('#bookingTitle');
    if (title) title.textContent = trip.title;

    try {
      const detail = await api(`/trips/${encodeURIComponent(trip.slug || trip.id)}`);
      state.detail = detail;
      renderDepartures(detail.departures || []);
      if (title) title.textContent = detail.title;
      await loadQuote();
    } catch (error) {
      const lines = $('#bookPriceLines');
      if (lines) {
        lines.innerHTML = `<p class="price-error">Live booking is unavailable right now (${esc(error.message)}). Email hello@thelongway.co and we'll hold a seat for you.</p>`;
      }
    }
  }

  /* ---------- Wire the checkout controls ---------- */
  if (bookingBody) {
    $('#bookingBack').addEventListener('click', () => {
      showPanel(detailsBody);
      document.body.style.overflow = 'hidden';
    });
    $('#bookDeparture').addEventListener('change', (event) => {
      state.departure = (state.detail ? state.detail.departures : []).find((d) => d.id === event.target.value) || null;
      const travellersInput = $('#bookTravellers');
      if (state.departure && travellersInput) {
        travellersInput.max = String(Math.max(1, Math.min(12, state.departure.seats_left || 1)));
        if (Number(travellersInput.value) > Number(travellersInput.max)) travellersInput.value = travellersInput.max;
      }
      loadQuote();
    });
    $('#bookTravellers').addEventListener('change', loadQuote);
    $('#bookTravellers').addEventListener('input', debounce(loadQuote, 400));
    $('#bookPromo').addEventListener('change', (event) => {
      state.promo = event.target.value.trim().toUpperCase();
      loadQuote();
    });
    $('#bookPay').addEventListener('click', pay);
  }

  function debounce(fn, ms) {
    let timer;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), ms);
    };
  }

  async function pay() {
    if (state.busy) return;
    const button = $('#bookPay');
    const name = $('#bookName').value.trim();
    const email = $('#bookEmail').value.trim();
    const phone = $('#bookPhone').value.trim();
    const password = ($('#bookPassword') || {}).value || '';

    if (!state.quote || !state.departure) {
      toast('Pick a departure first — the live calendar is still loading.');
      return;
    }
    if (name.length < 2) return toast('Please add the lead traveller’s full name.');
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return toast('That email doesn’t look right.');
    if (!(session && session.access) && password.length < 10) {
      return toast('Add a password (10+ characters) so you can manage the booking.');
    }

    state.busy = true;
    const label = button.textContent;
    button.disabled = true;
    button.textContent = 'Holding your seats…';

    try {
      await ensureSession({ email, password, fullName: name });
      paintContactFields();

      const idempotencyKey =
        window.crypto && crypto.randomUUID ? crypto.randomUUID() : `key-${Date.now()}-${Math.random()}`;

      const created = await api('/bookings', {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey },
        body: {
          trip_id: state.detail.id,
          departure_id: state.departure.id,
          travellers: state.travellers,
          contact_name: name,
          contact_email: email,
          contact_phone: phone || null,
          promo_code: state.promo || null,
          payment_option: 'full',
        },
      });

      button.textContent = 'Confirming payment…';
      const confirmed = await api(
        `/bookings/${created.booking.reference}/payments/${created.payment.id}/confirm`,
        { method: 'POST', body: { payment_method: 'card', simulate: 'success' } }
      );

      renderSuccess(confirmed.booking, state.detail);
      toast(`Booked — ${confirmed.booking.reference}`);
    } catch (error) {
      if (error.code === 'promo_invalid') {
        toast(error.message);
        $('#bookPromo').focus();
      } else if (error.code === 'insufficient_availability') {
        toast(error.message);
        await start(state.trip); // refresh inventory
        return;
      } else {
        toast(error.message || 'Something went wrong. Please try again.');
      }
    } finally {
      state.busy = false;
      button.disabled = false;
      button.textContent = label;
    }
  }

  function renderSuccess(booking, trip) {
    const dep = booking.departure || state.departure;
    $('#bookSuccessRef').textContent = booking.reference;
    $('#bookSuccessTravellers').textContent = String(booking.travellers);
    $('#bookSuccessTotal').textContent = money(booking.total_cents);
    $('#bookSuccessTitle').textContent = `You’re going to ${(trip.destination || trip.title).split(' · ')[0]}.`;
    $('#bookSuccessMeta').textContent =
      `${trip.title} · ${dateLabel(dep.start_date)} → ${dateLabel(dep.end_date)} · ` +
      `A confirmation is on its way to ${booking.contact_email}. Free cancellation up to 60 days before departure.`;
    showPanel(successBody);
    // Refresh availability in the catalogue so seats left stay honest.
    if (window.TLW && window.TLW.getTrips) {
      api('/trips?per_page=50')
        .then((data) => {
          const mapped = data.items.map((t) => {
            const current = window.TLW.getTrip(t.slug) || {};
            return {
              ...current,
              id: t.slug,
              slug: t.slug,
              title: t.title,
              location: `${t.destination} · ${t.country}`,
              category: t.category,
              seasons: t.seasons,
              pace: t.pace,
              duration: `${t.duration_days} Days`,
              group: `Max ${t.max_group_size}`,
              price: Math.round(t.base_price_cents / 100),
              badge: t.badge || (t.seats_left != null ? `${t.seats_left} spots left` : current.badge),
              rating: Number(t.rating_avg || 0).toFixed(2),
              image: t.hero_image,
              desc: t.summary,
              includes: current.includes || [],
            };
          });
          window.TLW.setTrips(mapped);
        })
        .catch(() => {});
    }
  }

  /* ---------- Auth modal ---------- */
  let authMode = 'signin';

  function setAuthMode(mode) {
    authMode = mode;
    const isSignup = mode === 'signup';
    $('#authTitle').textContent = isSignup ? 'Create your account' : 'Sign in';
    $('#authNameField').hidden = !isSignup;
    $('#authHint').textContent = isSignup
      ? '10+ characters with a capital letter and a number.'
      : 'Welcome back — your bookings are waiting.';
    $('#authSubmit').innerHTML = isSignup ? 'Create account &#8594;' : 'Sign in &#8594;';
    $('#authToggle').textContent = isSignup ? 'Already booked with us? Sign in' : 'New here? Create an account';
    $('#authPassword').autocomplete = isSignup ? 'new-password' : 'current-password';
  }

  const accountBtn = $('#accountBtn');
  if (accountBtn) {
    accountBtn.addEventListener('click', () => {
      if (session && session.access) openAccount();
      else {
        setAuthMode('signin');
        openModal(authModal);
        $('#authEmail').focus();
      }
    });
  }

  document.addEventListener('click', (event) => {
    if (event.target.closest('[data-close-auth]')) closeModal(authModal);
    if (event.target.closest('[data-close-account]')) closeModal(accountModal);
  });

  const authToggle = $('#authToggle');
  if (authToggle) authToggle.addEventListener('click', () => setAuthMode(authMode === 'signin' ? 'signup' : 'signin'));

  const authForm = $('#authForm');
  if (authForm) {
    authForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const email = $('#authEmail').value.trim();
      const password = $('#authPassword').value;
      const fullName = $('#authName').value.trim() || email.split('@')[0];
      const submit = $('#authSubmit');
      submit.disabled = true;
      try {
        const user = authMode === 'signup' ? await signUp(email, password, fullName) : await signIn(email, password);
        closeModal(authModal);
        toast(`Welcome, ${user.full_name.split(' ')[0]}.`);
        if ($('#bookingBody') && !$('#bookingBody').hidden) {
          paintContactFields();
          loadQuote();
        }
      } catch (error) {
        const hint = $('#authHint');
        hint.textContent = Array.isArray(error.details)
          ? `Password needs: ${error.details.join(' ')}`
          : error.message;
      } finally {
        submit.disabled = false;
      }
    });
  }

  /* ---------- Confirmation actions ---------- */
  const successAccount = $('#bookSuccessAccount');
  if (successAccount) {
    successAccount.addEventListener('click', () => {
      if (window.TLW && window.TLW.closeTrip) window.TLW.closeTrip();
      openAccount();
    });
  }
  const successClose = $('#bookSuccessClose');
  if (successClose) {
    successClose.addEventListener('click', () => {
      if (window.TLW && window.TLW.closeTrip) window.TLW.closeTrip();
      const journeys = document.getElementById('journeys');
      if (journeys) journeys.scrollIntoView({ behavior: 'smooth' });
    });
  }

  /* ---------- My bookings ---------- */
  async function openAccount() {
    openModal(accountModal);
    const list = $('#bookingList');
    const meta = $('#accountMeta');
    meta.textContent = `Signed in as ${session.user.email}`;
    list.innerHTML = '<p class="muted">Loading your journeys…</p>';
    try {
      const bookings = await api('/bookings');
      if (!bookings.length) {
        list.innerHTML = '<p class="muted">No bookings yet. Your first journey is one tap away.</p>';
        return;
      }
      list.innerHTML = bookings.map(bookingRow).join('');
    } catch (error) {
      list.innerHTML = `<p class="price-error">${esc(error.message)}</p>`;
    }
  }

  function bookingRow(booking) {
    const trip = booking.trip || {};
    const dep = booking.departure || {};
    const cancellable = ['pending', 'confirmed'].includes(booking.status);
    const refundHint = booking.status === 'confirmed'
      ? 'Refund follows the cancellation policy at the time of booking.'
      : '';
    return `
      <article class="booking-item" data-reference="${esc(booking.reference)}">
        <div class="booking-item-main">
          <span class="status-pill status-${esc(booking.status)}">${esc(booking.status)}</span>
          <h4>${esc(trip.title || 'Journey')}</h4>
          <p class="booking-item-meta">${dateLabel(dep.start_date)} → ${dateLabel(dep.end_date)} · ${booking.travellers} traveller${booking.travellers === 1 ? '' : 's'} · ${money(booking.total_cents)}</p>
          <p class="booking-item-ref">REF ${esc(booking.reference)} · ${booking.refund_cents
            ? `refunded ${money(booking.refund_cents)} of ${money(booking.total_cents)}`
            : esc(booking.payment_status.replace(/_/g, ' '))}</p>
          ${refundHint ? `<p class="booking-item-note">${refundHint}</p>` : ''}
        </div>
        ${cancellable ? `<button class="link-btn booking-cancel" data-cancel="${esc(booking.reference)}">Cancel booking</button>` : ''}
      </article>`;
  }

  const bookingList = $('#bookingList');
  if (bookingList) {
    bookingList.addEventListener('click', async (event) => {
      const button = event.target.closest('[data-cancel]');
      if (!button) return;
      const reference = button.dataset.cancel;
      if (button.dataset.confirm !== 'yes') {
        button.dataset.confirm = 'yes';
        button.textContent = 'Tap again to confirm cancellation';
        button.classList.add('is-armed');
        return;
      }
      button.disabled = true;
      button.textContent = 'Cancelling…';
      try {
        const booking = await api(`/bookings/${reference}/cancel`, {
          method: 'POST',
          body: { reason: 'Customer cancelled from account panel' },
        });
        toast(
          booking.refund_cents
            ? `Cancelled. ${money(booking.refund_cents)} is being refunded to your card.`
            : 'Cancelled. This departure was inside the non-refundable window.'
        );
        openAccount();
      } catch (error) {
        toast(error.message);
        button.disabled = false;
        button.textContent = 'Cancel booking';
      }
    });
  }

  const signOutBtn = $('#signOutBtn');
  if (signOutBtn) {
    signOutBtn.addEventListener('click', async () => {
      try {
        if (session && session.refresh) {
          await api('/auth/logout', { method: 'POST', body: { refresh_token: session.refresh }, retry: false });
        }
      } catch (_) {
        /* best effort */
      }
      saveSession(null);
      closeModal(accountModal);
      toast('Signed out. See you on the trail.');
    });
  }

  const browseBtn = $('#accountBrowse');
  if (browseBtn) {
    browseBtn.addEventListener('click', () => {
      closeModal(accountModal);
      const journeys = document.getElementById('journeys');
      if (journeys) journeys.scrollIntoView({ behavior: 'smooth' });
    });
  }

  /* ---------- Newsletter ---------- */
  async function subscribe(email) {
    try {
      const result = await api('/newsletter', { method: 'POST', body: { email, source: 'site' } });
      toast(
        result.status === 'already_subscribed'
          ? 'You’re already on the list — nice.'
          : 'You’re on the list. Field Notes arrive once a month — no noise.'
      );
    } catch (error) {
      toast(error.message || 'Could not subscribe right now.');
    }
  }

  /* ---------- Escape key closes the extra modals ---------- */
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    if (!authModal.hidden) closeModal(authModal);
    else if (!accountModal.hidden) closeModal(accountModal);
  });

  /* ---------- Expose for script.js ---------- */
  // Called every time the trip modal opens, so the checkout never shows stale state.
  function onOpen() {
    showPanel(detailsBody);
    resetCheckout();
    state.trip = null;
  }

  window.TLW_BOOKING = { start, subscribe, openAccount, api, money, onOpen };
  document.documentElement.classList.add('has-api-client');
})();
