import unittest
from printgod.printers import PrinterInfo, build_lp_command, parse_lpoptions_l, parse_lpstat_pd

SAMPLE_LPSTAT = """printer HP_Printer is idle.  enabled since Thu 17 Dec 2026 08:46:18 PM EST
printer Konica_Minolta_bizhub_3320 is idle.  enabled since Sun 29 Nov 2026 12:37:32 AM EST
system default destination: Konica_Minolta_bizhub_3320
"""

SAMPLE_HP_OPTS = """PageSize/Media Size: 4x6 4x6.Borderless *Letter Letter.Borderless Custom.WIDTHxHEIGHT
cupsPrintQuality/cupsPrintQuality: Draft *Normal High
ColorModel/Output Mode: *RGB Gray DeviceRGB
Duplex/Duplex: *None DuplexNoTumble DuplexTumble
"""

SAMPLE_KM_OPTS = """PageSize/Media Size: A4 Legal *Letter Custom.WIDTHxHEIGHT
ColorModel/Output Mode: *Gray
Duplex/Duplex: *None DuplexNoTumble DuplexTumble
"""


class TestPrinters(unittest.TestCase):
    def test_parse_lpstat(self):
        rows = parse_lpstat_pd(SAMPLE_LPSTAT)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], ("HP_Printer", "idle", False))
        self.assertEqual(rows[1], ("Konica_Minolta_bizhub_3320", "idle", True))

    def test_parse_lpoptions_color_and_bw(self):
        hp = parse_lpoptions_l(SAMPLE_HP_OPTS, PrinterInfo(name="HP_Printer"))
        self.assertTrue(hp.supports_color)
        self.assertIn("Letter", hp.borderless_sizes)
        self.assertIn("4x6", hp.borderless_sizes)
        self.assertEqual(hp.default_paper, "Letter")
        self.assertNotIn("Custom.WIDTHxHEIGHT", hp.paper_sizes)
        self.assertEqual(hp.quality_modes, ["Draft", "Normal", "High"])
        self.assertEqual(hp.default_quality, "Normal")
        self.assertEqual(hp.quality_option_key, "cupsPrintQuality")

        km = parse_lpoptions_l(SAMPLE_KM_OPTS, PrinterInfo(name="Konica_Minolta_bizhub_3320"))
        self.assertFalse(km.supports_color)
        self.assertEqual(km.borderless_sizes, [])

    def test_build_lp_command(self):
        cmd = build_lp_command(
            "/tmp/test.pdf",
            {
                "printer": "HP_Printer",
                "title": "Pasta Recipe",
                "copies": 2,
                "paper_size": "Letter",
                "borderless": True,
                "duplex": "DuplexNoTumble",
                "color_mode": "Gray",
                "print_quality": "High",
                "quality_option_key": "cupsPrintQuality",
            },
        )
        self.assertEqual(cmd[0], "lp")
        self.assertIn("media=Letter.Borderless", cmd)
        self.assertIn("sides=two-sided-long-edge", cmd)
        self.assertIn("ColorModel=Gray", cmd)
        self.assertIn("cupsPrintQuality=High", cmd)
        self.assertIn("-n", cmd)
        self.assertIn("2", cmd)
        self.assertEqual(cmd[-1], "/tmp/test.pdf")

    def test_build_lp_command_ipp_quality_fallback(self):
        cmd = build_lp_command(
            "/tmp/test.pdf",
            {
                "printer": "Generic_Printer",
                "print_quality": "High",
                "quality_option_key": "print-quality",
                "grayscale": True,
            },
        )
        self.assertIn("print-quality=5", cmd)
        self.assertIn("print-color-mode=monochrome", cmd)


if __name__ == "__main__":
    unittest.main()
