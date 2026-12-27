import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from platform_core.feishu import FeishuClient, FIELD_NUMBER, FIELD_TEXT


class FeishuFixture(BaseHTTPRequestHandler):
    calls = []
    batches = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0") or "0")) or b"{}")
        self.__class__.calls.append({"path": self.path, "body": body, "auth": self.headers.get("Authorization", "")})
        if self.path.endswith("/auth/v3/app_access_token/internal"):
            payload = {"code": 0, "app_access_token": "app-token", "expire": 3600}
        elif self.path.endswith("/auth/v3/tenant_access_token/internal"):
            payload = {"code": 0, "tenant_access_token": "tenant-token", "expire": 3600}
        elif self.path.endswith("/authen/v1/access_token"):
            payload = {"code": 0, "data": {"access_token": "user-token", "expires_in": 3600}}
        elif self.path.endswith("/bitable/v1/apps"):
            payload = {"code": 0, "data": {"app": {"app_token": "base-token", "url": "https://feishu.example/base/base-token"}}}
        elif self.path.endswith("/tables"):
            payload = {"code": 0, "data": {"table": {"table_id": "tbl_" + str(len([c for c in self.calls if c["path"].endswith("/tables")]))}}}
        elif self.path.endswith("/records/batch_create"):
            self.__class__.batches.append(body["records"])
            payload = {"code": 0, "data": {"records": body["records"]}}
        else:
            payload = {"code": 999, "msg": "unexpected path"}
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


class FeishuTests(unittest.TestCase):
    def setUp(self):
        FeishuFixture.calls = []
        FeishuFixture.batches = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FeishuFixture)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = FeishuClient(f"http://127.0.0.1:{self.server.server_port}")
        self.client.save_settings({"app_id": "cli_12345678", "app_secret": "secret-value"})

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_oauth_keeps_secret_out_of_status_and_uses_app_token(self):
        start = self.client.oauth_start("http://127.0.0.1:8765/api/feishu/oauth/callback")
        self.assertIn("/open-apis/authen/v1/authorize", start["auth_url"])
        status = self.client.oauth_finish("http://127.0.0.1/callback?code=abc&state=" + start["state"])
        self.assertTrue(status["authorized"])
        self.assertNotIn("secret-value", json.dumps(status, ensure_ascii=False))
        token_call = next(c for c in FeishuFixture.calls if c["path"].endswith("/authen/v1/access_token"))
        self.assertEqual(token_call["auth"], "Bearer app-token")

    def test_credentials_verify_keeps_secret_out_of_result(self):
        result = self.client.test_credentials()
        self.assertTrue(result["ok"])
        self.assertNotIn("secret-value", json.dumps(result, ensure_ascii=False))

    def test_refresh_token_session_can_be_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "feishu_session.json"
            first = FeishuClient(session_path=path)
            first.refresh_token = "refresh-token-only"
            first.refresh_token_expire = 9_999_999_999
            first._save_session()
            restored = FeishuClient(session_path=path)
            self.assertTrue(restored.status()["authorized"])
            self.assertNotIn("refresh-token-only", json.dumps(restored.status(), ensure_ascii=False))

    def test_export_creates_tables_and_batches_records_with_user_token(self):
        self.client.user_token = "user-token"
        self.client.user_token_expire = 9_999_999_999
        rows = [{"指标": "总靶点数", "数值": i, "说明": "fixture"} for i in range(501)]
        payload = {
            "name": "fixture-base",
            "summary": {"target_count": 1, "evidence_count": 2, "claim_count": 3, "numeric_record_count": 4, "drug_record_count": 5},
            "tables": [
                {"name": "首页看板", "fields": [{"name": "指标", "type": FIELD_TEXT}, {"name": "数值", "type": FIELD_NUMBER}, {"name": "说明", "type": FIELD_TEXT}], "records": rows},
                {"name": "靶点总表", "fields": [{"name": "靶点名称", "type": FIELD_TEXT}], "records": [{"靶点名称": "CLDN18.2"}]},
            ],
        }
        with patch("platform_core.feishu.build_bitable_payload", return_value=payload):
            result = self.client.export_targets()
        self.assertEqual(result["table_count"], 2)
        self.assertEqual(result["target_count"], 1)
        self.assertEqual([len(batch) for batch in FeishuFixture.batches], [500, 1, 1])
        create_app = next(c for c in FeishuFixture.calls if c["path"].endswith("/bitable/v1/apps"))
        self.assertEqual(create_app["auth"], "Bearer user-token")
        self.assertEqual(create_app["body"]["name"], "fixture-base")


if __name__ == "__main__":
    unittest.main()
