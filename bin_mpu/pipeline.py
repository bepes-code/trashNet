"""
Phase 1 capture pipeline.

Decision tree (per spec):
  conf >= threshold AND class == bin_class  → silent OK, log only
  conf >= threshold AND class != bin_class  → log "wrong bin"
  conf <  threshold                         → save image, set WAITING_LABEL
                                              iPad UI shows image + label buttons
"""
import logging
import threading
import time
from enum import Enum, auto

from .camera import Camera
from .classifier import Classifier
from .config import Config
from .sample_store import SampleStore
from .serial_protocol import MCULink

logger = logging.getLogger(__name__)


class BinState(Enum):
    IDLE = auto()
    CAPTURING = auto()
    WAITING_LABEL = auto()


class Pipeline:
    def __init__(self, cfg: Config) -> None:
        self._cfg = cfg
        self._camera = Camera(cfg)
        self._classifier = Classifier(cfg.model_path, cfg.labels)
        self._store = SampleStore(cfg.db_path, cfg.image_dir)
        self._mcu = MCULink(cfg)
        self._state = BinState.IDLE
        self._state_lock = threading.Lock()
        self._pending_item: dict | None = None
        self._label_timer: threading.Timer | None = None

    def start(self) -> None:
        self._camera.open()
        self._mcu.connect()
        self._mcu.on_event(self._handle_mcu_event)
        logger.info("Pipeline started, bin_class=%s, labeling UI on :%d", self._cfg.bin_class, self._cfg.http_port)

    def stop(self) -> None:
        self._camera.close()
        self._mcu.led_off()
        self._mcu.disconnect()
        self._store.close()
        if self._label_timer is not None:
            self._label_timer.cancel()

    def get_pending(self) -> dict | None:
        with self._state_lock:
            return dict(self._pending_item) if self._pending_item is not None else None

    def submit_label(self, sample_id: str, label: str) -> None:
        with self._state_lock:
            if self._state != BinState.WAITING_LABEL:
                logger.warning("submit_label called outside WAITING_LABEL state")
                return
            if self._pending_item is None or self._pending_item["id"] != sample_id:
                logger.warning("submit_label: id mismatch, ignoring")
                return
            if self._label_timer is not None:
                self._label_timer.cancel()
                self._label_timer = None
            self._pending_item = None
            self._state = BinState.IDLE
        self._store.relabel(sample_id, label, "user")
        logger.info("User labeled %s as '%s'", sample_id, label)

    def _handle_mcu_event(self, event: str) -> None:
        if event == "PIR_TRIG":
            with self._state_lock:
                if self._state != BinState.IDLE:
                    return
                self._state = BinState.CAPTURING
            threading.Thread(target=self._capture_cycle, daemon=True).start()

    def _capture_cycle(self) -> None:
        try:
            self._mcu.led_on()
            time.sleep(0.05)  # LEDs need ~50ms to reach full brightness

            frames = self._camera.capture_burst()
            pred = self._classifier.predict_burst(frames)
            logger.info("Prediction: label=%s conf=%.2f votes=%s", pred.label, pred.confidence, pred.votes)

            best_frame = frames[0]

            if pred.confidence >= self._cfg.confidence_threshold:
                if pred.label == self._cfg.bin_class:
                    logger.info("Correct bin")
                else:
                    logger.info("Wrong bin: item is '%s', this is '%s' bin", pred.label, self._cfg.bin_class)
                self._store.save(best_frame, pred.label, "model", pred.confidence)
                self._mcu.led_off()
                with self._state_lock:
                    self._state = BinState.IDLE

            else:
                self._mcu.led_off()
                sample_id = self._store.save(best_frame, pred.label, "model_uncertain", pred.confidence)
                image_path = str(self._cfg.image_dir / f"{sample_id}.jpg")
                with self._state_lock:
                    self._pending_item = {
                        "id": sample_id,
                        "image_path": image_path,
                        "model_guess": pred.label,
                        "confidence": pred.confidence,
                    }
                    self._state = BinState.WAITING_LABEL
                self._label_timer = threading.Timer(self._cfg.label_timeout_s, self._on_label_timeout)
                self._label_timer.start()
                logger.info("Low confidence (%.2f), awaiting human label at :%d", pred.confidence, self._cfg.http_port)

        except Exception:
            logger.exception("Capture cycle failed")
            self._mcu.led_off()
            with self._state_lock:
                self._state = BinState.IDLE

    def _on_label_timeout(self) -> None:
        with self._state_lock:
            if self._state == BinState.WAITING_LABEL:
                logger.warning("Label timeout after %.0fs, returning to IDLE", self._cfg.label_timeout_s)
                self._pending_item = None
                self._label_timer = None
                self._state = BinState.IDLE

    def run_forever(self) -> None:
        logger.info("Waiting for PIR trigger...")
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            logger.info("Shutting down")
        finally:
            self.stop()
