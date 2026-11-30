from dataclasses import asdict, dataclass, field
from typing import List
import json
from pathlib import Path

CONFIG_PATH = Path(__file__).with_name("experiment.json")

@dataclass
class StimuliSettings:
    volume: int = 80
    monitor: int = 2
    record: bool = False
    cross_figure: str = "cross_image_white_photomark_left.png"
    background_figure: str = "background_white_photomark_left.png"
    triplet_video: str = "PS__animatedTriplet_750_L.mkv"
    single_video: str = "PS__animatedSingle_750_L.mkv"
    SRT_video: str = "PS__SRT.mkv" 
    stimuli: List[str] = field(default_factory=lambda: ["Триплеты", "Одиночные", "SRT"])
    stimuli_curr: int = 0
    stimuli_n: int = 10
    stimuli_inf: bool = True
    cross_ms: int = 2000
    show_feedback: int = 500
    feedback_ms: int = 3000
    feedback_mode: List[str] = field(default_factory=lambda: ["После каждой попытки", "После N попыток", "При превышении", "Без обратной связи"])
    feedback_mode_curr: int = 0
    delay_limit: List[int] = field(default_factory=lambda: [90, 90, 90])
    feedback_n: int = 2
    feedback_w: int = 460
    feedback_h: int = 460
    filename: str = r"test.hdf"
    folder: str = r"R:\projects_TITR_Q\data\exp"
    subject_id: str = ""
    stimuli_bat: str = r"R:\projects_TITR_Q\stimuli.bat"
    eyes_script: str = ""
    fullamp_script: str = ""
    ampreduction_script: str = ""
    survey_script: str = ""
    python_executable: str = ""

@dataclass
class PlotSettings:
    ymax: int = 10
    ymin: int = 0
    scale_offset: int = 0
    scale_factor1: int = -6
    scale_factor2: int = -8
    time_range_ms: int = 4000  # ms    

@dataclass
class ProcessingSettings:
    notch_fr: int = 50
    notch_width: int = 1
    butter_order: int = 4
    freq_low: int = 5
    freq_high: int = 90

    do_lowpass: bool = True
    do_highpass: bool = True
    do_butter: bool = True
    do_notch: bool = True
    
    tkeo: bool = True
    extra_samples: int = 500

@dataclass
class DetectionSettings:
    bit: int = 0
    window_ms:  List[int] = field(default_factory=lambda: [-375, 375])
    threshold: int = 4
    threshold_mv: float = 0.5
    thr_adaptive: bool = False
    baseline_ms: int = 250
    n_sd: int = 15


@dataclass
class Settings:
    data_source: str = "nvx136"  # "SPEED"
    recorder_service_name: str = "Recorder"
    recorder_bat_file: str = "../drivers/recorder_nvx.bat"
    emg_channels_monopolar: List[int] = field(default_factory=lambda: [64, 65])
    emg_channels_bipolar: List[int] = field(default_factory=lambda: [0])

    Fs: int = 1000  # Hz
    
    detection_settings: DetectionSettings = field(default_factory=DetectionSettings)
    plot_settings: PlotSettings = field(default_factory=PlotSettings)
    processing_settings: ProcessingSettings = field(default_factory=ProcessingSettings)
    stimuli_settings: StimuliSettings = field(default_factory=StimuliSettings)

    activate_bat: bool = True
    bat_file: str = "../drivers/control.bat"

    @classmethod
    def load(cls, path=CONFIG_PATH):
        settings = cls()
        settings._config_path = Path(path).resolve()
        if settings._config_path.exists():
            values = json.loads(settings._config_path.read_text(encoding="utf-8-sig"))
            settings.Fs = int(values.get("Fs", settings.Fs))
            for key in ("recorder_service_name", "recorder_bat_file", "bat_file", "activate_bat"):
                setattr(settings, key, values.get(key, getattr(settings, key)))
            for section in ("stimuli_settings", "processing_settings"):
                target = getattr(settings, section)
                for key, value in values.get(section, {}).items():
                    if key in target.__dataclass_fields__:
                        setattr(target, key, value)
        settings.validate_filters()
        return settings

    def validate_filters(self):
        s = self.processing_settings
        nyquist = self.Fs / 2
        if self.Fs < 1:
            raise ValueError("Частота дискретизации должна быть положительной.")
        if s.do_notch and not 0 < s.notch_fr < nyquist:
            raise ValueError("Частота notch должна быть меньше половины частоты дискретизации.")
        if s.do_highpass and not 0 < s.freq_low < nyquist:
            raise ValueError("Нижняя частота фильтра должна быть между 0 и Fs/2.")
        if s.do_lowpass and not 0 < s.freq_high < nyquist:
            raise ValueError("Верхняя частота фильтра должна быть между 0 и Fs/2.")
        if s.do_lowpass and s.do_highpass and s.freq_low >= s.freq_high:
            raise ValueError("Нижняя частота фильтра должна быть меньше верхней.")

    def resolve_path(self, value):
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = getattr(self, "_config_path", CONFIG_PATH).parent / path
        return path.resolve()

    def save_runtime(self):
        """Keep script paths and other hand-edited settings intact."""
        path = getattr(self, "_config_path", CONFIG_PATH)
        values = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
        values["Fs"] = self.Fs
        values["processing_settings"] = asdict(self.processing_settings)
        stimuli = values.setdefault("stimuli_settings", {})
        stimuli.update(folder=self.stimuli_settings.folder,
                       subject_id=self.stimuli_settings.subject_id,
                       filename=self.stimuli_settings.filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(values, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
