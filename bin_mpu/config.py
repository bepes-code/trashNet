"""Runtime configuration — edit per deployment."""
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    # Paths
    model_path: Path = Path("models/classifier.tflite")
    db_path: Path = Path("data/samples.db")
    image_dir: Path = Path("data/images")

    # Camera
    camera_index: int = 0
    capture_width: int = 1280
    capture_height: int = 720
    capture_fps: int = 30
    # 5 frames at 200ms intervals as per spec
    burst_frames: int = 5
    burst_interval_s: float = 0.2

    # Inference
    # Labels must match model output order
    labels: list[str] = field(default_factory=lambda: ["glass", "paper", "carton"])
    confidence_threshold: float = 0.8

    # Labeling web UI
    http_port: int = 8080
    # Seconds to wait for a human label before giving up and returning to IDLE
    label_timeout_s: float = 120.0

    # Serial (MPU ↔ MCU)
    serial_port: str = "/dev/ttyUSB0"
    serial_baud: int = 115200
    serial_timeout_s: float = 2.0

    # MQTT
    mqtt_host: str = "bepes-server"
    mqtt_port: int = 1883
    mqtt_topic_events: str = "trashnet/events"
    mqtt_topic_commands: str = "trashnet/commands"

    # Upload
    server_url: str = "http://bepes-server:8000"
    upload_batch_size: int = 50

    # Which material this bin accepts (set at deploy time)
    bin_class: str = "paper"
