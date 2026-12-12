import os
import sys
import time

SWARM_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SWARM_DIR)

from multi_leadership_harvester_dec01 import run_multi_leadership_harvester
from smtp_verify_dec01_master import run_dec01_smtp_verifier
from map_unmapped_role_emails_dec01 import run_role_email_mapper
from fix_all_end_to_end_dec01 import run_end_to_end_fix
from enforce_zero_collisions_dec01 import enforce_gate4_invariants
from export_dec01_deliverables import build_dec01_deliverables
from audit_dec01_end_to_end import run_full_audit

if __name__ == "__main__":
    t0 = time.time()
    run_multi_leadership_harvester(batch_size=250, workers=70)
    run_dec01_smtp_verifier()
    run_role_email_mapper()
    run_end_to_end_fix()
    enforce_gate4_invariants()
    build_dec01_deliverables()
    run_full_audit()
    print(f"\n[✓✓✓] PHASE M3 -> M4 COMPLETED IN {(time.time()-t0)/60:.1f} MINUTES!")
