from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QGroupBox, QMessageBox

import subprocess

from settings.settings import Settings
from settings.settings_handler import SettingsHandler
from logic.sources.stream import StreamSource
from logic.data_processor import DataProcessor
from logic.plot_updater import PlotUpdater
from ui.online_graph import OnlineGraph
from ui.scale_panel import ScalePanel
from ui.filter_panel import FilterPanel
from ui.peak_panel import PeakDetectionPanel
from ui.stimuli_control_panel import StimuliControlPanel


class MainWindow(QWidget):
    def __init__(self, input_data_stream, input_message_stream, resonance, settings=None):
        super().__init__()
        self.setWindowTitle("Quasi-titration")
        self._resonance = resonance
        self.settings = settings if settings is not None else Settings.load()
        self._input_stream = StreamSource(input_data_stream, input_message_stream)
        self._data_processor = DataProcessor(self.settings)
        if self.settings.activate_bat:
            try:
                bat_file = self.settings.resolve_path(self.settings.bat_file)
                subprocess.Popen(["cmd.exe", "/c", str(bat_file)], cwd=str(bat_file.parent),
                                 creationflags=subprocess.CREATE_NO_WINDOW)
            except OSError as exc:
                print(f"RESONANCE CONTROL HAS NOT BEEN ACTIVATED: {exc}")

        self._scale_panel = ScalePanel(self.settings, parent=self)
        self._filter_panel = FilterPanel(self.settings, parent=self)
        self._peak_panel = PeakDetectionPanel(self.settings, parent=self)
        self._figure_panel1 = OnlineGraph(1, self.settings, self._data_processor, self)
        self._figure_panel2 = OnlineGraph(2, self.settings, self._data_processor, self)
        self._stimuli_panel = StimuliControlPanel(self.settings, resonance, parent=self)
        self._setup_layout()
        self._plot_updater1 = PlotUpdater(self._figure_panel1, self.settings)
        self._plot_updater2 = PlotUpdater(self._figure_panel2, self.settings)
        self._settings_handler = SettingsHandler(
            self.settings, self._data_processor, self._plot_updater2, ui=self)
        self._input_stream.dataReady.connect(self._data_processor.add_pack)
        for updater in (self._plot_updater1, self._plot_updater2):
            self._data_processor.newDataProcessed.connect(updater.plot_pack)
            self._data_processor.triggerIdx.connect(updater.plot_trigger)
            self._data_processor.peakIdx.connect(updater.plot_peak)
        self.resize(1280, 780)

    def _setup_layout(self):
        layout = QHBoxLayout(self)
        settings_layout = QVBoxLayout()
        for title, panel in (("Отображение и дискретизация", self._scale_panel),
                             ("Фильтры", self._filter_panel),
                             ("Детекция", self._peak_panel)):
            group = QGroupBox(title, self)
            group_layout = QVBoxLayout(group)
            group_layout.addWidget(panel)
            settings_layout.addWidget(group)
        settings_layout.addStretch()
        settings_widget = QWidget(self)
        settings_widget.setLayout(settings_layout)
        settings_widget.setMaximumWidth(320)
        layout.addWidget(settings_widget)
        graphs = QVBoxLayout()
        graphs.addWidget(self._figure_panel1, 1)
        graphs.addWidget(self._figure_panel2, 1)
        layout.addLayout(graphs, 1)
        layout.addWidget(self._stimuli_panel, 0, Qt.AlignTop)

    def closeEvent(self, event):
        if not self._stimuli_panel.shutdown():
            event.ignore()
            return
        try:
            self.settings.save_runtime()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Настройки не сохранены", str(exc))
        self._data_processor.logger.close()
        if self.settings.activate_bat:
            self._resonance.getService("Resonance-control").sendTransition('!terminate')
        event.accept()
