const bookingDialog = document.querySelector('#booking');
const bookingForm = document.querySelector('#booking-form');
const bookingPost = document.querySelector('#booking-post');
const bookingService = document.querySelector('#booking-service');
const bookingDay = document.querySelector('#booking-day');
const bookingSlot = document.querySelector('#booking-slot');
const bookingSubmit = document.querySelector('#booking-submit');
const bookingStatus = document.querySelector('#booking-status');
let bookingCatalog;
let availabilityRequest = 0;
let bookingPending = false;

async function bookingFetch(path, options) {
  const response = await fetch(`/api/booking${path}`, { cache: 'no-store', ...options });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error?.message || 'Сервис записи недоступен.');
  return result;
}

function showBookingServices() {
  bookingService.replaceChildren(...bookingCatalog.services
    .filter(service => service.category_id === bookingPost.value)
    .map(service => new Option(service.name, service.id)));
}

async function refreshBookingSlots() {
  const request = ++availabilityRequest;
  bookingSubmit.disabled = true;
  bookingSlot.replaceChildren(new Option('Загрузка…', ''));
  try {
    const query = new URLSearchParams({ post: bookingPost.value, day: bookingDay.value });
    const { slots } = await bookingFetch(`/availability?${query}`);
    if (request !== availabilityRequest) return;
    const labels = { busy: 'занято', past: 'прошло', free: 'свободно' };
    bookingSlot.replaceChildren(new Option('Выберите время', ''), ...slots.map(slot => {
      const option = new Option(`${slot.time} — ${labels[slot.status]}`, slot.time);
      option.disabled = slot.status !== 'free';
      return option;
    }));
  } catch (error) {
    if (request === availabilityRequest) {
      bookingSlot.replaceChildren(new Option('Время недоступно', ''));
      bookingStatus.textContent = error.message;
    }
  }
}

document.querySelector('#open-booking').addEventListener('click', async () => {
  if (bookingPending) return;
  bookingDialog.showModal();
  bookingSubmit.disabled = true;
  bookingStatus.textContent = 'Загрузка расписания…';
  try {
    const { catalog, days } = await bookingFetch('/catalog');
    bookingCatalog = catalog;
    bookingPost.replaceChildren(...catalog.categories.map(post => new Option(post.name, post.id)));
    bookingDay.replaceChildren(...days.map(day => new Option(day.split('-').reverse().join('.'), day)));
    showBookingServices();
    bookingStatus.textContent = '';
    await refreshBookingSlots();
  } catch (error) {
    bookingStatus.textContent = error.message;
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
  bookingSubmit.disabled = bookingPending || !bookingSlot.value;
});

bookingForm.addEventListener('submit', async event => {
  event.preventDefault();
  if (bookingPending || !bookingSlot.value) return;
  bookingPending = true;
  for (const control of bookingForm.elements) control.disabled = true;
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
      body: JSON.stringify({ post: bookingPost.value, service: bookingService.value,
        day: bookingDay.value, slot: bookingSlot.value, client }),
    });
    bookingStatus.textContent = `Демонстрационная запись создана на ${bookingDay.selectedOptions[0].text} в ${bookingSlot.value}.`;
  } catch (error) {
    bookingStatus.textContent = error.message;
  } finally {
    await refreshBookingSlots();
    bookingPending = false;
    for (const select of bookingForm.querySelectorAll('select')) select.disabled = false;
  }
});
