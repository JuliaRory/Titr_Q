from PyQt5.QtCore import Qt, QTimer, QObject, QThread, pyqtSignal
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QMainWindow, QWidget, QGridLayout, QPushButton, QLabel, QSpinBox, QDoubleSpinBox, QCheckBox, QVBoxLayout, QFrame


from utils.ui_helpers import (
    create_button, create_spin_box, create_check_box, create_combo_box, create_lineedit
)
from utils.layout_utils import create_hbox, create_vbox
from utils.logic_helpers import are_equal


class ScalePanel(QFrame):
    
    """ Панель с настройками отображения графика."""

    def __init__(self, settings, parent=None):
        super().__init__(parent)

        # self.setObjectName("settings_panel")    # для привязки стиля
        # self.setMinimumWidth(150)

        self.settings = settings
        self._setup_ui()
        self._setup_layout()

   
    def _setup_ui(self):

        s = self.settings.plot_settings
        self.spin_box_scale1 = create_spin_box(-20, 20, s.scale_factor1, parent=self)
        self.spin_box_scale2 = create_spin_box(-20, 20, s.scale_factor2, parent=self)
        self.spin_box_sampling_rate = create_spin_box(1, 1000000, self.settings.Fs, parent=self)
        self.spin_box_sampling_rate.setKeyboardTracking(False)
        self.spin_box_sampling_rate.setToolTip("Частота входного потока; должна совпадать с настройкой устройства.")

        self.spin_box_max_value = create_spin_box(-100, 100, s.ymax, parent=self)
        self.spin_box_min_value = create_spin_box(-100, 100, s.ymin, parent=self)
        self.spin_box_scale_offset = create_spin_box(-100, 100, s.scale_offset, parent=self)
        self.spin_box_time_range = create_spin_box(1, 20, int(s.time_range_ms//1000), parent=self)

        s = self.settings.processing_settings
        self.combobox_signal_type = create_combo_box(["EMG", "TKEO"], curr_item_idx=int(s.tkeo), parent=self)  # show tkeo or filtered emg
    
    def _setup_layout(self):
        
        layout = QVBoxLayout(self)
        layout.addLayout(create_hbox([QLabel("Масштаб 10^:"), self.spin_box_scale1, self.spin_box_scale2]))
        layout.addLayout(create_hbox([QLabel("Дискретизация:"), self.spin_box_sampling_rate, QLabel("Гц")]))
        layout.addLayout(create_hbox([QLabel("y offset:"), self.spin_box_scale_offset]))
        layout.addLayout(create_hbox([QLabel("ymin:"), self.spin_box_min_value, QLabel("ymax:"), self.spin_box_max_value]))
        layout.addLayout(create_hbox([QLabel("Time range:"), self.spin_box_time_range, QLabel("s")]))

        layout.addLayout(create_hbox([QLabel("Signal:"), self.combobox_signal_type]))

        layout.setContentsMargins(0, 0, 0, 0)  # убираем все внешние отступы
        layout.setSpacing(0)  # убираем промежутки между виджетами
        layout.addStretch()


