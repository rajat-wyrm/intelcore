"""
Unit tests for IntelCore Outreach Automation (`intelcore.outreach`).
Tests Microsoft Graph OAuth2 token refresh & sendMail dispatch, Outlook SMTP STARTTLS,
ZeroBounceGate deliverability filtering, SQLite zero-double-send ledger, and batch runner.
"""

import json
import os
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

from intelcore.outreach.campaign_runner import (
    OutreachCampaignRunner,
    OutreachLedger,
    ZeroBounceGate,
)
from intelcore.outreach.outlook_graph import OutlookGraphClient
from intelcore.outreach.smtp_dispatcher import OutlookSmtpClient


class TestOutreachAutomation(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_vault.db")
        self.token_path = os.path.join(self.tmpdir.name, "outlook_tokens.json")
        self.ledger = OutreachLedger(db_path=self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_zero_bounce_gate_filters_bounces_timeouts_and_catch_all(self):
        gate = ZeroBounceGate(allow_catch_all=False, live_verify_untagged=False)
        self.assertEqual(gate.is_deliverable("a@college.edu", "[hard: deliverable, soft: valid]")[0], True)
        self.assertEqual(gate.is_deliverable("b@college.edu", "[hard: undeliverable, soft: invalid]")[0], False)
        self.assertEqual(gate.is_deliverable("c@college.edu", "[mx: valid, soft: timeout]")[0], False)
        self.assertEqual(gate.is_deliverable("d@college.edu", "[hard: deliverable, soft: catch_all]")[0], False)

        gate_ca = ZeroBounceGate(allow_catch_all=True, live_verify_untagged=False)
        self.assertEqual(gate_ca.is_deliverable("d@college.edu", "[hard: deliverable, soft: catch_all]")[0], True)

    def test_ledger_prevents_double_send_and_honors_suppressions(self):
        self.assertFalse(self.ledger.is_sent("camp1", "tpo@abc.edu"))
        self.ledger.record_send("camp1", "tpo@abc.edu", "ABC College", "graph", "Hello", "SENT")
        self.assertTrue(self.ledger.is_sent("camp1", "tpo@abc.edu"))
        self.assertFalse(self.ledger.is_sent("camp2", "tpo@abc.edu"))

        self.ledger.add_suppression("optout.edu", reason="unsubscribe")
        self.assertTrue(self.ledger.is_suppressed("dean@optout.edu"))
        self.assertFalse(self.ledger.is_suppressed("dean@other.edu"))

    def test_outlook_graph_refresh_and_send_mocked(self):
        with open(self.token_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "access_token": "expired_tok",
                    "refresh_token": "valid_refresh",
                    "expires_at": int(time.time()) - 100,
                },
                f,
            )

        client = OutlookGraphClient(client_id="test-client-id", tenant_id="common", token_path=self.token_path)

        mock_refresh_resp = MagicMock(status_code=200)
        mock_refresh_resp.json.return_value = {"access_token": "fresh_access", "expires_in": 3600}

        mock_send_resp = MagicMock(status_code=202, text="")

        with patch("intelcore.outreach.outlook_graph.httpx.Client") as mock_cls:
            mock_http = mock_cls.return_value.__enter__.return_value
            mock_http.post.side_effect = [mock_refresh_resp, mock_send_resp]

            res = client.send_email("principal@example.edu", "Partnership", "Hello Principal")
            self.assertEqual(res["status"], "SENT")
            self.assertEqual(res["http_status"], 202)
            # Confirm second POST hit Graph /me/sendMail with refreshed Bearer token
            send_call = mock_http.post.call_args_list[1]
            self.assertTrue(send_call.args[0].endswith("/me/sendMail"))
            self.assertEqual(send_call.kwargs["headers"]["Authorization"], "Bearer fresh_access")

    def test_outlook_smtp_starttls_mocked(self):
        smtp = OutlookSmtpClient(
            host="smtp.office365.com",
            port=587,
            username="sender@example.com",
            password="app-password",
        )
        with patch("intelcore.outreach.smtp_dispatcher.smtplib.SMTP") as mock_smtp_cls:
            srv = mock_smtp_cls.return_value.__enter__.return_value
            res = smtp.send_email("tpo@college.edu", "Subject", "Body text")
            self.assertEqual(res["status"], "SENT")
            srv.starttls.assert_called_once()
            srv.login.assert_called_once_with("sender@example.com", "app-password")
            srv.send_message.assert_called_once()

    def test_campaign_runner_dry_run_and_live_send(self):
        xlsx_path = os.path.join(self.tmpdir.name, "leads.xlsx")
        df = pd.DataFrame([
            {
                "College_Name": "Alpha Institute",
                "Verified_Target_Courses": "BCA, B.A.",
                "Primary_Verified_Email": "admissions@alpha.edu",
                "Email_SMTP_Verification": "[hard: deliverable, soft: valid]",
                "Decision_Maker_Name": "Dr. A. Sharma",
            },
            {
                "College_Name": "Bounced College",
                "Verified_Target_Courses": "B.Tech",
                "Primary_Verified_Email": "dead@bounced.edu",
                "Email_SMTP_Verification": "[hard: undeliverable, soft: invalid]",
                "Decision_Maker_Name": "",
            },
            {
                "College_Name": "Suppressed College",
                "Verified_Target_Courses": "BBA",
                "Primary_Verified_Email": "stop@suppressed.edu",
                "Email_SMTP_Verification": "[hard: deliverable, soft: valid]",
                "Decision_Maker_Name": "",
            },
        ])
        df.to_excel(xlsx_path, sheet_name="Outreach", index=False)
        self.ledger.add_suppression("stop@suppressed.edu")

        mock_graph = MagicMock(spec=OutlookGraphClient)
        runner = OutreachCampaignRunner(
            provider="graph",
            ledger=self.ledger,
            gate=ZeroBounceGate(allow_catch_all=False, live_verify_untagged=False),
            graph_client=mock_graph,
        )

        # Dry run first
        dry = runner.send_batch(
            input_path=xlsx_path,
            sheet_name="Outreach",
            campaign_id="test_camp",
            subject_template="Collaboration with {College_Name}",
            body_template="{Recipient_Greeting}\nPrograms: {Verified_Target_Courses}",
            dry_run=True,
            delay_range=(0, 0),
        )
        self.assertEqual(dry["would_send"], 1)
        self.assertEqual(dry["skipped_bounced_or_unverified"], 1)
        self.assertEqual(dry["skipped_suppressed"], 1)
        mock_graph.send_email.assert_not_called()

        # Live run sends once
        live1 = runner.send_batch(
            input_path=xlsx_path,
            sheet_name="Outreach",
            campaign_id="test_camp",
            subject_template="Collaboration with {College_Name}",
            body_template="{Recipient_Greeting}\nPrograms: {Verified_Target_Courses}",
            dry_run=False,
            delay_range=(0, 0),
        )
        self.assertEqual(live1["sent"], 1)
        mock_graph.send_email.assert_called_once()

        # Re-running same campaign skips duplicate cleanly
        live2 = runner.send_batch(
            input_path=xlsx_path,
            sheet_name="Outreach",
            campaign_id="test_camp",
            subject_template="Collaboration with {College_Name}",
            body_template="{Recipient_Greeting}\nPrograms: {Verified_Target_Courses}",
            dry_run=False,
            delay_range=(0, 0),
        )
        self.assertEqual(live2["sent"], 0)
        self.assertEqual(live2["skipped_duplicate"], 1)


if __name__ == "__main__":
    unittest.main()
