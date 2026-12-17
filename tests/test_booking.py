from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.booking import BookingError, BookingStore
from backend.knowledge import load_business_data
from backend.main import create_app


class BookingTests(unittest.TestCase):
    def setUp(self):
        self.store = BookingStore(*load_business_data(), clock=self.clock)
        self.day = self.clock(self.store.zone).date()
        self.client = uuid4()

    @staticmethod
    def clock(zone):
        return datetime(2026, 12, 17, 10, 30, tzinfo=zone)

    def test_conflicts_and_independent_posts(self):
        self.store.book('car_wash', 'W01', self.day, '11:00', self.client)
        for post, service, client in [('car_wash', 'W02', uuid4()),
                                       ('dry_cleaning', 'C01', self.client)]:
            with self.assertRaises(BookingError) as caught:
                self.store.book(post, service, self.day, '11:00', client)
            self.assertEqual(caught.exception.status, 409)
        self.store.book('dry_cleaning', 'C01', self.day, '11:00', uuid4())
        self.store.book('dry_cleaning', 'C01', self.day, '12:00', self.client)

    def test_boundaries(self):
        for offset, slot, service in [(-1, '19:00', 'W01'), (7, '09:00', 'W01'),
                                      (0, '10:00', 'W01'), (1, '08:00', 'W01'),
                                      (1, '20:00', 'W01'), (1, '09:30', 'W01'),
                                      (1, '09:00', 'C01')]:
            with self.subTest(offset=offset, slot=slot, service=service):
                with self.assertRaises(BookingError):
                    self.store.book('car_wash', service, self.day + timedelta(days=offset), slot, self.client)
        last_day = self.day + timedelta(days=6)
        self.store.book('car_wash', 'W01', last_day, '19:00', self.client)
        slots = self.store.availability('car_wash', last_day)
        self.assertEqual(slots[0], {'time': '09:00', 'status': 'free'})
        self.assertEqual(slots[-1], {'time': '19:00', 'status': 'busy'})

    def test_concurrent_booking_has_one_winner(self):
        def attempt(_):
            try:
                self.store.book('car_wash', 'W01', self.day, '11:00', uuid4())
                return 201
            except BookingError as error:
                return error.status

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sorted(pool.map(attempt, range(8))), [201] + [409] * 7)

    def test_http_routes(self):
        app = create_app(chat_provider=lambda _: 'mock')
        with TestClient(app) as http:
            app.state.booking = self.store
            result = http.get('/api/booking/catalog').json()
            self.assertEqual(len(result['days']), 7)
            self.assertEqual(len(result['catalog']['services']), 12)
            payload = dict(post='car_wash', service='W01', day=self.day.isoformat(),
                           slot='11:00', client=str(self.client))
            self.assertEqual(http.post('/api/booking', json=payload).status_code, 201)
            self.assertEqual(http.post('/api/booking', json=payload).status_code, 409)
            self.assertEqual(http.post('/api/booking', json={**payload, 'client': 'bad'}).status_code, 422)
            response = http.get('/api/booking/availability', params={'post': 'car_wash', 'day': payload['day']})
            self.assertIn({'time': '11:00', 'status': 'busy'}, response.json()['slots'])
