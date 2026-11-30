"""Availability requires a matching reply for each attempt, including after a restart."""
import json
import os
import unittest
from threading import Thread

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication
from utils.resonance_control import ResonanceAppProxy

APP = QApplication.instance() or QApplication([])


class AvailabilityTests(unittest.TestCase):
    def test_reply_from_driver_thread(self):
        workers = []

        def send(value):
            request = json.loads(value)
            worker = Thread(target=proxy.receive_status, args=(json.dumps(dict(
                type='service_status', service=request['service'],
                request_id=request['request_id'], available=True)),))
            workers.append(worker)
            worker.start()

        proxy = ResonanceAppProxy(send)
        self.assertTrue(proxy.getService('Recorder').isAvailable(500))
        for worker in workers:
            worker.join()

    def test_fresh_reply_required_on_every_check(self):
        available = True

        def send(value):
            request = json.loads(value)
            response = dict(type='service_status', service=request['service'],
                            request_id=request['request_id'], available=available)
            QTimer.singleShot(0, lambda: proxy.receive_status(json.dumps(response)))

        proxy = ResonanceAppProxy(send)
        service = proxy.getService('CustomRecorder')
        self.assertTrue(service.isAvailable(50))
        available = False
        self.assertFalse(service.isAvailable(50))
        available = True
        self.assertTrue(service.isAvailable(50))

    def test_missing_malformed_or_unrelated_reply_fails_closed(self):
        def send(value):
            request = json.loads(value)
            for response in ('not json', '[]', json.dumps(dict(
                    type='service_status', service=request['service'],
                    request_id='old-request', available=True)), json.dumps(dict(
                    type='service_status', service='OtherService',
                    request_id=request['request_id'], available=True))):
                proxy.receive_status(response)

        proxy = ResonanceAppProxy(send)
        self.assertFalse(proxy.getService('Recorder').isAvailable(30))
        silent = ResonanceAppProxy(lambda _: None)
        self.assertFalse(silent.getService('Recorder').isAvailable(30))
