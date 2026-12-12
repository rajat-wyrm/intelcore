"""
IntelCore Pipeline - Master Deliverables Exporter.
Generates multi-tab formatted Excel workbooks and segmented CSVs and syncs
outputs into the configured exports directory (`INTELCORE_EXPORTS_DIR`).
"""

import os
import shutil
import subprocess
from intelcore.config import DATA_DIR, EXPORTS_DIR, REPO_ROOT

SCRIPT_GENERATE_EXCEL = os.getenv(
    "INTELCORE_EXPORT_SCRIPT",
    os.path.join(REPO_ROOT, "swarm", "export_dec01_deliverables.py"),
)
DOWNLOADS_DIR = EXPORTS_DIR


class MasterExporter:
    @staticmethod
    def export_all() -> bool:
        """Executes workbook generator and syncs artifacts to EXPORTS_DIR."""
        if not os.path.exists(SCRIPT_GENERATE_EXCEL):
            return False

        proc = subprocess.run(["python3", SCRIPT_GENERATE_EXCEL], capture_output=True, text=True)
        if proc.returncode != 0:
            return False

        os.makedirs(DOWNLOADS_DIR, exist_ok=True)
        for fname in (
            "Final_Sorted_Master_College_Intelligence.xlsx",
            "Final_Sorted_Outreach_Ready_Contacts.csv",
            "Final_Sorted_Master_College_Intelligence.csv",
            "Final_Sorted_TPO_Placement_Officers.csv",
            "Final_Sorted_Senior_Institutional_Authorities.csv",
        ):
            src_f = os.path.join(DATA_DIR, fname)
            if os.path.exists(src_f):
                shutil.copy2(src_f, os.path.join(DOWNLOADS_DIR, fname))

        return True
