"""
intelcore.armies
~~~~~~~~~~~~~~~~
Autonomous Specialized Armies for College Intelligence, Recruiters, Hackathons & Verification.
"""

from intelcore.armies.college_army import CollegeArmy
from intelcore.armies.hackathon_army import HackathonArmy
from intelcore.armies.job_army import JobArmy
from intelcore.armies.email_army import EmailArmy
from intelcore.armies.phone_army import PhoneArmy
from intelcore.armies.web_army import WebArmy
from intelcore.armies.osint_army import OsintArmy, OSINTArmy

__all__ = [
    "CollegeArmy",
    "HackathonArmy",
    "JobArmy",
    "EmailArmy",
    "PhoneArmy",
    "WebArmy",
    "OsintArmy",
    "OSINTArmy"
]
