const bookingDialog = document.querySelector('#booking');
const bookingForm = document.querySelector('#booking-form');
const bookingFields = document.querySelector('#booking-fields');
const bookingPost = document.querySelector('#booking-post');
const bookingService = document.querySelector('#booking-service');
const bookingDay = document.querySelector('#booking-day');
const bookingSlot = document.querySelector('#booking-slot');
const bookingSubmit = document.querySelector('#booking-submit');
const bookingStatus = document.querySelector('#booking-status');
let bookingCatalog;
let availabilityRequest = 0;
let bookingPending = false;
let catalogRequest = 0;

function bookingChoice(name, value, text, state) {
  const label = document.createElement('label');
  label.className = 'booking-choice';
  const input = document.createElement('input');
  input.type = 'radio';
  input.name = name;
  input.value = value;
  input.className = 'sr-only';
  const card = document.createElement('span');
  card.textContent = text;
  if (state) {
    card.dataset.state = state;
    input.disabled = state !== 'free';
    const status = document.createElement('small');
    status.className = 'booking-slot-status';
    status.textContent = { busy: 'Занято', past: 'Прошло', free: 'Свободно' }[state];
    card.append(status);
    if (!input.disabled) {
      const selected = document.createElement('small');
      selected.className = 'booking-slot-selected';
      selected.textContent = 'Выбрано';
      card.append(selected);
    }
  }
  label.append(input, card);
  return label;
}

function selectedPost() {
  return bookingPost.querySelector('input:checked').value;
}

async function bookingFetch(path, options) {
  const response = await fetch(`/api/booking${path}`, { cache: 'no-store', ...options });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error?.message || 'Сервис записи недоступен.');
  return result;
}

function showBookingServices() {
  bookingService.replaceChildren(...bookingCatalog.services
    .filter(service => service.category_id === selectedPost())
    .map(service => new Option(service.name, service.id)));
}

async function refreshBookingSlots() {
  const request = ++availabilityRequest;
  bookingSubmit.disabled = true;
  bookingSlot.textContent = 'Загрузка…';
  try {
    const query = new URLSearchParams({ post: selectedPost(), day: bookingDay.value });
    const { slots } = await bookingFetch(`/availability?${query}`);
    if (request !== availabilityRequest) return;
    bookingSlot.replaceChildren(...slots.map(({ time, status }) => {
      const endHour = String(Number(time.slice(0, 2)) + 1).padStart(2, '0');
      return bookingChoice('slot', time, `${time}–${endHour}${time.slice(2)}`, status);
    }));
  } catch (error) {
    if (request === availabilityRequest) {
      bookingSlot.textContent = 'Время недоступно';
      bookingStatus.textContent = error.message;
    }
  }
}

document.querySelector('#open-booking').addEventListener('click', async () => {
  if (bookingPending) return;
  const request = ++catalogRequest;
  ++availabilityRequest;
  bookingDialog.showModal();
  bookingFields.disabled = true;
  bookingSubmit.disabled = true;
  bookingSlot.replaceChildren();
  bookingStatus.textContent = 'Загрузка расписания…';
  try {
    const { catalog, days } = await bookingFetch('/catalog');
    if (request !== catalogRequest || !bookingDialog.open) return;
    bookingCatalog = catalog;
    bookingPost.replaceChildren(...catalog.categories.map(post => bookingChoice('post', post.id, post.name)));
    bookingPost.querySelector('input').checked = true;
    bookingDay.replaceChildren(...days.map(day => new Option(day.split('-').reverse().join('.'), day)));
    showBookingServices();
    bookingFields.disabled = false;
    bookingStatus.textContent = '';
    await refreshBookingSlots();
  } catch (error) {
    if (request === catalogRequest) bookingStatus.textContent = error.message;
  }
});

bookingPost.addEventListener('change', () => {
  showBookingServices();
  bookingStatus.textContent = '';
  void refreshBookingSlots();
});
bookingDay.addEventListener('change', () => {
  bookingStatus.textContent = '';
  void refreshBookingSlots();
});
bookingSlot.addEventListener('change', () => {
  bookingSubmit.disabled = bookingPending || !bookingSlot.querySelector('input:checked');
});

bookingForm.addEventListener('submit', async event => {
  event.preventDefault();
  const slot = bookingSlot.querySelector('input:checked');
  if (bookingPending || !slot || slot.disabled) return;
  bookingPending = true;
  bookingFields.disabled = true;
  bookingSubmit.disabled = true;
  try {
    const storageKey = 'msp.booking.client';
    let client = localStorage.getItem(storageKey);
    if (!client) {
      client = crypto.randomUUID();
      localStorage.setItem(storageKey, client);
    }
    await bookingFetch('', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ post: selectedPost(), service: bookingService.value,
        day: bookingDay.value, slot: slot.value, client }),
    });
    bookingStatus.textContent = `Демонстрационная запись создана на ${bookingDay.selectedOptions[0].text} в ${slot.value}.`;
  } catch (error) {
    bookingStatus.textContent = error.message;
  } finally {
    await refreshBookingSlots();
    bookingPending = false;
    bookingFields.disabled = false;
  }
});
