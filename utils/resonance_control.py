import subprocess
import json
from pathlib import Path
import os
from uuid import uuid4

from PyQt5.QtCore import QObject, QEventLoop, QTimer, pyqtSignal

from utils.dispatcher import CallDispatcher
from drivers.resonance_foreign_driver import Driver

class ServiceProxy:
    """Объект конкретного сервиса"""
    def __init__(self, name, stream, app=None):
        self.name = name
        self._stream = stream
        self._app = app

    def isAvailable(self, timeout_ms=2000):
        """Require a fresh discovery reply from the control service; fail closed."""
        if self._app is None:
            return False
        request_id = uuid4().hex
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        replies = []

        def receive(message):
            if message.get('request_id') == request_id and message.get('service') == self.name:
                replies.append(message.get('available') is True)
                loop.quit()

        self._app.statusReceived.connect(receive)
        try:
            timer.start(timeout_ms)
            self._stream(json.dumps({'service': self.name, 'type': 'check', 'request_id': request_id}))
            if not replies:
                loop.exec_()
            return bool(replies and replies[0])
        finally:
            timer.stop()
            self._app.statusReceived.disconnect(receive)

    def sendParameter(self, param, value):
        # check whether works or not
        """Отправка команды в QML-поток"""
        message = {
            "service": self.name,
            "type": "parameter",
            "param": param,
            "value": value
        }
        # stream должен иметь метод send(), который шлёт JSON в QML
        self._stream(json.dumps(message))
        print(f"[Proxy] Sent to {self.name}: {param}={value}")

    def sendTransition(self, command, stream=None, add_stimuli=None, filename=None):
        # works
        """Отправка команды в QML-поток"""
        message = {
            "service": self.name,
            "type": "command",
            "command": command, 
            "stream": stream,
            "filename": filename
        }
        if add_stimuli:
            message["add_stimuli"] = add_stimuli
        # stream должен иметь метод send(), который шлёт JSON в QML
        self._stream(json.dumps(message))
        print(f"[Proxy] Sent to {self.name}: command={command}")
    
    def checkState(self):
        self._stream(json.dumps({"service": self.name, "type": "check"}))
        print(f"[Proxy] Sent to {self.name}: get state")

class ResonanceAppProxy(QObject):
    """Псевдо-ResonanceApp для Python"""
    statusReceived = pyqtSignal(object)

    def __init__(self, qml_stream):
        super().__init__()
        self._stream = qml_stream
        self._services = {}

    def receive_status(self, text, timestamp=0):
        try:
            message = json.loads(text)
        except (ValueError, TypeError):
            return
        if isinstance(message, dict) and message.get('type') == 'service_status':
            self.statusReceived.emit(message)

    def getService(self, name):
        """Возвращает объект сервиса (создаёт, если ещё нет)"""
        if name not in self._services:
            self._services[name] = ServiceProxy(name, self._stream, self)
        return self._services[name]
