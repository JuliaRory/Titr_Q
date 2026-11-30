"""Integration checks with real Qt subprocesses and a simulated NVX service.

Run: venv/Scripts/python.exe -B -m unittest discover -s tests -v
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PyQt5.QtCore import QProcess, QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from settings.settings import Settings
from ui.main_window import MainWindow
from ui.online_graph import OnlineGraph
from ui.stimuli_control_panel import StimuliControlPanel, STEPS
from utils.dispatcher import CallDispatcher
from utils.resonance_control import ResonanceAppProxy

APP = QApplication.instance() or QApplication([])


class Recorder:
    def __init__(self):
        self.commands = []
        self.path = None
        self.write_file = True
        self.services = []
        self.events = []
        self.available = True

    def isAvailable(self):
        return self.available

    def getService(self, name):
        self.services.append(name)
        return self

    def sendParameter(self, param, value):
        self.events.append((param, value))
        if param == 'fileName':
            self.path = Path(value)

    def sendTransition(self, command, **kwargs):
        self.commands.append((command, kwargs))
        self.events.append((command, kwargs))
        if command == 'stop' and self.write_file and self.path:
            self.path.write_bytes(b'simulated recorded data')
            self.path = None


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='titr tests ')
        self.root = Path(self.temp.name)
        self.script = self.root / 'стимул с пробелами.py'
        self.script.write_text('''import json, os, time
from pathlib import Path
time.sleep(0.03)
output = Path(os.environ['TITR_OUTPUT_FILE'])
with (output.parent / 'launched.jsonl').open('a', encoding='utf-8') as log:
    log.write(json.dumps(dict(os.environ), ensure_ascii=False) + '\\n')
if os.environ['TITR_STEP'].startswith('survey'):
    output.write_bytes(b'survey saved by its script')
''', encoding='utf-8')
        self.config = self.root / 'experiment.json'
        self.config.write_text(json.dumps({
            'Fs': 1000,
            'stimuli_settings': {
                'folder': str(self.root / 'records'),
                'eyes_script': str(self.script),
                'fullamp_script': str(self.script),
                'ampreduction_script': str(self.script),
                'survey_script': str(self.script),
                'python_executable': sys.executable,
            },
        }), encoding='utf-8')
        self.settings = Settings.load(self.config)
        self.settings.activate_bat = False
        self.recorder = Recorder()
        self.panel = StimuliControlPanel(self.settings, self.recorder)
        self.messages = []
        self.warning_patch = patch('PyQt5.QtWidgets.QMessageBox.warning',
                                   side_effect=lambda *args: self.messages.append(args[2]))
        self.warning_patch.start()

    def tearDown(self):
        self.panel.shutdown()
        self.panel.deleteLater()
        APP.processEvents()
        self.warning_patch.stop()
        self.temp.cleanup()

    def wait_until(self, condition, timeout=8000):
        deadline = time.monotonic() + timeout / 1000
        while not condition() and time.monotonic() < deadline:
            APP.processEvents()
            QTest.qWait(10)
        self.assertTrue(condition(), self.panel.label_status.text())

    def run_step(self, key):
        self.panel.step_buttons[key].click()
        self.wait_until(lambda: self.panel._process is None and self.panel._pending_save is None)

    def test_all_steps_recording_numbering_and_script_environment(self):
        self.panel.line_edit_subject.setText('ID')
        self.assertEqual([step[1] for step in STEPS], [
            'откр-закр глаза', 'полная амплитуда', 'уменьшение 1', 'опросник 1',
            'уменьшение 2', 'уменьшение 3', 'уменьшение 4', 'уменьшение 5',
            'уменьшение 6', 'опросник 2'])
        for number, step in enumerate(STEPS, 1):
            self.run_step(step[0])
            self.assertEqual(self.panel.line_edit_filename.text(), f'{number:02d}_ID_{step[3]}.hdf')
            self.assertEqual(self.panel.step_buttons[step[0]].property('stepState'), 'saved')
        self.assertEqual([command for command, _ in self.recorder.commands], ['start', 'stop'] * 8)
        records = self.root / 'records'
        launches = [json.loads(line) for line in (records / 'launched.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual(len(launches), 10)
        self.assertEqual(launches[0]['TITR_FS'], '1000')
        self.assertEqual(launches[3]['TITR_STEP'], 'survey1')
        self.assertEqual(Path(launches[0]['TITR_OUTPUT_FOLDER']), records)
        self.assertEqual(Path(launches[0]['TITR_OUTPUT_FILE']), records / '01_ID_op_cl_eyes.hdf')
        self.assertFalse(self.messages)

    def test_subject_id_numbering_with_old_and_new_files(self):
        records = self.root / 'records'
        records.mkdir()
        for name in ('03_op_cl_eyes.hdf', '09_other_ID_ampreduction.hdf', '07_ID_survey.hdf'):
            (records / name).write_bytes(b'existing')
        self.panel.line_edit_subject.setText('  Испытуемый_01  ')
        self.run_step('eyes')
        self.assertTrue((records / '10_Испытуемый_01_op_cl_eyes.hdf').is_file())
        self.panel.line_edit_subject.setText('02AB')
        self.assertEqual(self.panel.step_buttons['eyes'].property('stepState'), 'idle')
        self.run_step('fullamp')
        self.assertTrue((records / '11_02AB_fullamp.hdf').is_file())

    def test_invalid_subject_id_does_not_start_recording(self):
        for subject in ('../ID', 'ID\\part', 'ID:part', 'ID*', 'ID\npart'):
            with self.subTest(subject=subject):
                self.panel.line_edit_subject.setText(subject)
                self.panel.step_buttons['eyes'].click()
                self.assertFalse(self.panel._record_on)
                self.assertIsNone(self.panel._process)
        self.assertEqual(self.recorder.commands, [])
        self.assertEqual(len(self.messages), 5)

    def test_recorder_protocol_and_service(self):
        self.run_step('eyes')
        path = self.root / 'records' / '01_op_cl_eyes.hdf'
        self.assertEqual(self.recorder.services, ['Recorder'])
        self.assertEqual(self.recorder.events, [
            ('fileName', str(path)), ('start', {}), ('stop', {})])

    def test_launch_recorder_from_its_directory(self):
        bat_file = self.root / 'recorder с пробелами.bat'
        bat_file.write_text('@echo off\n', encoding='utf-8')
        self.settings.recorder_bat_file = str(bat_file)
        with patch('ui.stimuli_control_panel.subprocess.Popen') as launch:
            self.panel.button_recorder.click()
        self.assertEqual(launch.call_args.args[0], ['cmd.exe', '/c', str(bat_file)])
        self.assertEqual(launch.call_args.kwargs['cwd'], str(self.root))
        self.assertEqual(self.recorder.commands, [])

    def test_recorder_commands_in_qml_messages(self):
        messages = []
        def send(value):
            message = json.loads(value)
            if message['type'] == 'check':
                QTimer.singleShot(0, lambda: proxy.receive_status(json.dumps({
                    'type': 'service_status', 'service': message['service'],
                    'request_id': message['request_id'], 'available': True})))
            else:
                messages.append(message)
        proxy = ResonanceAppProxy(send)
        self.panel._service = proxy.getService('Recorder')
        path = self.root / 'record.hdf'
        self.panel._start_recording(path)
        self.panel._stop_recording()
        self.assertEqual(messages[0], {
            'service': 'Recorder', 'type': 'parameter', 'param': 'fileName', 'value': str(path)})
        self.assertEqual([item['command'] for item in messages[1:]], ['start', 'stop'])
        self.assertTrue(all(item['service'] == 'Recorder' for item in messages))

    def test_unavailable_recorder_blocks_manual_and_stimulus_recording(self):
        self.recorder.available = False
        self.panel.button_nvx_record.click()
        self.panel.step_buttons['eyes'].click()
        self.assertEqual(self.recorder.events, [])
        self.assertFalse(self.panel._record_on)
        self.assertIsNone(self.panel._process)
        self.assertFalse((self.root / 'records/launched.jsonl').exists())
        self.assertEqual(len(self.messages), 2)
        self.recorder.available = True
        self.run_step('eyes')
        self.assertEqual(self.panel.step_buttons['eyes'].property('stepState'), 'saved')

    def test_survey_runs_without_recorder(self):
        self.recorder.available = False
        self.run_step('survey1')
        self.assertEqual(self.recorder.events, [])
        self.assertEqual(self.panel.step_buttons['survey1'].property('stepState'), 'saved')

    def test_recorder_stopping_does_not_require_availability(self):
        self.panel.button_nvx_record.click()
        self.recorder.available = False
        self.panel.button_nvx_record.click()
        self.assertFalse(self.panel._record_on)
        self.assertEqual([command for command, _ in self.recorder.commands], ['start', 'stop'])

    def test_recorder_settings_load_and_survive_runtime_save(self):
        values = json.loads(self.config.read_text(encoding='utf-8'))
        values.update(recorder_service_name='CustomRecorder', recorder_bat_file='recorder.bat',
                      bat_file='control.bat', activate_bat=False)
        self.config.write_text(json.dumps(values), encoding='utf-8')
        settings = Settings.load(self.config)
        settings.save_runtime()
        loaded = Settings.load(self.config)
        self.assertEqual(loaded.recorder_service_name, 'CustomRecorder')
        self.assertEqual(loaded.resolve_path(loaded.recorder_bat_file), self.root / 'recorder.bat')
        self.assertEqual(loaded.bat_file, 'control.bat')
        self.assertFalse(loaded.activate_bat)

    def test_missing_recorder_batch_reports_error(self):
        self.settings.recorder_bat_file = str(self.root / 'missing.bat')
        with patch('ui.stimuli_control_panel.subprocess.Popen') as launch:
            self.panel.button_recorder.click()
        launch.assert_not_called()
        self.assertTrue(self.messages)

    def test_existing_files_and_gaps_use_largest_global_number(self):
        records = self.root / 'records'
        records.mkdir()
        for name in ('01_op_cl_eyes.hdf', '09_ampreduction.hdf', '07_survey.hdf', '999_unrelated.hdf'):
            (records / name).write_bytes(b'existing')
        (records / '88_fullamp.hdf').mkdir()
        self.run_step('fullamp')
        self.assertEqual(self.panel.line_edit_filename.text(), '10_fullamp.hdf')
        self.assertEqual((records / '09_ampreduction.hdf').read_bytes(), b'existing')

    def test_no_recorder_file_does_not_turn_green(self):
        self.recorder.write_file = False
        self.panel.step_buttons['eyes'].click()
        self.wait_until(lambda: self.panel._pending_save is not None)
        path, button, _ = self.panel._pending_save
        self.assertNotEqual(button.property('stepState'), 'saved')
        self.panel._pending_save = (path, button, 0)
        self.panel._check_saved_file()
        self.assertEqual(button.property('stepState'), 'error')

    def test_survey_without_output_does_not_start_nvx_or_mark_saved(self):
        self.script.write_text('pass\n', encoding='utf-8')
        self.run_step('survey1')
        self.run_step('survey2')
        self.assertEqual(self.recorder.commands, [])
        self.assertEqual(self.panel.line_edit_filename.text(), '02_survey.hdf')
        self.assertEqual(self.panel.step_buttons['survey2'].property('stepState'), 'idle')

    def test_missing_script_does_not_start_recording(self):
        self.settings.stimuli_settings.eyes_script = str(self.root / 'missing.py')
        self.panel.step_buttons['eyes'].click()
        self.assertFalse(self.panel._record_on)
        self.assertEqual(self.recorder.commands, [])
        self.assertTrue(self.messages)

    def test_script_crash_stops_recording_without_success_indicator(self):
        self.script.write_text('raise RuntimeError("test failure")\n', encoding='utf-8')
        self.run_step('eyes')
        self.assertEqual([command for command, _ in self.recorder.commands], ['start', 'stop'])
        self.assertEqual(self.panel.step_buttons['eyes'].property('stepState'), 'error')
        self.assertFalse(self.panel._record_on)
        self.assertTrue(self.messages)

    def test_failed_python_launch_stops_recording(self):
        invalid_program = self.root / 'not-python.exe'
        invalid_program.write_text('invalid program', encoding='utf-8')
        self.settings.stimuli_settings.python_executable = str(invalid_program)
        self.run_step('eyes')
        self.assertEqual([command for command, _ in self.recorder.commands], ['start', 'stop'])
        self.assertFalse(self.panel._record_on)
        self.assertEqual(self.panel.step_buttons['eyes'].property('stepState'), 'error')

    def test_cancellation_and_concurrent_launch_protection(self):
        self.script.write_text('import time\ntime.sleep(30)\n', encoding='utf-8')
        self.panel.step_buttons['eyes'].click()
        self.wait_until(lambda: self.panel._process.state() == QProcess.Running)
        self.panel.step_buttons['fullamp'].click()
        self.assertEqual(len(self.recorder.commands), 1)
        self.assertFalse(self.panel.line_edit_folder.isEnabled())
        self.assertFalse(self.panel.line_edit_subject.isEnabled())
        self.panel.button_stop.click()
        self.wait_until(lambda: self.panel._process is None)
        self.assertEqual([command for command, _ in self.recorder.commands], ['start', 'stop'])
        self.assertEqual(self.panel.step_buttons['eyes'].property('stepState'), 'error')
        self.assertTrue(self.panel.step_buttons['fullamp'].isEnabled())

    def test_manual_filename_and_overwrite_protection(self):
        self.panel.line_edit_filename.setText('manual.hdf')
        self.panel.button_nvx_record.click()
        self.assertTrue(self.panel._record_on)
        self.assertFalse(self.panel.step_buttons['eyes'].isEnabled())
        self.panel.button_nvx_record.click()
        self.assertFalse(self.panel._record_on)
        self.assertTrue((self.root / 'records/manual.hdf').exists())
        count = len(self.recorder.commands)
        self.panel.button_nvx_record.click()
        self.assertEqual(len(self.recorder.commands), count)
        self.assertTrue(self.messages)

    def test_folder_selection_resets_success_and_numbering(self):
        self.run_step('eyes')
        other = self.root / 'другая папка'
        with patch('PyQt5.QtWidgets.QFileDialog.getExistingDirectory', return_value=str(other)):
            self.panel.button_folder.click()
        self.assertEqual(self.settings.stimuli_settings.folder, str(other))
        self.assertEqual(self.panel.step_buttons['eyes'].property('stepState'), 'idle')
        self.run_step('fullamp')
        self.assertTrue((other / '01_fullamp.hdf').exists())

    def test_two_graphs_and_sampling_rate_rebuild_buffers_and_filters(self):
        window = MainWindow(CallDispatcher(), CallDispatcher(), self.recorder, self.settings)
        try:
            self.assertEqual(len(window.findChildren(OnlineGraph)), 2)
            self.assertEqual(window._figure_panel1._get_scale_factor(), 1e-6)
            self.assertEqual(window._figure_panel2._get_scale_factor(), 1e-8)
            window._scale_panel.spin_box_sampling_rate.setValue(2000)
            processor = window._data_processor
            self.assertEqual(self.settings.Fs, 2000)
            self.assertEqual(processor.emg.maxlen, 8000)
            self.assertEqual(processor._coef, 0.5)
            processor.add_pack(np.random.default_rng(42).normal(size=(64, 66)), 1.0)
            self.assertEqual(processor.ts[-1] - processor.ts[-2], 0.5)
            self.assertEqual(len(window._figure_panel2.line.yData), 8000)
            window._scale_panel.spin_box_sampling_rate.setValue(100)
            self.assertEqual(self.settings.Fs, 2000)
            window._scale_panel.spin_box_time_range.setValue(2)
            self.assertEqual(processor.emg.maxlen, 4000)
            window._filter_panel.check_box_notch.setChecked(False)
            window._filter_panel.check_box_lowpass.setChecked(False)
            window._filter_panel.check_box_highpass.setChecked(False)
            window._scale_panel.spin_box_sampling_rate.setValue(50)
            self.assertEqual(self.settings.Fs, 50)
        finally:
            window.close()
        self.assertEqual(Settings.load(self.config).Fs, 50)

    def test_runtime_settings_preserve_script_paths(self):
        self.settings.Fs = 2000
        self.panel.line_edit_subject.setText('03AB')
        self.settings.stimuli_settings.folder = str(self.root / 'changed')
        self.settings.save_runtime()
        loaded = Settings.load(self.config)
        self.assertEqual(loaded.Fs, 2000)
        self.assertEqual(loaded.stimuli_settings.subject_id, '03AB')
        self.assertEqual(loaded.stimuli_settings.eyes_script, str(self.script))
        self.assertEqual(loaded.stimuli_settings.folder, str(self.root / 'changed'))


if __name__ == '__main__':
    unittest.main()
