from PyQt5.QtWidgets import QMessageBox


class SettingsHandler:
    """Apply window controls to processing and the two live graphs."""

    def __init__(self, settings, data_processor, plot_updater, ui):
        self.settings = settings
        self.data_processor = data_processor
        self.plot_updater = plot_updater
        self.ui = ui
        self._scale_panel = ui._scale_panel
        self._filter_panel = ui._filter_panel
        self._peak_panel = ui._peak_panel
        self._graphs = (ui._figure_panel1, ui._figure_panel2)
        self._stimuli_panel = ui._stimuli_panel
        self._setup_connections()
        self._update_thr()

    def _setup_connections(self):
        s = self._scale_panel
        s.spin_box_scale1.valueChanged.connect(lambda value: self._update_scale(1, value))
        s.spin_box_scale2.valueChanged.connect(lambda value: self._update_scale(2, value))
        s.spin_box_sampling_rate.valueChanged.connect(self._update_sampling_rate)
        s.spin_box_max_value.valueChanged.connect(lambda value: self._update_range("ymax", value))
        s.spin_box_min_value.valueChanged.connect(lambda value: self._update_range("ymin", value))
        s.spin_box_scale_offset.valueChanged.connect(lambda value: self._update_range("scale_offset", value))
        s.spin_box_time_range.valueChanged.connect(self._update_timerange)
        s.combobox_signal_type.currentIndexChanged.connect(self._update_tkeo)
        f = self._filter_panel
        f.spin_box_lower_freq.valueChanged.connect(lambda value: self._update_filter("freq_low", value))
        f.spin_box_upper_freq.valueChanged.connect(lambda value: self._update_filter("freq_high", value))
        f.check_box_notch.toggled.connect(lambda value: self._update_filter("do_notch", value))
        f.check_box_lowpass.toggled.connect(lambda value: self._update_filter("do_lowpass", value))
        f.check_box_highpass.toggled.connect(lambda value: self._update_filter("do_highpass", value))
        self._peak_panel.spin_box_threshold_curr.valueChanged.connect(self._update_threshold)
        self._peak_panel.spin_box_window_from.valueChanged.connect(
            lambda value: self.settings.detection_settings.window_ms.__setitem__(0, value))
        self._peak_panel.spin_box_window_until.valueChanged.connect(
            lambda value: self.settings.detection_settings.window_ms.__setitem__(1, value))
        self._stimuli_panel.busyChanged.connect(self._set_busy)

    def _set_busy(self, busy):
        self._scale_panel.spin_box_sampling_rate.setEnabled(not busy)

    def _update_scale(self, number, value):
        setattr(self.settings.plot_settings, f"scale_factor{number}", value)
        graph = self._graphs[number - 1]
        graph.update_yrange()
        graph.set_graph_title()
        if number == 2:
            self._update_thr()

    def _update_range(self, name, value):
        setattr(self.settings.plot_settings, name, value)
        for graph in self._graphs:
            graph.update_yrange()

    def _update_threshold(self, value):
        self.settings.detection_settings.threshold = value
        self._update_thr()

    def _update_thr(self):
        factor = self.settings.plot_settings.scale_factor2
        self._peak_panel.label_units.setText(f"× 10<sup>{factor}</sup>")
        self.plot_updater.change_thr_line(self.settings.detection_settings.threshold * 10 ** factor)

    def _update_timerange(self, value):
        self.settings.plot_settings.time_range_ms = value * 1000
        self.data_processor.reset_timebase()

    def _update_tkeo(self, index):
        self.settings.processing_settings.tkeo = bool(index)
        for graph in self._graphs:
            graph.set_graph_title()

    def _update_sampling_rate(self, value):
        previous = self.settings.Fs
        self.settings.Fs = value
        try:
            self.settings.validate_filters()
        except ValueError as exc:
            self.settings.Fs = previous
            control = self._scale_panel.spin_box_sampling_rate
            control.blockSignals(True)
            control.setValue(previous)
            control.blockSignals(False)
            QMessageBox.warning(self.ui, "Частота дискретизации", str(exc))
            return
        self.data_processor.reset_timebase()

    def _update_filter(self, name, value):
        s = self.settings.processing_settings
        previous = getattr(s, name)
        setattr(s, name, value)
        try:
            self.settings.validate_filters()
        except ValueError as exc:
            setattr(s, name, previous)
            controls = {
                "freq_low": self._filter_panel.spin_box_lower_freq,
                "freq_high": self._filter_panel.spin_box_upper_freq,
                "do_notch": self._filter_panel.check_box_notch,
                "do_lowpass": self._filter_panel.check_box_lowpass,
                "do_highpass": self._filter_panel.check_box_highpass,
            }
            control = controls[name]
            control.blockSignals(True)
            if name.startswith("do_"):
                control.setChecked(previous)
            else:
                control.setValue(previous)
            control.blockSignals(False)
            QMessageBox.warning(self.ui, "Параметры фильтров", str(exc))
            return
        self.data_processor.create_filters()
