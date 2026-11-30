"""Run experiment scripts and coordinate their lifetime with NVX recording."""
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from PyQt5.QtCore import QProcess, QProcessEnvironment, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QFileDialog, QMessageBox,
)


# (button identity, caption, settings field, filename suffix, record NVX)
STEPS = [
    ("eyes", "откр-закр глаза", "eyes_script", "op_cl_eyes", True),
    ("fullamp", "полная амплитуда", "fullamp_script", "fullamp", True),
    ("reduction1", "уменьшение 1", "ampreduction_script", "ampreduction", True),
    ("survey1", "опросник 1", "survey_script", "survey", False),
    *[(f"reduction{n}", f"уменьшение {n}", "ampreduction_script", "ampreduction", True)
      for n in range(2, 7)],
    ("survey2", "опросник 2", "survey_script", "survey", False),
]
FILE_PATTERN = re.compile(r"^(\d+)_(?:.+_)?(?:op_cl_eyes|fullamp|ampreduction|survey)\.hdf$", re.IGNORECASE)


class StimuliControlPanel(QFrame):
    busyChanged = pyqtSignal(bool)

    def __init__(self, settings, resonance, parent=None):
        super().__init__(parent)
        self.app_settings = settings
        self.settings = settings.stimuli_settings
        self._service = resonance.getService(settings.recorder_service_name)
        self._process = None
        self._active_step = None
        self._record_on = False
        self._record_path = None
        self._pending_save = None
        self._numbers = {}
        self._output = ""
        self._cancelled = False
        self._closing = False
        self._checking_recorder = False
        self.setMinimumWidth(245)
        self.setMaximumWidth(300)
        self.setStyleSheet('''
            QPushButton[experimentStep="true"] {
                border: 2px solid #a5adb7; border-radius: 5px;
                padding: 7px 10px; text-align: left;
            }
            QPushButton[stepState="running"] { border: 2px solid #d39716; }
            QPushButton[stepState="saved"] { border: 2px solid #249447; }
            QPushButton[stepState="error"] { border: 2px solid #bd3d3d; }
        ''')
        self._setup_ui()
        self._save_timer = QTimer(self)
        self._save_timer.setInterval(200)
        self._save_timer.timeout.connect(self._check_saved_file)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addWidget(QLabel("Папка для сохранения", self))
        folder_row = QHBoxLayout()
        self.line_edit_folder = QLineEdit(self.settings.folder, self)
        self.button_folder = QPushButton("…", self)
        self.button_folder.setFixedWidth(32)
        self.button_folder.setToolTip("Выбрать папку")
        self.button_folder.clicked.connect(self._choose_folder)
        folder_row.addWidget(self.line_edit_folder)
        folder_row.addWidget(self.button_folder)
        layout.addLayout(folder_row)
        layout.addWidget(QLabel("Испытуемый", self))
        self.line_edit_subject = QLineEdit(self.settings.subject_id, self)
        self.line_edit_subject.setPlaceholderText("ID испытуемого")
        self.line_edit_subject.textChanged.connect(self._subject_changed)
        layout.addWidget(self.line_edit_subject)
        layout.addWidget(QLabel("Название файла", self))
        self.line_edit_filename = QLineEdit(self.settings.filename, self)
        layout.addWidget(self.line_edit_filename)
        self.line_edit_folder.textChanged.connect(self._folder_changed)
        self.line_edit_filename.textChanged.connect(self._filename_changed)
        self.button_recorder = QPushButton("Запустить recorder", self)
        self.button_recorder.clicked.connect(self._launch_recorder)
        layout.addWidget(self.button_recorder)
        self.button_nvx_record = QPushButton("Начать запись вручную", self)
        self.button_nvx_record.clicked.connect(self._toggle_manual_recording)
        layout.addWidget(self.button_nvx_record)
        layout.addSpacing(10)
        layout.addWidget(QLabel("Последовательность стимулов", self))
        self.step_buttons = {}
        for step in STEPS:
            key, caption, field, suffix, record = step
            button = QPushButton(caption, self)
            button.setProperty("experimentStep", True)
            button.setProperty("stepState", "idle")
            button.setToolTip(f"Скрипт: {field}\n" + ("С записью NVX" if record else "Без записи NVX"))
            button.clicked.connect(lambda checked=False, item=step: self._start_step(item))
            self.step_buttons[key] = button
            layout.addWidget(button)
        self.button_stop = QPushButton("Остановить стимул", self)
        self.button_stop.setEnabled(False)
        self.button_stop.clicked.connect(self._stop_script)
        layout.addWidget(self.button_stop)
        self.label_status = QLabel("Готово к запуску", self)
        self.label_status.setWordWrap(True)
        self.label_status.setMinimumHeight(48)
        layout.addWidget(self.label_status)
        layout.addWidget(QLabel("Зелёная рамка — файл записан", self))
        layout.addStretch()

    def _folder_changed(self, value):
        self.settings.folder = value
        for button in self.step_buttons.values():
            self._set_button_state(button, "idle")

    def _filename_changed(self, value):
        self.settings.filename = value

    def _subject_changed(self, value):
        self.settings.subject_id = value.strip()
        for button in self.step_buttons.values():
            self._set_button_state(button, "idle")

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Папка для сохранения файлов", str(self.app_settings.resolve_path(self.settings.folder)))
        if folder:
            self.line_edit_folder.setText(folder)

    @staticmethod
    def _set_button_state(button, state):
        button.setProperty("stepState", state)
        button.style().unpolish(button)
        button.style().polish(button)
        button.update()

    def _set_busy(self, busy):
        for button in self.step_buttons.values():
            button.setEnabled(not busy)
        self.line_edit_folder.setEnabled(not busy)
        self.line_edit_subject.setEnabled(not busy)
        self.line_edit_filename.setEnabled(not busy)
        self.button_folder.setEnabled(not busy)
        self.button_recorder.setEnabled(not busy)
        self.button_nvx_record.setEnabled(not busy or (self._record_on and self._process is None))
        self.button_stop.setEnabled(self._process is not None)
        self.busyChanged.emit(busy)

    def _folder(self):
        if not self.line_edit_folder.text().strip():
            raise ValueError("Выберите папку для сохранения файлов.")
        folder = self.app_settings.resolve_path(self.line_edit_folder.text().strip())
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def _next_filename(self, folder, suffix):
        subject = self.line_edit_subject.text().strip()
        if subject in ('.', '..') or any(char in '\\/:*?"<>|' or ord(char) < 32 for char in subject):
            raise ValueError("ID испытуемого содержит недопустимые символы для имени файла.")
        numbers = [int(match.group(1)) for path in folder.iterdir()
                   if path.is_file() and (match := FILE_PATTERN.fullmatch(path.name))]
        number = max([0, self._numbers.get(folder, 0), *numbers]) + 1
        subject_prefix = f"{subject}_" if subject else ""
        return number, folder / f"{number:02d}_{subject_prefix}{suffix}.hdf"

    def _launch_recorder(self):
        try:
            value = self.app_settings.recorder_bat_file.strip()
            if not value:
                raise ValueError("Укажите recorder_bat_file в settings/experiment.json.")
            bat_file = self.app_settings.resolve_path(value)
            if not bat_file.is_file():
                raise FileNotFoundError(f"Recorder bat-файл не найден: {bat_file}")
            subprocess.Popen(["cmd.exe", "/c", str(bat_file)], cwd=str(bat_file.parent),
                             creationflags=subprocess.CREATE_NO_WINDOW)
            self.label_status.setText("Recorder запущен. Дождитесь подключения к потоку NVX.")
        except (OSError, ValueError) as exc:
            self._show_error(str(exc))

    def _start_recording(self, path):
        if path.exists():
            raise FileExistsError(f"Файл уже существует: {path}")
        self._checking_recorder = True
        self.label_status.setText("Проверка доступности Recorder…")
        self._set_busy(True)
        try:
            available = self._service.isAvailable()
        finally:
            self._checking_recorder = False
            self._set_busy(False)
        if self._closing:
            raise RuntimeError("Запуск записи отменён: приложение закрывается.")
        if not available:
            raise RuntimeError("Recorder недоступен. Запустите recorder и дождитесь подключения. "
                               "Если он уже запущен, проверьте управляющий сервис Resonance.")
        self._service.sendParameter("fileName", str(path))
        self._service.sendTransition('start')
        self._record_path = path
        self._record_on = True
        self.button_nvx_record.setText("Закончить запись")

    def _stop_recording(self):
        if self._record_on:
            self._service.sendTransition('stop')
            self._record_on = False
            self.button_nvx_record.setText("Начать запись вручную")

    def _start_step(self, step):
        if self._process is not None or self._record_on or self._pending_save or self._checking_recorder:
            return
        key, caption, field, suffix, record = step
        try:
            script_value = getattr(self.settings, field).strip()
            if not script_value:
                raise ValueError(f"Укажите путь {field} в settings/experiment.json.")
            script = self.app_settings.resolve_path(script_value)
            if not script.is_file():
                raise FileNotFoundError(f"Скрипт не найден: {script}")
            folder = self._folder()
            number, path = self._next_filename(folder, suffix)
            executable = (str(self.app_settings.resolve_path(self.settings.python_executable))
                          if self.settings.python_executable else sys.executable)
            if not Path(executable).is_file():
                raise FileNotFoundError(f"Python не найден: {executable}")
            if record:
                self._start_recording(path)
        except (OSError, ValueError, RuntimeError) as exc:
            self._show_error(str(exc))
            return
        self.line_edit_filename.setText(path.name)
        self._active_step = step
        self._record_path = path
        self._cancelled = False
        self._output = ""
        self._set_button_state(self.step_buttons[key], "running")
        self.label_status.setText(f"Запуск: {caption}\n{path.name}")
        process = QProcess(self)
        self._process = process
        process.setWorkingDirectory(str(script.parent))
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("TITR_OUTPUT_FILE", str(path))
        environment.insert("TITR_OUTPUT_FOLDER", str(folder))
        environment.insert("TITR_STEP", key)
        environment.insert("TITR_FS", str(self.app_settings.Fs))
        process.setProcessEnvironment(environment)
        process.setProcessChannelMode(QProcess.MergedChannels)
        process.readyReadStandardOutput.connect(self._read_output)
        process.started.connect(lambda: self._script_started(folder, number, caption, record))
        process.errorOccurred.connect(self._process_error)
        process.finished.connect(self._script_finished)
        self._set_busy(True)
        process.start(executable, [str(script)])

    def _script_started(self, folder, number, caption, record):
        self._numbers[folder] = number
        self.label_status.setText(f"{'Идёт запись' if record else 'Запущен'}: {caption}\n{self._record_path.name}")

    def _read_output(self):
        if self._process is not None:
            self._output = (self._output + bytes(self._process.readAllStandardOutput()).decode(
                'utf-8', errors='replace'))[-16000:]

    def _process_error(self, error):
        if error == QProcess.FailedToStart:
            self._finish_process(False, f"Не удалось запустить Python: {self._process.errorString()}")

    def _script_finished(self, exit_code, exit_status):
        self._read_output()
        success = exit_code == 0 and exit_status == QProcess.NormalExit and not self._cancelled
        message = "Стимул остановлен" if self._cancelled else f"Скрипт завершился с ошибкой (код {exit_code}).\n{self._output[-2000:]}"
        self._finish_process(success, message)

    def _finish_process(self, success, error_message):
        process = self._process
        self._process = None
        if process is not None:
            process.deleteLater()
        try:
            self._stop_recording()
        except Exception as exc:
            # Do not unlock controls while the recorder may still be running.
            self._set_busy(True)
            self._show_error(f"Не удалось остановить запись: {exc}")
            return
        step = self._active_step
        self._active_step = None
        if step is None:
            return
        button = self.step_buttons[step[0]]
        if not success:
            self._set_button_state(button, "error")
            self.label_status.setText(error_message)
            self._set_busy(False)
            if not self._closing and not self._cancelled:
                self._show_error(error_message)
        elif step[4] or self._record_path.exists():
            self._wait_for_file(self._record_path, button)
        else:
            self._set_button_state(button, "idle")
            self.label_status.setText("Опросник завершён (без записи NVX)")
            self._set_busy(False)

    def _wait_for_file(self, path, button=None):
        self._pending_save = (path, button, time.monotonic() + 10)
        self.label_status.setText(f"Ожидание сохранения: {path.name}")
        self._set_busy(True)
        self._save_timer.start()
        self._check_saved_file()

    def _check_saved_file(self):
        if self._pending_save is None:
            return
        path, button, deadline = self._pending_save
        try:
            saved = path.is_file() and path.stat().st_size > 0
        except OSError:
            saved = False
        if saved or time.monotonic() >= deadline:
            self._save_timer.stop()
            self._pending_save = None
            if button is not None:
                self._set_button_state(button, "saved" if saved else "error")
                if saved:
                    button.setToolTip(f"Файл записан: {path}")
            self.label_status.setText(f"Файл записан: {path.name}" if saved else
                                      f"Файл не появился: {path.name}. Проверьте запись в Resonance.")
            self._set_busy(False)

    def _stop_script(self):
        process = self._process
        if process is not None:
            self._cancelled = True
            self.button_stop.setEnabled(False)
            process.terminate()
            QTimer.singleShot(1500, lambda: self._kill_if_running(process))

    def _kill_if_running(self, process):
        if self._process is process and process.state() != QProcess.NotRunning:
            process.kill()

    def _toggle_manual_recording(self):
        if self._checking_recorder:
            return
        try:
            if self._record_on:
                self._stop_recording()
                if self._active_step is not None:
                    button = self.step_buttons[self._active_step[0]]
                    self._active_step = None
                else:
                    button = None
                self._wait_for_file(self._record_path, button)
            else:
                folder = self._folder()
                name = self.line_edit_filename.text().strip()
                if (not name or name in ('.', '..') or
                        any(char in name for char in '\\/:*?"<>|') or Path(name).is_absolute()):
                    raise ValueError("Введите имя файла без пути к папке.")
                self._start_recording(folder / name)
                self.label_status.setText(f"Идёт запись: {name}")
                self._set_busy(True)
        except (OSError, ValueError, RuntimeError) as exc:
            self._show_error(str(exc))

    def _show_error(self, message):
        self.label_status.setText(message.splitlines()[0])
        self.label_status.setToolTip(message)
        QMessageBox.warning(self, "Запуск и запись", message)

    def shutdown(self):
        self._closing = True
        if self._process is not None:
            self._cancelled = True
            process = self._process
            process.terminate()
            if not process.waitForFinished(1500):
                process.kill()
                process.waitForFinished(1000)
        try:
            self._stop_recording()
        except Exception as exc:
            self._closing = False
            self._show_error(f"Не удалось остановить запись: {exc}")
            return False
        self._save_timer.stop()
        return True
