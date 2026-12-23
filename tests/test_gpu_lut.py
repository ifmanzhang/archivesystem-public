from __future__ import annotations

from pathlib import Path
import unittest

import numpy as np
from PIL import Image

from backend.app.gpu_lut import apply_cube_lut_to_image
from tests.test_scanner_contract import temporary_directory


class GpuLutTests(unittest.TestCase):
    def test_cube_lut_can_be_applied_with_torch_sampler(self) -> None:
        with temporary_directory() as temp_dir:
            base = Path(temp_dir)
            source = base / "source.jpg"
            target = base / "target.jpg"
            cube = base / "invert.cube"
            Image.fromarray(np.array([[[0, 0, 0], [255, 255, 255]]], dtype=np.uint8), "RGB").save(source)
            cube.write_text(
                "\n".join(
                    [
                        "TITLE invert",
                        "LUT_3D_SIZE 2",
                        "1 1 1",
                        "0 1 1",
                        "1 0 1",
                        "0 0 1",
                        "1 1 0",
                        "0 1 0",
                        "1 0 0",
                        "0 0 0",
                    ]
                ),
                encoding="utf-8",
            )

            diagnostics = apply_cube_lut_to_image(source, target, cube, device="cpu", require_cuda=False, jpeg_quality=100)

            self.assertEqual("torch_cpu", diagnostics["lut"])
            self.assertFalse(diagnostics["gpu_lut"])
            with Image.open(target) as image:
                pixels = np.asarray(image.convert("RGB"))
            self.assertGreater(int(pixels[0, 0].mean()), 240)
            self.assertLess(int(pixels[0, 1].mean()), 15)


if __name__ == "__main__":
    unittest.main()
