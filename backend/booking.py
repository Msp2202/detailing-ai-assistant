"""In-memory booking for one application process."""

from datetime import date, datetime, time, timedelta
from threading import Lock
from uuid import UUID
from zoneinfo import ZoneInfo


class BookingError(ValueError):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


class BookingStore:
    def __init__(self, catalog, business, clock=datetime.now):
        self.catalog = catalog
        self.services = {item['id']: item['category_id'] for item in catalog['services']}
        self.posts = {item['id'] for item in catalog['categories']}
        self.zone = ZoneInfo(business.get('timezone', 'Europe/Moscow'))
        self.opens = time.fromisoformat(business['schedule']['opens_at'])
        self.closes = time.fromisoformat(business['schedule']['closes_at'])
        self.clock = clock
        self.lock = Lock()
        self.bookings: dict[tuple[str, datetime], UUID] = {}

    def dates(self, now):
        return [now.date() + timedelta(days=offset) for offset in range(7)]

    def slots(self, post: str, day: date, now):
        if post not in self.posts or day not in self.dates(now):
            raise BookingError('Проверьте направление и дату записи.')
        start = datetime.combine(day, self.opens, self.zone)
        close = datetime.combine(day, self.closes, self.zone)
        hour = timedelta(hours=1)
        while start + hour <= close:
            yield start
            start += hour

    def availability(self, post: str, day: date):
        with self.lock:
            now = self.clock(self.zone)
            return [
                {'time': start.strftime('%H:%M'), 'status': (
                    'busy' if (post, start) in self.bookings else
                    'past' if start < now else 'free'
                )}
                for start in self.slots(post, day, now)
            ]

    def book(self, post: str, service: str, day: date, slot: str, client: UUID):
        with self.lock:
            now = self.clock(self.zone)
            if self.services.get(service) != post:
                raise BookingError('Услуга не относится к выбранному посту.')
            start = next((start for start in self.slots(post, day, now)
                          if start.strftime('%H:%M') == slot), None)
            if start is None or start < now:
                raise BookingError('Выберите будущий час в рабочем расписании.')
            self.bookings = {key: owner for key, owner in self.bookings.items()
                             if key[1].date() >= now.date()}
            if (post, start) in self.bookings:
                raise BookingError('Это время уже занято.', 409)
            if any(self.bookings.get((other, start)) == client for other in self.posts):
                raise BookingError('У вас уже есть запись на это время.', 409)
            self.bookings[post, start] = client
