"""Entry point — run with: python -m bin_mpu.main --bin-class paper"""
import argparse
import logging
import sys
import threading
from pathlib import Path

import uvicorn

from .config import Config
from .labeling_server import create_app
from .pipeline import Pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="TrashNet bin MPU daemon")
    parser.add_argument(
        "--bin-class",
        choices=["paper", "carton", "glass"],
        required=True,
        help="Material this bin accepts",
    )
    parser.add_argument("--model", type=Path, default=Path("models/classifier.tflite"))
    parser.add_argument("--serial-port", default="/dev/ttyUSB0")
    parser.add_argument("--camera-index", type=int, default=0)
    parser.add_argument("--http-port", type=int, default=8080)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()

    logging.basicConfig(
        level=args.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )

    cfg = Config(
        bin_class=args.bin_class,
        model_path=args.model,
        serial_port=args.serial_port,
        camera_index=args.camera_index,
        http_port=args.http_port,
    )

    pipeline = Pipeline(cfg)
    pipeline.start()

    app = create_app(pipeline.get_pending, pipeline.submit_label, cfg.labels)
    server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=cfg.http_port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()

    pipeline.run_forever()


if __name__ == "__main__":
    main()
