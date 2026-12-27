# -*- coding: utf-8 -*-
"""飞书多维表格导出：OAuth 授权、Base 创建与全库靶点数据写入。"""
import json
import os
import re
import secrets
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request

from rag.pipeline import generate_card
from rag.store import EvidenceStore, load_meta
from .governance import network_open as urlopen


FIELD_TEXT = 1
FIELD_NUMBER = 2


def _clip(value, limit=1800):
    text = "" if value is None else str(value)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


class FeishuClient:
    def __init__(self, base_url="https://open.feishu.cn", session_path=None):
        self.base_url = base_url.rstrip("/")
        self.session_path = session_path
        self.app_id = ""
        self.app_secret = ""
        self.folder_token = ""
        self.oauth_state = ""
        self.redirect_uri = ""
        self.app_token = ""
        self.app_token_expire = 0
        self.tenant_token = ""
        self.tenant_token_expire = 0
        self.user_token = ""
        self.user_token_expire = 0
        self.refresh_token = ""
        self.refresh_token_expire = 0
        self.export_progress = {
            "phase": "idle",
            "percent": 0,
            "detail": "",
            "started_at": 0,
            "updated_at": 0,
            "running": False,
        }
        self._load_session()

    def _env_app_id(self):
        return os.getenv("FEISHU_APP_ID", "")

    def _env_app_secret(self):
        return os.getenv("FEISHU_APP_SECRET", "")

    def configured_app_id(self):
        return self.app_id or self._env_app_id()

    def configured_app_secret(self):
        return self.app_secret or self._env_app_secret()

    def _load_session(self):
        if not self.session_path:
            return
        try:
            path = Path(self.session_path)
            if not path.exists():
                return
            data = json.loads(path.read_text(encoding="utf-8"))
            refresh_token = str(data.get("refresh_token", "")).strip()
            refresh_expire = int(data.get("refresh_token_expire", 0) or 0)
            if refresh_token and refresh_expire > time.time():
                self.refresh_token = refresh_token
                self.refresh_token_expire = refresh_expire
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return

    def _save_session(self):
        if not self.session_path:
            return
        try:
            path = Path(self.session_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({
                "refresh_token": self.refresh_token,
                "refresh_token_expire": self.refresh_token_expire,
                "updated_at": time.time(),
            }, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def _clear_session(self):
        self.refresh_token = ""
        self.refresh_token_expire = 0
        self.user_token = ""
        self.user_token_expire = 0
        if self.session_path:
            try:
                Path(self.session_path).unlink(missing_ok=True)
            except OSError:
                pass

    def status(self):
        app_id = self.configured_app_id()
        secret = self.configured_app_secret()
        return {
            "configured": bool(app_id and secret),
            "app_id_present": bool(app_id),
            "app_secret_present": bool(secret),
            "app_id_source": ("session" if self.app_id else "environment" if app_id else ""),
            "authorized": bool((self.user_token and self.user_token_expire > time.time() + 60)
                               or (self.refresh_token and self.refresh_token_expire > time.time() + 60)),
            "refresh_token_present": bool(self.refresh_token),
            "folder_token_present": bool(self.folder_token),
            "token_storage": "用户续期令牌可保存在本机；App Secret 仍只在内存或环境变量",
        }

    def save_settings(self, data):
        app_id = str(data.get("app_id", "")).strip()
        app_secret = str(data.get("app_secret", "")).strip()
        folder_token = str(data.get("folder_token", "")).strip()
        if app_id and not re.fullmatch(r"cli_[A-Za-z0-9]{8,80}", app_id):
            raise ValueError("飞书 App ID 格式不合法")
        if app_secret and len(app_secret) > 200:
            raise ValueError("飞书 App Secret 过长")
        if folder_token and not re.fullmatch(r"[A-Za-z0-9_-]{6,200}", folder_token):
            raise ValueError("飞书 folder_token 格式不合法")
        if (app_id and app_id != self.configured_app_id()) or app_secret:
            self._clear_session()
        if app_id:
            self.app_id = app_id
        if app_secret:
            self.app_secret = app_secret
            self.app_token = ""
            self.tenant_token = ""
        if "folder_token" in data:
            self.folder_token = folder_token
        return self.status()

    def _post(self, path, payload, token=None, max_bytes=8_000_000):
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if token:
            headers["Authorization"] = "Bearer " + token
        for attempt in range(3):
            req = Request(
                self.base_url + path,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers=headers,
            )
            try:
                with urlopen(req, timeout=60) as response:
                    data = json.loads(response.read(max_bytes))
                break
            except HTTPError as exc:
                try:
                    error_payload = json.loads(exc.read(max_bytes))
                except Exception:
                    error_payload = None
                if isinstance(error_payload, dict):
                    msg = str(error_payload.get("msg") or error_payload.get("error_description") or error_payload.get("message") or "")
                    lower = msg.lower()
                    if "re-authorization" in lower or "required one" in lower:
                        missing = ""
                        marker = lower.find("required one")
                        if marker >= 0:
                            missing = "缺少权限：" + _clip(msg[marker:], 120) + "；"
                        raise ValueError("当前飞书授权缺少权限。" + missing + "请先在开发者后台添加并发布对应权限，然后回到本页点击“重新授权”再试。") from exc
                    if msg:
                        raise ValueError("飞书接口返回错误：" + _clip(msg, 160)) from exc
                raise ValueError("飞书接口返回 HTTP 错误：" + str(exc.code)) from exc
            except Exception as exc:
                if attempt < 2:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise ValueError("飞书接口连接失败或返回格式异常") from exc
        if data.get("code", 0) not in (0, "0"):
            msg = str(data.get("msg") or data.get("error_description") or "unknown_error")
            raise ValueError("飞书接口返回错误：" + _clip(msg, 160))
        return data.get("data") or data

    def app_access_token(self):
        if self.app_token and self.app_token_expire > time.time() + 120:
            return self.app_token
        app_id, app_secret = self.configured_app_id(), self.configured_app_secret()
        if not app_id or not app_secret:
            raise ValueError("请先配置飞书 App ID 和 App Secret")
        data = self._post("/open-apis/auth/v3/app_access_token/internal", {
            "app_id": app_id, "app_secret": app_secret,
        })
        token = data.get("app_access_token")
        if not token:
            raise ValueError("飞书未返回 app_access_token")
        self.app_token = token
        self.app_token_expire = time.time() + int(data.get("expire", 6000))
        return token

    def test_credentials(self):
        app_id = self.configured_app_id()
        secret = self.configured_app_secret()
        if not app_id or not secret:
            raise ValueError("请先填写飞书 App ID 和 App Secret")
        token = self.app_access_token()
        return {
            "ok": bool(token),
            "message": "飞书应用凭证验证通过",
            "app_id_source": self.status()["app_id_source"],
        }

    def tenant_access_token(self):
        if self.tenant_token and self.tenant_token_expire > time.time() + 120:
            return self.tenant_token
        app_id, app_secret = self.configured_app_id(), self.configured_app_secret()
        if not app_id or not app_secret:
            raise ValueError("请先配置飞书 App ID 和 App Secret")
        data = self._post("/open-apis/auth/v3/tenant_access_token/internal", {
            "app_id": app_id, "app_secret": app_secret,
        })
        token = data.get("tenant_access_token")
        if not token:
            raise ValueError("飞书未返回 tenant_access_token")
        self.tenant_token = token
        self.tenant_token_expire = time.time() + int(data.get("expire", 6000))
        return token

    def oauth_start(self, redirect_uri):
        parsed = urlparse(redirect_uri)
        if parsed.scheme != "http" or parsed.hostname not in ["127.0.0.1", "localhost", "::1"]:
            raise ValueError("OAuth 回调地址必须是本机 localhost HTTP 地址")
        app_id = self.configured_app_id()
        if not app_id or not self.configured_app_secret():
            raise ValueError("请先配置飞书 App ID 和 App Secret")
        self.redirect_uri = redirect_uri
        self.oauth_state = secrets.token_urlsafe(24)
        query = urlencode({
            "app_id": app_id,
            "redirect_uri": redirect_uri,
            "state": self.oauth_state,
            "scope": "bitable:app base:app:create",
        })
        return {"auth_url": self.base_url + "/open-apis/authen/v1/authorize?" + query,
                "state": self.oauth_state,
                "redirect_uri": redirect_uri}

    def oauth_finish(self, code_or_url, state=""):
        code = str(code_or_url or "").strip()
        if code.startswith("http://") or code.startswith("https://"):
            parsed = urlparse(code)
            qs = parse_qs(parsed.query)
            code = (qs.get("code") or [""])[0]
            state = state or (qs.get("state") or [""])[0]
        if not code:
            raise ValueError("授权链接中没有 code")
        if self.oauth_state and state and state != self.oauth_state:
            raise ValueError("飞书授权 state 不匹配，请重新发起授权")
        data = self._post("/open-apis/authen/v1/access_token", {
            "grant_type": "authorization_code",
            "code": code,
        }, token=self.app_access_token())
        token = data.get("access_token") or data.get("user_access_token")
        if not token:
            raise ValueError("飞书未返回 user_access_token")
        self.user_token = token
        self.user_token_expire = time.time() + int(data.get("expires_in") or data.get("expire_in") or 6000)
        refresh_token = data.get("refresh_token") or data.get("user_refresh_token")
        if refresh_token:
            self.refresh_token = refresh_token
            refresh_expire = int(data.get("refresh_token_expires_in")
                                 or data.get("refresh_expire_in")
                                 or data.get("refresh_token_expire")
                                 or 0)
            self.refresh_token_expire = time.time() + (refresh_expire or 30 * 24 * 3600)
            self._save_session()
        return self.status()

    def _auth_token(self):
        if self.user_token and self.user_token_expire > time.time() + 60:
            return self.user_token
        if self.refresh_token and self.refresh_token_expire > time.time() + 60:
            return self.refresh_user_token()
        return self.tenant_access_token()

    def refresh_user_token(self):
        if not self.refresh_token:
            raise ValueError("本机没有可续期的飞书授权，请重新授权")
        if self.refresh_token_expire <= time.time() + 60:
            raise ValueError("飞书授权已过期，请重新授权")
        data = self._post("/open-apis/authen/v1/refresh_access_token", {
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
        }, token=self.app_access_token())
        token = data.get("access_token") or data.get("user_access_token")
        if not token:
            raise ValueError("飞书未返回新的 user_access_token")
        self.user_token = token
        self.user_token_expire = time.time() + int(data.get("expires_in") or data.get("expire_in") or 6000)
        new_refresh_token = data.get("refresh_token") or data.get("user_refresh_token")
        if new_refresh_token:
            self.refresh_token = new_refresh_token
            refresh_expire = int(data.get("refresh_token_expires_in")
                                 or data.get("refresh_expire_in")
                                 or data.get("refresh_token_expire")
                                 or 0)
            self.refresh_token_expire = time.time() + (refresh_expire or 30 * 24 * 3600)
            self._save_session()
        return token

    def _progress(self, phase, percent, detail=""):
        now = time.time()
        progress = self.export_progress
        progress["phase"] = phase
        progress["percent"] = max(0, min(100, int(percent)))
        progress["detail"] = detail
        progress["updated_at"] = now
        if not progress.get("started_at"):
            progress["started_at"] = now
        progress["running"] = True
        return progress

    def create_base(self, name):
        body = {"name": name}
        if self.folder_token:
            body["folder_token"] = self.folder_token
        data = self._post("/open-apis/bitable/v1/apps", body, token=self._auth_token())
        app = data.get("app") if isinstance(data.get("app"), dict) else data
        app_token = app.get("app_token") or data.get("app_token")
        if not app_token:
            raise ValueError("飞书未返回多维表格 app_token")
        url = app.get("url") or data.get("url") or f"https://www.feishu.cn/base/{app_token}"
        return {"app_token": app_token, "url": url}

    def create_table(self, app_token, table):
        fields = [{"field_name": f["name"], "type": f["type"]} for f in table["fields"]]
        data = self._post(f"/open-apis/bitable/v1/apps/{app_token}/tables", {
            "table": {"name": table["name"], "default_view_name": "表格", "fields": fields}
        }, token=self._auth_token())
        item = data.get("table") if isinstance(data.get("table"), dict) else data
        table_id = item.get("table_id") or data.get("table_id")
        if not table_id:
            raise ValueError("飞书未返回数据表 table_id")
        return table_id

    def batch_records(self, app_token, table_id, records, on_progress=None):
        total = 0
        total_records = len(records)
        for start in range(0, total_records, 500):
            chunk = records[start:start + 500]
            if not chunk:
                continue
            self._post(
                f"/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_create",
                {"records": [{"fields": r} for r in chunk]},
                token=self._auth_token(),
            )
            total += len(chunk)
            if on_progress:
                on_progress(total, total_records)
            time.sleep(0.2)
        return total

    def export_targets(self):
        self._progress("准备数据", 1, "正在整理全库靶点和证据，请稍候…")
        try:
            payload = build_bitable_payload()
            self._progress("创建多维表格", 8, "正在创建飞书多维表格 Base…")
            base = self.create_base(payload["name"])
            app_token = base["app_token"]
            table_results = []
            tables = payload.get("tables") or []
            table_count = len(tables)
            for index, table in enumerate(tables, 1):
                name = table.get("name", f"数据表{index}")
                block = 82 / max(1, table_count)
                table_start = 12 + (index - 1) * block
                self._progress("创建数据表", table_start + block * 0.1,
                               f"正在创建第 {index}/{table_count} 张表：{name}")
                table_id = self.create_table(app_token, table)
                records = table.get("records") or []

                def update_rows(done, total):
                    ratio = 0 if not total else done / total
                    percent = table_start + block * (0.1 + 0.9 * ratio)
                    self._progress("写入记录", percent,
                                   f"正在写入 {name}：{done}/{total} 条")

                count = self.batch_records(app_token, table_id, records, update_rows)
                table_results.append({"name": name, "table_id": table_id, "records": count})
            self._progress("整理结果", 96, "正在整理生成结果…")
            result = {
                "url": base["url"],
                "app_token": app_token,
                "table_count": len(table_results),
                "tables": table_results,
                **payload["summary"],
            }
            self._progress("完成", 100, "飞书多维表格已生成")
            self.export_progress["running"] = False
            return result
        except Exception as exc:
            self.export_progress["running"] = False
            self.export_progress["phase"] = "error"
            self.export_progress["detail"] = "生成失败，请查看错误提示"
            raise


def _fields(names, numbers=()):
    return [{"name": name, "type": FIELD_NUMBER if name in numbers else FIELD_TEXT} for name in names]


def build_bitable_payload():
    meta = load_meta()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    target_rows, evidence_rows, drug_rows, number_rows = [], [], [], []
    stage_counts = {}
    cutoffs = []
    deep_targets = auto_targets = evidence_count = claim_count = numeric_count = verified_count = drug_count = 0

    for key in sorted(meta):
        store = EvidenceStore(key, use_vector=False)
        card = generate_card(store)
        m = store.meta
        q = card["quantitative"]
        auto = bool(m.get("auto"))
        auto_targets += 1 if auto else 0
        deep_targets += 0 if auto else 1
        evidence_count += q["evidence_count"]
        claim_count += q["claim_count"]
        numeric_count += q["numeric_record_count"]
        verified_count += q["externally_verified_count"]
        drug_count += len(card.get("drugs") or [])
        if card.get("cutoff"):
            cutoffs.append(card["cutoff"])

        objective = card.get("objective_metrics") or {}
        scores = card.get("scores") or {}
        target_rows.append({
            "靶点名称": _clip(m.get("name")),
            "别名": _clip("、".join(m.get("aliases") or [])),
            "语料类型": "数据库自动画像" if auto else "深度挖掘语料",
            "证据截止日期": _clip(card.get("cutoff")),
            "证据数": q["evidence_count"],
            "事实摘编数": q["claim_count"],
            "数值记录数": q["numeric_record_count"],
            "独立核验通过数": q["externally_verified_count"],
            "最高阶段": _clip(objective.get("highest_stage")),
            "疾病关联数": _number(objective.get("associated_disease_count")),
            "药物记录数": _number(objective.get("drug_candidate_record_count")),
            "三维评分": _clip(" / ".join(str(scores.get(k) if scores.get(k) is not None else "暂不评分") for k in ["need", "validation", "space"])),
            "一句话判断": _clip(card.get("verdict")),
            "Go/No-Go": _clip(card.get("go_nogo")),
            "核验声明": _clip(card.get("verification_status")),
        })

        for evidence in card["evidences"]:
            sections = "、".join(evidence.get("sections") or [])
            for claim in evidence.get("claims") or []:
                evidence_rows.append({
                    "靶点名称": _clip(m.get("name")),
                    "证据ID": _clip(evidence.get("id")),
                    "标题": _clip(evidence.get("title")),
                    "来源层级": _clip(evidence.get("level")),
                    "证据类型": _clip(evidence.get("kind")),
                    "章节": _clip(sections),
                    "来源引用": _clip(evidence.get("ref")),
                    "摘编原句": _clip(claim),
                    "核验状态": _clip(evidence.get("source_verification", "pending_external_review")),
                })

        for drug in card.get("drugs") or []:
            status = str(drug.get("status") or "")
            stage_counts[status or "阶段未收录"] = stage_counts.get(status or "阶段未收录", 0) + 1
            drug_rows.append({
                "靶点名称": _clip(m.get("name")),
                "药物/候选名称": _clip(drug.get("name")),
                "公司": _clip(drug.get("company")),
                "阶段/状态": _clip(status),
                "数据摘要": _clip(drug.get("data")),
                "证据引用": _clip("、".join(drug.get("refs") or [])),
            })

        for row in q["records"]:
            number_rows.append({
                "靶点名称": _clip(m.get("name")),
                "指标": _clip(row.get("metric")),
                "值": _number(row.get("value")),
                "对照值": _number(row.get("comparator")),
                "单位": _clip(row.get("unit")),
                "限定词": _clip(row.get("qualifier")),
                "上下文": _clip(row.get("context")),
                "证据ID": _clip(row.get("eid")),
            })

    cutoff_range = (min(cutoffs) + " 至 " + max(cutoffs)) if cutoffs else "未记录"
    dashboard_rows = [
        {"指标": "总靶点数", "数值": len(meta), "说明": "当前全库可导入靶点数量"},
        {"指标": "深度挖掘靶点数", "数值": deep_targets, "说明": "早期精调语料，仍需外部事实复核"},
        {"指标": "自动画像靶点数", "数值": auto_targets, "说明": "Open Targets 数据库自动画像，未经人工 SOP 核验"},
        {"指标": "证据条目数", "数值": evidence_count, "说明": "证据列表中的结构化条目数"},
        {"指标": "事实摘编数", "数值": claim_count, "说明": "可追溯摘编原句总数"},
        {"指标": "可定位数值记录数", "数值": numeric_count, "说明": "规则抽取的样本量、PFS、OS、ORR 等数值"},
        {"指标": "代表药物/候选记录数", "数值": drug_count, "说明": "靶点卡片中的药物与候选汇总"},
        {"指标": "独立核验通过数", "数值": verified_count, "说明": "语料中标记为 human_verified 的条目"},
        {"指标": "证据截止日期范围", "数值": None, "说明": cutoff_range},
        {"指标": "公开核验声明", "数值": None, "说明": "内部引用检查不等于医学事实独立核验；AI/自动画像标签保持原样。"},
    ]
    for stage, count in sorted(stage_counts.items(), key=lambda x: (-x[1], x[0]))[:12]:
        dashboard_rows.append({"指标": "阶段分布：" + stage, "数值": count, "说明": "代表药物/候选记录中的阶段统计"})

    return {
        "name": "靶点梳理助手_全库导出_" + timestamp,
        "summary": {
            "target_count": len(meta),
            "evidence_count": evidence_count,
            "claim_count": claim_count,
            "numeric_record_count": numeric_count,
            "drug_record_count": drug_count,
        },
        "tables": [
            {"name": "首页看板", "fields": _fields(["指标", "数值", "说明"], {"数值"}), "records": dashboard_rows},
            {"name": "靶点总表", "fields": _fields(["靶点名称", "别名", "语料类型", "证据截止日期", "证据数", "事实摘编数", "数值记录数", "独立核验通过数", "最高阶段", "疾病关联数", "药物记录数", "三维评分", "一句话判断", "Go/No-Go", "核验声明"], {"证据数", "事实摘编数", "数值记录数", "独立核验通过数", "疾病关联数", "药物记录数"}), "records": target_rows},
            {"name": "证据摘编表", "fields": _fields(["靶点名称", "证据ID", "标题", "来源层级", "证据类型", "章节", "来源引用", "摘编原句", "核验状态"]), "records": evidence_rows},
            {"name": "代表药物表", "fields": _fields(["靶点名称", "药物/候选名称", "公司", "阶段/状态", "数据摘要", "证据引用"]), "records": drug_rows},
            {"name": "量化指标表", "fields": _fields(["靶点名称", "指标", "值", "对照值", "单位", "限定词", "上下文", "证据ID"], {"值", "对照值"}), "records": number_rows},
        ],
    }
