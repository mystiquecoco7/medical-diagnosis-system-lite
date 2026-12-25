import base64
import json
import logging
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from requests import ReadTimeout

from modules.diagnosis_engine.agents import MedicalAgentBrain
from modules.image_analysis.yolo_detector import PneumoniaDetector


class DiagnosisReportTests(TestCase):
    @classmethod
    def setUpClass(cls):
        with (
            patch("logging.handlers.RotatingFileHandler", return_value=logging.NullHandler()),
            patch("modules.diagnosis_engine.workflow.MultimodalDiagnosisWorkflow"),
            patch.dict("os.environ", {"SILICONFLOW_API_KEY": ""}),
        ):
            import main

        cls.backend = main

    def setUp(self):
        project_root = Path(__file__).resolve().parents[1]
        directory = self.enterContext(TemporaryDirectory(prefix="diagnosis-test-", dir=project_root))
        self.image_root = Path(directory) / "uploads"
        self.enterContext(patch("database.DB_PATH", str(Path(directory) / "test.sqlite")))
        self.enterContext(patch.object(self.backend, "IMAGE_TEMP_ROOT", self.image_root))
        self.workflow = self.enterContext(patch.object(self.backend, "workflow"))
        self.client = self.enterContext(TestClient(self.backend.app))
        account = {"userName": "DemoDoctor", "userPassword": "ExampleQA-4729", "consentAccepted": True, "role": "doctor"}
        registered = self.client.post("/api/register", json=account).json()
        self.assertEqual(registered["code"], 0)
        self.assertEqual(registered["role"], "doctor_pending")
        self.doctor_id = registered["userId"]
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("UPDATE users SET role='doctor' WHERE user_id=?", (self.doctor_id,))
        login = self.client.post("/api/loginVerification", json={
            "userLoginKey": account["userName"], "userPassword": account["userPassword"], "userLoginKeyType": 0,
        }).json()["data"]
        self.client.headers["Authorization"] = "Bearer " + login["accessToken"]
        self.encoded_image = self.make_image()

    @staticmethod
    def make_image():
        buffer = BytesIO()
        image = Image.new("RGB", (192, 192), "gray")
        drawing = ImageDraw.Draw(image)
        drawing.ellipse((12, 12, 180, 180), fill=(170, 170, 170))
        drawing.rectangle((60, 40, 130, 155), fill=(75, 75, 75))
        image.save(buffer, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")

    def submit(self, **fields):
        if fields.get("imageBase64"):
            fields.setdefault("confirmedChestXray", True)
        response = self.client.post("/api/multimodalDiagnosisSubmitTask", json=fields)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def counts(self):
        with closing(self.backend.get_db()) as connection:
            return (
                connection.execute("SELECT COUNT(*) FROM diagnosis_reports").fetchone()[0],
                connection.execute("SELECT COUNT(*) FROM medical_records").fetchone()[0],
            )

    def test_text_only_report_has_no_image_score_or_assumed_risk(self):
        first = self.submit(texts=["示例"])
        second = self.submit(texts=["示例"])
        self.assertEqual(first["code"], 0)
        self.assertEqual(second["code"], 0)
        self.assertNotEqual(first["taskId"], second["taskId"])
        data = first["data"]
        self.assertIsNone(data["resnet_score"])
        self.assertIsNone(data["pneumonia_detected"])
        self.assertEqual(data["image_status"], "not_provided")
        self.assertEqual(data["severity"], "UNKNOWN")
        self.assertEqual(data["chart_data"], [])
        self.assertIn("未上传胸片", data["report_data"]["image_findings"])
        with closing(self.backend.get_db()) as connection:
            row = connection.execute(
                "SELECT resnet_score, image_findings, severity FROM diagnosis_reports WHERE report_id = ?",
                (first["taskId"],),
            ).fetchone()
        self.assertIsNone(row["resnet_score"])
        self.assertEqual(row["image_findings"], data["report_data"]["image_findings"])
        self.assertEqual(row["severity"], data["severity"])
        self.assertEqual(self.counts(), (2, 0))
        pdf = self.client.post("/api/exportReportPDF", json={"reportId": first["taskId"]})
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_streaming_screening_reports_actual_stages_and_saves_once(self):
        path = '/api/multimodalDiagnosisSubmitTask/events'
        unauthenticated = self.client.post(path, headers={'Authorization': ''}, json={'texts': ['否认发热']})
        self.assertEqual(unauthenticated.status_code, 401)
        response = self.client.post(path, json={'texts': ['否认发热']})
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/event-stream', response.headers['content-type'])
        events = [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith('data:')]
        self.assertEqual([event['stage'] for event in events[:-1]], ['prepare', 'text', 'evidence', 'save'])
        result = events[-1]['result']
        self.assertEqual(result['code'], 0)
        snapshot = self.client.post('/api/getDiagnosisReportEvidence', json={'reportId': result['taskId']}).json()['data']
        self.assertEqual(snapshot['report_data']['execution'], {
            'prepare': 'done', 'yolo': 'skipped', 'resnet': 'skipped', 'text': 'done', 'fusion': 'skipped', 'score': 'skipped',
            'medgemma': 'skipped', 'evidence': 'done', 'save': 'done',
        })
        self.assertEqual(self.counts(), (1, 0))

    def test_account_fields_and_unique_contact_follow_the_login_contract(self):
        credentials = {"userName": "New Doctor", "userPassword": "ExampleQA-4729", "userContact": "audit@example.invalid", "role": "doctor"}
        self.assertNotEqual(self.client.post("/api/register", json=credentials).json()["code"], 0)
        registered = self.client.post("/api/register", json={**credentials, "consentAccepted": True}).json()
        self.assertEqual(registered["code"], 0)
        duplicate = self.client.post("/api/register", json={
            **credentials, "userName": "Another Doctor", "consentAccepted": True,
        }).json()
        self.assertNotEqual(duplicate["code"], 0)
        for key, kind in ((registered["userId"], 0), (registered["username"], 0), (credentials["userContact"], 1)):
            with self.subTest(key=key):
                login = self.client.post("/api/loginVerification", json={
                    "userLoginKey": key, "userPassword": credentials["userPassword"], "userLoginKeyType": kind,
                }).json()
                self.assertEqual(login["data"]["userId"], registered["userId"])
        profile = self.client.post("/api/getUserInfo", json={"userId": registered["userId"]}).json()
        self.assertIsNone(profile["userInfo"]["userContact"])

    def test_confirmed_guidance_is_versioned_with_the_patient_record(self):
        report_id = self.submit(texts=["测试主诉"], patient_name="示例患者", patient_age="45 岁")["taskId"]
        patient_id = "care-test-patient"
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("INSERT INTO users (user_id,user_name,password,role,user_type) VALUES (?,?,?,'patient','patient')",
                         (patient_id, "示例患者", self.backend.hash_password("PatientQA-4729")))
            conn.execute("INSERT INTO patient_links VALUES (?,?,?,'approved',1,1)", ("care-test-link", self.doctor_id, patient_id))
        token = self.client.post("/api/loginVerification", json={
            "userLoginKey": patient_id, "userPassword": "PatientQA-4729",
        }).json()["data"]["accessToken"]
        patient_headers = {"Authorization": "Bearer " + token}
        confirm = {"reportId": report_id, "conclusion": "成人社区获得性肺炎", "expectedVersion": 0}
        self.assertEqual(self.client.post("/api/confirmDiagnosisGuidance", headers=patient_headers, json=confirm).status_code, 403)
        uncertain = self.client.post("/api/confirmDiagnosisGuidance", json={**confirm, "conclusion": "社区获得性肺炎待排"})
        self.assertEqual(uncertain.json()["data"]["sources"], [])
        draft = self.client.post("/api/confirmDiagnosisGuidance", json=confirm).json()["data"]
        self.assertEqual(len(draft["sources"]), 3)
        no_age_report = self.submit(texts=["测试主诉"])["taskId"]
        no_age_draft = self.client.post("/api/confirmDiagnosisGuidance", json={**confirm, "reportId": no_age_report}).json()["data"]
        self.assertEqual(no_age_draft["sources"], [])
        self.assertEqual(self.client.post("/api/getDiagnosisReportEvidence", json={"reportId": report_id})
                         .json()["data"]["care_draft"], draft)
        source = draft["sources"][0]
        body = {**confirm, "patientId": patient_id, "confirmed": True, "advice": "测试医师建议",
                "guidelineSourceIds": [source["id"]]}
        self.assertEqual(self.client.post("/api/associateDiagnosisReport", json={**body, "conclusion": "其他诊断"}).status_code, 409)
        self.assertEqual(self.client.post("/api/associateDiagnosisReport", json={**body, "guidelineSourceIds": ["made-up"]}).status_code, 422)
        published = self.client.post("/api/associateDiagnosisReport", json=body).json()
        self.assertEqual(published["version"], 1)
        self.assertEqual(published["guideline_sources"][0]["url"], source["url"])
        self.assertNotIn("draft", published["guideline_sources"][0])
        record = self.client.post("/api/getMedicalRecord", headers=patient_headers, json={"medrecId": published["medrecId"]})
        self.assertIn(source["url"], record.json()["medicalRecord"]["medrecContent"])
        self.assertEqual(self.client.post("/api/confirmDiagnosisGuidance", json=confirm).status_code, 409)
        revised = self.client.post("/api/associateDiagnosisReport", json={**body, "expectedVersion": 1,
                                   "conclusion": "更新结论", "guidelineSourceIds": []})
        self.assertEqual(revised.json()["version"], 2)
        versions = self.client.get("/api/clinical/published", headers=patient_headers).json()["data"]
        self.assertEqual([row["guideline_sources"] for row in versions], [[], published["guideline_sources"]])
        with patch.object(self.backend, "build_screening_pdf", wraps=self.backend.build_screening_pdf) as pdf:
            response = self.client.post("/api/exportReportPDF", headers=patient_headers,
                                        json={"reportId": report_id, "version": 1})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.content.startswith(b"%PDF"))
            self.assertEqual(pdf.call_args.args[0]["publication"]["guideline_sources"], published["guideline_sources"])

    def test_temporary_report_can_export_and_link_later_with_version_access(self):
        report_id = self.submit(texts=["测试主诉"], patient_name="待填写")["taskId"]
        patient_id = "later-patient"
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("INSERT INTO users (user_id,user_name,password,role,user_type) VALUES (?,?,?,'patient','patient')",
                         (patient_id, "后续关联患者", self.backend.hash_password("PatientQA-4729")))
            conn.execute("INSERT INTO patient_links VALUES (?,?,?,'approved',1,1)",
                         ("later-patient-link", self.doctor_id, patient_id))
        token = self.client.post("/api/loginVerification", json={
            "userLoginKey": patient_id, "userPassword": "PatientQA-4729",
        }).json()["data"]["accessToken"]
        patient_headers = {"Authorization": "Bearer " + token}
        body = {"reportId": report_id, "confirmed": True, "conclusion": "医师已复核",
                "advice": "复诊时携带检查资料", "patientSummary": "本次检查说明", "diagnosticDirections": "方向甲\n\n方向乙"}
        saved = self.client.post("/api/associateDiagnosisReport", json={**body, "temporary": True})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertIsNone(saved.json()["medrecId"])
        self.assertEqual(self.counts(), (1, 0))
        self.assertEqual(self.client.post("/api/getDiagnosisReports", json={"state": "pending"}).json()["total"], 0)
        self.assertEqual(self.client.post("/api/getDiagnosisReports", json={}).json()["data"][0]["state"], "published")
        self.assertEqual(self.client.post("/api/getDiagnosisReports", json={"state": "published"}).json()["data"][0]["report_id"], report_id)
        self.assertEqual(self.client.post("/api/exportReportPDF", headers=patient_headers, json={"reportId": report_id}).status_code, 404)
        with patch.object(self.backend, "build_screening_pdf", wraps=self.backend.build_screening_pdf) as pdf:
            response = self.client.post("/api/exportReportPDF", json={"reportId": report_id, "audience": "patient"})
            self.assertTrue(response.content.startswith(b"%PDF"))
            self.assertTrue(pdf.call_args.kwargs["patient_only"])
            self.assertIn("方向乙", pdf.call_args.args[0]["publication"]["patient_explanation"]["directions"])
        linked = self.client.post("/api/associateDiagnosisReport", json={**body, "patientId": patient_id, "expectedVersion": 1})
        self.assertEqual(linked.status_code, 200, linked.text)
        self.assertEqual(linked.json()["version"], 2)
        self.assertEqual(self.client.post("/api/getDiagnosisReports", json={"state": "published"}).json()["total"], 0)
        history = self.client.get("/api/clinical/published", headers=patient_headers).json()["data"]
        self.assertEqual([p["version"] for p in history], [2])
        self.assertEqual(history[0]["patient_explanation"]["summary"], "本次检查说明")
        self.assertEqual(self.client.post("/api/exportReportPDF", headers=patient_headers,
                         json={"reportId": report_id, "version": 1}).status_code, 404)

    def test_report_owner_can_associate_only_a_real_patient_id(self):
        report_id = self.submit(texts=["示例"], patient_name="示例患者")["taskId"]
        body = {"reportId": report_id, "patientId": "audit-patient", "confirmed": True,
                "conclusion": "医师复核示例", "advice": "复诊", "expectedVersion": 0}
        pending = self.client.post("/api/getDiagnosisReports", json={"query": "示例患者", "state": "pending"}).json()
        self.assertEqual(pending["total"], 1)
        self.assertEqual(pending["data"][0]["report_id"], report_id)
        self.assertEqual(self.client.post("/api/associateDiagnosisReport", json=body).status_code, 403)
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute(
                "INSERT INTO users (user_id, user_name, password, role, user_type) VALUES (?, ?, ?, 'patient', 'patient')",
                ("audit-patient", "示例患者", self.backend.hash_password("PatientQA-4729")),
            )
        self.assertEqual(self.client.post("/api/searchKnownPatients", json={"query": "示例"}).json()["data"], [])
        self.assertEqual(self.client.post("/api/associateDiagnosisReport", json=body).status_code, 403)
        token = self.client.post("/api/loginVerification", json={"userLoginKey": "audit-patient", "userPassword": "PatientQA-4729"}).json()["data"]["accessToken"]
        patient_headers = {"Authorization": "Bearer " + token}
        self.assertEqual(self.client.post('/api/clinical/profile', headers=patient_headers, json={'full_name':'示例患者','sex':'女','age':'45 岁'}).status_code, 200)
        self.assertEqual(self.client.post("/api/exportReportPDF", headers=patient_headers, json={"reportId": report_id}).status_code, 404)
        request = self.client.post("/api/clinical/requests", headers=patient_headers, json={
            "doctor_id": self.doctor_id, "complaint": "示例", "consentAccepted": True,
        })
        self.assertEqual(request.status_code, 200, request.text)
        linked = self.client.post("/api/associateDiagnosisReport", json=body)
        self.assertEqual(linked.json()["code"], 0)
        snapshot = self.client.post("/api/getDiagnosisReportEvidence", json={"reportId": report_id}).json()["data"]
        self.assertEqual(snapshot["report_data"]["symptoms_text"], "示例")
        self.assertEqual(snapshot["linked_record"]["medrec_id"], linked.json()["medrecId"])
        linked_history = self.client.post("/api/getDiagnosisReports", json={"state": "linked"}).json()
        self.assertEqual(linked_history["data"][0]["state"], "linked")
        self.assertEqual(self.client.post("/api/searchKnownPatients", json={"query": "示例"}).json()["data"][0]["patient_id"], "audit-patient")
        self.assertEqual(self.client.post("/api/associateDiagnosisReport", json=body).status_code, 409)
        revised = self.client.post("/api/associateDiagnosisReport", json={**body, "expectedVersion": 1, "conclusion": "第二版"})
        self.assertEqual(revised.json()["version"], 2)
        self.assertEqual(self.client.post("/api/exportReportPDF", headers=patient_headers, json={"reportId": report_id, "version": 1}).headers["content-type"], "application/pdf")
        published = self.client.get("/api/clinical/published", headers=patient_headers).json()["data"]
        self.assertEqual([row["version"] for row in published], [2, 1])
        self.assertEqual(self.counts(), (1, 1))
        edited = self.client.post("/api/updateMedicalRecord", json={
            "medrecId": linked.json()["medrecId"], "medrecAbstract": "已复核的演示病历",
        })
        self.assertEqual(edited.status_code, 409)
        another = {"userName": "AnotherViewer", "userPassword": "ExampleQA-4729", "consentAccepted": True, "role": "doctor"}
        registered = self.client.post("/api/register", json=another).json()
        self.assertEqual(registered["code"], 0)
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("UPDATE users SET role='doctor' WHERE user_id=?", (registered["userId"],))
        other_token = self.client.post("/api/loginVerification", json={
            "userLoginKey": another["userName"], "userPassword": another["userPassword"],
        }).json()["data"]["accessToken"]
        other_headers = {"Authorization": "Bearer " + other_token}
        self.assertEqual(self.client.post("/api/searchKnownPatients", headers=other_headers, json={"query": "示例"}).json()["data"], [])
        self.assertEqual(self.client.post("/api/getDiagnosisReports", headers=other_headers, json={}).json()["total"], 0)
        self.assertEqual(self.client.post("/api/getDiagnosisReportEvidence", headers=other_headers, json=body).status_code, 404)
        self.assertEqual(self.client.post("/api/updateMedicalRecord", headers=other_headers, json={
            "medrecId": linked.json()["medrecId"], "medrecAbstract": "未授权的修改",
        }).status_code, 404)

    def test_empty_input_and_invalid_images_create_no_report(self):
        self.assertEqual(self.submit(texts=["  "])["code"], 1)
        for image in (
            "a!a",
            base64.b64encode(b"not an image").decode("ascii"),
            base64.b64encode(b"\x89PNG\r\n\x1a\ninvalid").decode("ascii"),
        ):
            result = self.submit(imageBase64=image)
            self.assertEqual(result.get("image_status"), "invalid", result)
        self.workflow.execute_workflow.assert_not_called()
        self.assertEqual(self.counts(), (0, 0))
        self.assertEqual(list(self.image_root.iterdir()), [])

    def test_patient_request_and_doctor_review_role_boundaries(self):
        capabilities = self.client.get("/api/registrationCapabilities").json()
        self.assertEqual(capabilities["roles"], ["patient", "doctor"])
        self.assertTrue(capabilities['profileSetupRequired'])
        self.assertEqual(self.client.post("/api/register", json={"userName": "Missing Role", "userPassword": "ExampleQA-4729", "consentAccepted": True}).status_code, 422)
        patient = self.client.post("/api/register", json={"userName": "Patient Test", "userPassword": "ExampleQA-4729", "consentAccepted": True, "role": "patient"}).json()
        self.assertEqual(patient["role"], "patient")
        pending = self.client.post("/api/register", json={"userName": "Pending Doctor", "userPassword": "ExampleQA-4729", "consentAccepted": True, "role": "doctor"}).json()
        def headers(account):
            login = self.client.post("/api/loginVerification", json={"userLoginKey": account["userId"], "userPassword": "ExampleQA-4729"}).json()["data"]
            return {"Authorization": "Bearer " + login["accessToken"]}
        patient_headers = headers(patient)
        profile = self.client.post("/api/getUserInfo", headers=patient_headers, json={"userId": patient["userId"]}).json()["userInfo"]
        self.assertEqual((profile["role"], profile["userType"]), ("patient", "patient"))
        self.assertTrue(profile['needsProfile'])
        pending_headers = headers(pending)
        for account in (patient_headers, pending_headers):
            self.assertEqual(self.client.post("/api/multimodalDiagnosisSubmitTask", headers=account, json={"texts": ["示例"]}).status_code, 403)
        self.assertEqual(self.client.post("/api/clinical/admin/approve-doctor", json={"userId": pending["userId"], "verified": True}).status_code, 403)
        self.assertEqual(self.client.post('/api/clinical/requests', headers=patient_headers, json={'doctor_id':self.doctor_id,'complaint':'示例','consentAccepted':True}).status_code, 422)
        profile_payload = {'full_name':'示例患者实名','sex':'女','age':'45 岁','history':'演示既往史',
                           'account':{'contact':'patient-profile@example.invalid','region':'演示地区','description':'个人简介','note':'私人备注'}}
        self.assertEqual(self.client.post('/api/clinical/profile', headers=patient_headers, json=profile_payload).status_code, 200)
        onboarding = self.client.get('/api/clinical/onboarding', headers=patient_headers).json()
        self.assertTrue(onboarding['complete'])
        self.assertEqual(onboarding['account']['contact'], 'patient-profile@example.invalid')
        self.assertEqual(onboarding['account']['username'], 'Patient Test')
        own = self.client.post('/api/getUserInfo', headers=patient_headers, json={'userId':patient['userId']}).json()['userInfo']
        self.assertEqual((own['userName'],own['displayName'],own['userAge']), ('Patient Test','示例患者实名','45 岁'))
        self.assertEqual(own['clinicalProfile']['history'], '演示既往史')
        other_view = self.client.post('/api/getUserInfo', json={'userId':patient['userId']}).json()['userInfo']
        self.assertEqual(other_view['clinicalProfile'], {})
        self.assertEqual(self.client.post('/api/searchKnownPatients', json={'query':''}).json()['data'], [])
        clinician = {'full_name':'示例医师','hospital':'演示医院','department':'呼吸内科','professional_title':'主治医师','license_number':'DEMO-ONLY',
                     'account':{'contact':'doctor-profile@example.invalid','age':'30'}}
        self.assertEqual(self.client.post('/api/clinical/doctor-profile', headers=patient_headers, json=clinician).status_code, 403)
        self.assertEqual(self.client.post('/api/clinical/doctor-profile', headers=pending_headers, json=clinician).status_code, 200)
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("INSERT INTO users (user_id,user_name,password,role,user_type) VALUES ('audit-admin','Audit Admin',?,'admin','admin')", (self.backend.hash_password('ExampleQA-4729'),))
        admin_headers = headers({'userId':'audit-admin'})
        users = self.client.post('/api/admin/getUsers', headers=admin_headers, json={'keyword':'示例患者实名'}).json()['userList']
        self.assertEqual((users[0]['userName'],users[0]['displayName'],users[0]['userAge']), ('Patient Test','示例患者实名','45 岁'))
        self.assertNotIn('history', users[0])
        submitted = self.client.get('/api/clinical/admin/doctor-profile/' + pending['userId'], headers=admin_headers).json()['data']
        self.assertEqual(submitted['license_number'], 'DEMO-ONLY')
        self.assertEqual(self.client.post('/api/clinical/admin/approve-doctor', headers=admin_headers, json={'userId':pending['userId'],'verified':True, 'profileUpdatedAt':submitted['updated_at']}).status_code, 200)
        self.assertEqual(self.client.post('/api/clinical/doctor-profile', headers=pending_headers, json=clinician).status_code, 409)
        self.assertEqual(self.client.post('/api/clinical/account-profile', headers=pending_headers, json={'contact':'updated-doctor@example.invalid'}).status_code, 200)
        doctor_info = self.client.post('/api/getUserInfo', headers=pending_headers, json={'userId':pending['userId']}).json()['userInfo']
        self.assertEqual((doctor_info['displayName'],doctor_info['department'],doctor_info['userContact']), ('示例医师','呼吸内科','updated-doctor@example.invalid'))
        created = self.client.post("/api/clinical/requests", headers=patient_headers, json={"doctor_id": self.doctor_id, "complaint": "否认发热、咳嗽，不伴有胸痛。", "consentAccepted": True}).json()
        request_id = created["request_id"]
        profile_payload.update(age='46 岁',history='更新的健康史')
        self.assertEqual(self.client.post('/api/clinical/profile', headers=patient_headers, json=profile_payload).status_code, 200)
        accessible = self.client.post('/api/searchKnownPatients',json={'query':''}).json()['data']
        self.assertEqual((accessible[0]['patient_id'],accessible[0]['age'],accessible[0]['history']), (patient['userId'],'46 岁','更新的健康史'))
        self.assertEqual(self.client.post('/api/searchKnownPatients',json={'query':'Patient Test'}).json()['data'][0]['patient_id'],patient['userId'])
        detail = self.client.get(f"/api/clinical/requests/{request_id}").json()["data"]
        self.assertEqual(detail['patient']['age'], '46 岁')
        result = self.submit(texts=[detail["complaint"]], requestId=request_id, patient_name='旧表单姓名', patient_age='30', patient_history='旧资料')
        report_id = result["taskId"]
        self.assertEqual(result["data"]["assigned_patient_id"], patient["userId"])
        report = result['data']['report_data']
        self.assertEqual((report['patient_name'],report['patient_age'],report['patient_history']), ('示例患者实名','46 岁','更新的健康史'))
        symptoms = [card for card in result["data"]["evidence"] if card["title"] in ("发热", "咳嗽", "胸痛")]
        self.assertEqual(len(symptoms), 3)
        self.assertTrue(all(card["value"] == "疑似否认" for card in symptoms))
        self.assertEqual(self.client.get("/api/clinical/published", headers=patient_headers).json()["data"], [])
        body = {"reportId": report_id, "mode": "quick", "consentAccepted": True}
        self.assertTrue(result["data"]["cloud_authorized"])
        self.assertNotIn("cloud_consent", detail)
        self.assertNotIn("cloud_consent", self.client.get("/api/clinical/requests", headers=patient_headers).json()["data"][0])
        self.assertEqual(self.client.post("/api/reviewDiagnosisReport", json=body, headers=patient_headers).status_code, 403)
        self.assertEqual(self.client.post(f"/api/clinical/requests/{request_id}/consent", headers=patient_headers, json={"cloudConsent": True}).status_code, 404)
        with patch.object(self.backend.llm_brain, "review_evidence", return_value={"status": "completed", "results": [], "elapsed_ms": 1, "calls": 1}) as review:
            self.assertEqual(self.client.post("/api/reviewDiagnosisReport", json=body).status_code, 200)
            self.assertNotIn('更新的健康史', str(review.call_args.args[0]))
            self.assertNotIn('示例患者实名', str(review.call_args.args[0]))
        self.assertEqual(self.client.post("/api/multimodalDiagnosisSubmitTask", json={"texts": ["示例"], "requestId": request_id}).status_code, 409)
        release = self.client.post("/api/associateDiagnosisReport", json={"reportId": report_id, "patientId": patient["userId"], "confirmed": True, "conclusion": "已复核", "advice": "复诊", "expectedVersion": 0})
        self.assertEqual(release.status_code, 200, release.text)
        self.assertEqual(self.client.get("/api/clinical/requests", headers=patient_headers).json()["data"][0]["state"], "published")
        self.assertEqual(self.client.get("/api/clinical/published", headers=patient_headers).json()["data"][0]["conclusion"], "已复核")
        record = self.client.post('/api/getMedicalRecords', headers=patient_headers, json={}).json()['medicalRecords'][0]
        self.assertEqual(record['patientName'],'示例患者实名')

    def test_image_confirmation_and_uncompressed_dicom_preview(self):
        import numpy as np
        from pydicom.dataset import FileDataset, FileMetaDataset
        from pydicom.uid import ExplicitVRLittleEndian, DigitalXRayImageStorageForPresentation, generate_uid

        metadata = FileMetaDataset()
        metadata.TransferSyntaxUID = ExplicitVRLittleEndian
        metadata.MediaStorageSOPClassUID = DigitalXRayImageStorageForPresentation
        metadata.MediaStorageSOPInstanceUID = generate_uid()
        ds = FileDataset(None, {}, file_meta=metadata, preamble=b"\0" * 128)
        ds.Modality, ds.BodyPartExamined = "DX", "CHEST"
        ds.Rows = ds.Columns = 192
        ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
        ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
        ds.PixelData = np.arange(192 * 192, dtype=np.uint16).reshape(192, 192).__mod__(4096).tobytes()
        buffer = BytesIO()
        ds.save_as(buffer, enforce_file_format=True)
        payload = base64.b64encode(buffer.getvalue()).decode("ascii")
        preview = self.client.post("/api/clinical/check-image", json={"imageBase64": payload})
        self.assertEqual(preview.status_code, 200, preview.text[:400])
        self.assertEqual(preview.json()["data"]["format"], "DICOM")
        self.assertEqual(self.submit(imageBase64=payload, confirmedChestXray=False)["image_status"], "invalid")
        self.workflow.execute_workflow.assert_not_called()

    def test_doctor_can_invite_patient_and_link_only_after_patient_accepts(self):
        account = {'userName':'Link Patient','userPassword':'ExampleQA-4729','consentAccepted':True,'role':'patient'}
        patient = self.client.post('/api/register',json=account).json()
        token = self.client.post('/api/loginVerification',json={'userLoginKey':account['userName'],'userPassword':account['userPassword']}).json()['data']['accessToken']
        headers = {'Authorization':'Bearer '+token}
        profile = {'full_name':'关联患者','sex':'男','age':'40 岁','history':'合成健康史'}
        self.assertEqual(self.client.post('/api/clinical/profile',headers=headers,json={**profile,'sex':'其他'}).status_code,422)
        self.assertEqual(self.client.post('/api/clinical/profile',headers=headers,json=profile).status_code,200)
        invitation = self.client.post('/api/clinical/patient-links',json={'account':account['userName']}).json()
        self.assertEqual(invitation['state'],'pending')
        profile_url = '/api/clinical/patients/' + patient['userId']
        self.assertEqual(self.client.get(profile_url).status_code, 403)
        self.assertEqual(self.client.post('/api/searchKnownPatients',json={'query':''}).json()['data'],[])
        self.assertEqual(self.client.post('/api/multimodalDiagnosisSubmitTask',json={'texts':['示例'],'patientId':patient['userId']}).status_code,403)
        self.assertEqual(self.client.get('/api/clinical/patient-links',headers=headers).json()['data'][0]['link_id'],invitation['link_id'])
        decision = '/api/clinical/patient-links/'+invitation['link_id']+'/decision'
        self.assertEqual(self.client.post(decision,json={'accepted':True}).status_code,403)
        self.assertEqual(self.client.post(decision,headers=headers,json={'accepted':True}).json()['state'],'approved')
        self.assertEqual(self.client.get(profile_url).json()['data']['history'], '合成健康史')
        self.assertEqual(self.client.get(profile_url, headers=headers).status_code, 403)
        found = self.client.post('/api/searchKnownPatients',json={'query':''}).json()['data'][0]
        self.assertEqual((found['patient_id'],found['history']),(patient['userId'],'合成健康史'))
        report = self.submit(texts=['咳嗽'],patientId=patient['userId'])
        self.assertEqual(report['data']['report_data']['patient_name'],'关联患者')
        self.assertTrue(report['data']['cloud_authorized'])
        report_id=report['taskId']
        analysis = {"status": "completed", "results": [], "elapsed_ms": 1, "calls": 1}
        with patch.object(self.backend.llm_brain, "review_evidence", return_value=analysis) as review:
            response = self.client.post('/api/reviewDiagnosisReport', json={
                'reportId': report_id, 'mode': 'quick', 'consentAccepted': True,
            })
            self.assertEqual(response.status_code, 200)
            review.assert_called_once()
        published=self.client.post('/api/associateDiagnosisReport',json={'reportId':report_id,'patientId':patient['userId'],'confirmed':True,'conclusion':'示例结论','advice':'示例建议','expectedVersion':0})
        self.assertEqual(published.status_code,200,published.text)
        self.assertEqual(self.client.post('/api/exportReportPDF',headers=headers,json={'reportId':report_id}).headers['content-type'],'application/pdf')
        followup = self.submit(texts=['复诊'], patientId=patient['userId'])['taskId']
        temporary = self.submit(texts=['临时检查'], patient_name=profile['full_name'])['taskId']
        case_list = self.client.post('/api/getMedicalRecords', json={'includeScreening':True}).json()
        linked = case_list['medicalRecords'][0]
        self.assertEqual((linked['reportId'], linked['patientId'], linked['linked']), (report_id, patient['userId'], True))
        drafts = {row['reportId']: row for row in case_list['screeningReports']}
        self.assertNotIn(report_id, drafts)
        self.assertEqual(drafts[followup]['patientId'], patient['userId'])
        self.assertIsNone(drafts[temporary]['patientId'])
        self.assertFalse(drafts[temporary]['linked'])
        patient_list = self.client.post('/api/getMedicalRecords', headers=headers, json={'includeScreening':True}).json()
        self.assertNotIn('screeningReports', patient_list)
        self.assertEqual([row['reportId'] for row in patient_list['medicalRecords']], [report_id])

    def test_forum_role_and_direct_publishing_workflow(self):
        account = {"userName": "ForumPatient", "userPassword": "ExampleQA-4729", "consentAccepted": True, "role": "patient"}
        patient = self.client.post("/api/register", json=account).json()
        with closing(self.backend.get_db()) as conn, conn:
            patient_headers = {"Authorization": "Bearer " + self.backend.create_session(conn, patient["userId"])}
            conn.execute("INSERT INTO users (user_id,user_name,password,role,user_type) VALUES ('forum-admin','Forum Admin',?,'admin','admin')", (self.backend.hash_password("ExampleQA-4729"),))
            admin_headers = {"Authorization": "Bearer " + self.backend.create_session(conn, "forum-admin")}
        body = {"forumName": "Clinical test", "forumType": 0, "forumPermission": 1}
        forum = self.client.post("/api/addForum", json=body).json()["forumId"]
        self.assertEqual(self.client.post("/api/addForum", headers=patient_headers, json=body).status_code, 403)
        self.assertEqual(self.client.post("/api/getForumList", headers={"Authorization": ""}, json={}).status_code, 401)
        self.assertNotIn(forum, [row["forumId"] for row in self.client.post("/api/getForumList", headers=patient_headers, json={}).json()["forumList"]])
        post_body = {"forumId": forum, "postContent": "Example discussion"}
        for endpoint in ("getForumInfo", "getPostList", "sendPost"):
            self.assertEqual(self.client.post("/api/" + endpoint, headers=patient_headers, json=post_body).status_code, 403)
        response = self.client.post("/api/sendPost", json=post_body).json()
        self.assertEqual(response["msg"], "发布成功")
        post = response["postId"]
        item = {"postId": post}
        self.assertEqual(self.client.post("/api/getPostContent", json=item).status_code, 200)
        self.assertEqual(self.client.post("/api/admin/getPendingPosts", headers=admin_headers, json={}).status_code, 404)
        self.assertIn(post, self.client.post("/api/getPostList", json={"forumId": forum}).json()["postList"])
        self.assertEqual(self.client.post("/api/praisePost", headers=patient_headers, json=item).status_code, 403)
        self.assertEqual(self.client.post("/api/getPostContent", headers=patient_headers, json=item).status_code, 403)
        self.assertEqual(self.client.post("/api/praisePost", json=item).json()["code"], 0)
        self.assertEqual(self.client.post("/api/getPostContent", json=item).json()["postPraiseNumber"], 1)
        self.assertEqual(self.client.post("/api/admin/deleteForum", headers=admin_headers, json={"forumId": forum}).json()["code"], 0)
        self.assertEqual(self.client.post("/api/getPostContent", json=item).status_code, 404)

    def test_manual_medical_record_for_linked_patient(self):
        account = {"userName": "RecordPatient", "userPassword": "ExampleQA-4729", "consentAccepted": True, "role": "patient"}
        patient = self.client.post("/api/register", json=account).json()
        with closing(self.backend.get_db()) as conn, conn:
            headers = {"Authorization": "Bearer " + self.backend.create_session(conn, patient["userId"])}
        self.assertEqual(self.client.post("/api/clinical/profile", headers=headers, json={"full_name": "Record Patient", "sex": "男", "age": "40 岁", "history": "Example"}).status_code, 200)
        body = {"medrecPatientId": patient["userId"], "medrecAbstract": "Medical test", "medrecState": "0", "medrecContent": "Example record"}
        self.assertEqual(self.client.post("/api/createMedicalRecord", json=body).status_code, 403)
        invitation = self.client.post("/api/clinical/patient-links", json={"account": account["userName"]}).json()
        self.assertEqual(self.client.post("/api/clinical/patient-links/" + invitation["link_id"] + "/decision", headers=headers, json={"accepted": True}).json()["state"], "approved")
        self.assertEqual(self.client.post("/api/createMedicalRecord", json={**body, "medrecState": "5"}).status_code, 422)
        result = self.client.post("/api/createMedicalRecord", json=body)
        self.assertEqual(result.json()["code"], 0, result.text)
        record_id = result.json()["medrecId"]
        self.assertEqual(self.client.post("/api/getMedicalRecords", headers=headers, json={}).json()["medicalRecords"][0]["medrecId"], record_id)
        update = {**body, "medrecId": record_id, "medrecContent": "Updated record"}
        self.assertEqual(self.client.post("/api/updateMedicalRecord", headers=headers, json=update).status_code, 403)
        self.assertEqual(self.client.post("/api/updateMedicalRecord", json=update).json()["code"], 0)
        detail = self.client.post("/api/getMedicalRecord", headers=headers, json={"medrecId": record_id}).json()["medicalRecord"]
        self.assertEqual(detail["medrecContent"], "Updated record")
        self.assertEqual(self.client.post("/api/deleteMedicalRecord", json={"medrecId": record_id}).json()["code"], 0)
        self.assertEqual(self.client.post("/api/getMedicalRecords", headers=headers, json={}).json()["medicalRecords"], [])

    def test_revocation_requires_admin_and_overrides_historical_medical_access(self):
        account = {"userName": "RevocationPatient", "userPassword": "ExampleQA-4729", "consentAccepted": True, "role": "patient"}
        patient_id = self.client.post("/api/register", json=account).json()["userId"]
        with closing(self.backend.get_db()) as conn, conn:
            patient_headers = {"Authorization": "Bearer " + self.backend.create_session(conn, patient_id)}
            conn.execute("INSERT INTO users (user_id,user_name,password,role,user_type) VALUES ('revoke-admin','Revoke Admin',?,'admin','admin')", (self.backend.hash_password("ExampleQA-4729"),))
            admin_headers = {"Authorization": "Bearer " + self.backend.create_session(conn, "revoke-admin")}
        profile = {"full_name": "小测试患者", "sex": "女", "age": "38 岁", "history": "合成病史"}
        self.assertEqual(self.client.post("/api/clinical/profile", headers=patient_headers, json=profile).status_code, 200)
        invite = self.client.post("/api/clinical/patient-links",json={"account":account["userName"]}).json()
        link_id = invite["link_id"]
        decision = "/api/clinical/patient-links/" + link_id + "/decision"
        self.assertEqual(self.client.post(decision,headers=patient_headers,json={"accepted":True}).json()["state"], "approved")
        screening = self.client.post("/api/clinical/requests", headers=patient_headers, json={
            "doctor_id": self.doctor_id, "complaint": "Synthetic complaint", "consentAccepted": True
        }).json()["request_id"]
        draft = self.submit(texts=["示例"], patientId=patient_id, requestId=screening)
        self.assertTrue(draft["data"]["cloud_authorized"])
        self.assertIsNotNone(self.client.post("/api/searchKnownPatients",json={"query":"小"}).json()["data"][0]["last_checked_at"])
        record_body = {"medrecPatientId": patient_id, "medrecAbstract": "Historic example", "medrecState": "0", "medrecContent": "Example"}
        record_id = self.client.post("/api/createMedicalRecord",json=record_body).json()["medrecId"]
        # A historic record without an explicit patient-link row is also a known patient.
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("DELETE FROM patient_links WHERE link_id=?", (link_id,))
        found = self.client.post("/api/searchKnownPatients",json={"query":"小"}).json()["data"]
        self.assertEqual(found[0]["patient_id"],patient_id)
        self.assertIsNotNone(found[0]["last_checked_at"])
        self.assertTrue(self.client.get("/api/clinical/patient-links").json()["data"][0]["can_revoke"])
        request = {"patient_id": patient_id, "reason": "合成解除申请"}
        self.assertEqual(self.client.post("/api/clinical/patient-links/revoke", headers=patient_headers, json=request).status_code, 403)
        transfer = self.client.post("/api/clinical/patient-links/revoke",json=request).json()
        self.assertEqual(transfer["state"],"revocation_pending")
        self.assertEqual(self.client.post("/api/clinical/patient-links/revoke",json=request).status_code,409)
        self.assertTrue(self.client.post("/api/searchKnownPatients",json={"query":"小"}).json()["data"])
        self.assertEqual(self.client.get("/api/clinical/admin/patient-link-revocations").status_code, 403)
        pending = self.client.get("/api/clinical/admin/patient-link-revocations",headers=admin_headers).json()["data"]
        self.assertEqual(pending[0]["revocation_id"],transfer["revocation_id"])
        action = "/api/clinical/admin/patient-link-revocations/" + transfer["revocation_id"] + "/decision"
        self.assertEqual(self.client.post(action,json={"approved":True}).status_code,403)
        self.assertEqual(self.client.post(action,headers=admin_headers,json={"approved":False}).json()["state"],"approved")
        second = self.client.post("/api/clinical/patient-links/revoke",json=request).json()
        action = "/api/clinical/admin/patient-link-revocations/" + second["revocation_id"] + "/decision"
        self.assertEqual(self.client.post(action,headers=admin_headers,json={"approved":True}).json()["state"],"revoked")
        self.assertEqual(self.client.post(action,headers=admin_headers,json={"approved":True}).status_code,409)
        self.assertEqual(self.client.post("/api/searchKnownPatients",json={"query":"小"}).json()["data"],[])
        self.assertEqual(self.client.post("/api/createMedicalRecord",json=record_body).status_code,403)
        self.assertEqual(self.client.post("/api/multimodalDiagnosisSubmitTask",json={"texts":["示例"],"patientId":patient_id}).status_code,403)
        archived = self.client.post("/api/getDiagnosisReportEvidence",json={"reportId":draft["taskId"]}).json()["data"]
        self.assertFalse(archived["cloud_authorized"])
        self.assertEqual(self.client.post("/api/reviewDiagnosisReport", json={
            "reportId": draft["taskId"], "mode": "deep", "consentAccepted": True,
        }).status_code, 403)
        self.assertEqual(self.client.get("/api/clinical/requests").json()["data"][0]["relationship_revoked"],1)
        self.assertEqual(self.client.post("/api/getMedicalRecord",headers=patient_headers,json={"medrecId":record_id}).json()["code"],0)
        reinvite = self.client.post("/api/clinical/patient-links",json={"account":account["userName"]}).json()
        self.assertEqual(reinvite["state"],"relink_pending")
        self.assertEqual(self.client.post("/api/searchKnownPatients",json={"query":""}).json()["data"],[])
        new_decision = "/api/clinical/patient-links/" + reinvite["link_id"] + "/decision"
        self.assertEqual(self.client.post(new_decision,headers=patient_headers,json={"accepted":True}).json()["state"],"approved")
        self.assertEqual(self.client.post("/api/searchKnownPatients",json={"query":"小"}).json()["data"][0]["patient_id"],patient_id)

    def test_knowledge_favorites_are_idempotent_and_match_search(self):
        self.assertEqual(self.client.post("/api/knowledge/favorite",json={"keId":"missing"}).status_code,404)
        entity = self.client.post("/api/knowledge/create",json={"keName":"Test knowledge","keAbstract":"Example","fileContent":"dGVzdA==","fileType":"text/plain"}).json()
        key = {"keId":entity["keId"]}
        for _ in range(2):
            self.assertTrue(self.client.post("/api/knowledge/favorite",json=key).json()["isFavorited"])
        search = self.client.post("/api/knowledge/search",json={"keyword":"Test"}).json()["entities"]
        self.assertTrue(search[0]["isFavorited"])
        self.assertEqual(search[0]["fileType"],"text/plain")
        self.assertEqual(self.client.get("/api/knowledge/favorites").json()["total"],1)
        self.assertFalse(self.client.post("/api/knowledge/unfavorite",json=key).json()["isFavorited"])
        self.assertEqual(self.client.get("/api/knowledge/favorites").json()["total"],0)
        self.assertFalse(self.client.post("/api/knowledge/search",json={"keyword":"Test"}).json()["entities"][0]["isFavorited"])

    def test_image_failure_cleans_up_and_does_not_save_report(self):
        def fail_after_reading(path, _, *, progress=None):
            self.assertTrue(Path(path).is_file())
            raise RuntimeError("simulated model failure")

        self.workflow.execute_workflow.side_effect = fail_after_reading
        result = self.submit(imageBase64=self.encoded_image)
        self.assertEqual(result["code"], 1)
        self.assertEqual(result["image_status"], "failed")
        self.assertEqual(self.counts(), (0, 0))
        self.assertEqual(list(self.image_root.iterdir()), [])

    def test_real_zero_score_is_retained_and_yolo_unavailable_is_explicit(self):
        self.workflow.execute_workflow.return_value = {
            "rule_based_nlp_layer": {},
            "llm_agent_consensus_layer": {},
            "image_ai_layer": {"resnet18_pneumonia_probability": "0%"},
            "yolo_layer": {"status": "unavailable", "boxes_count": 0},
        }
        result = self.submit(imageBase64=self.encoded_image)
        self.assertEqual(result["code"], 0)
        data = result["data"]
        self.assertEqual(data["resnet_score"], "0%")
        self.assertIs(data["pneumonia_detected"], False)
        self.assertEqual(data["image_status"], "analyzed")
        self.assertEqual(data["yolo_status"], "unavailable")
        self.assertIn("未提供结果", data["report_data"]["lesion_location"])
        report = data["report_data"]
        self.assertEqual(report["image_info"]["width"], 192)
        self.assertTrue(report["image_preview"].startswith("data:image/jpeg;base64,"))
        self.assertIn("0%", report["final_diagnosis"])
        reopened = self.client.post("/api/getDiagnosisReportEvidence", json={"reportId": result["taskId"]}).json()["data"]["report_data"]
        self.assertEqual(reopened["image_info"], report["image_info"])
        self.assertEqual(reopened["image_preview"], report["image_preview"])
        self.assertEqual(list(self.image_root.iterdir()), [])

    def test_status_endpoint_does_not_return_example_scores(self):
        response = self.client.post("/api/multimodalDiagnosisGetStatus", json={"taskId": "unknown"})
        self.assertIsNone(response.json()["taskResult"])
        self.assertNotEqual(response.json()["code"], 0)

    def test_ten_class_detection_keeps_non_pneumonia_findings_separate(self):
        fracture = dict(x1=20, y1=20, x2=60, y2=60, confidence=.8, class_id=6, class_name='Fracture', class_label='骨折')
        pneumothorax = {**fracture, "class_id": 9, "class_name": "Pneumothorax", "class_label": "气胸", "confidence": .7}
        nodule = {**fracture, "class_id": 8, "class_name": "Nodule", "class_label": "结节", "confidence": .2}
        complaint = "右胸撞击后突发胸痛、气短2天，否认发热。SpO2 95%，体温37.5℃。考虑气胸，既往肺结节。"
        self.workflow.execute_workflow.return_value = {
            'rule_based_nlp_layer': self.backend.rule_analyzer.analyze_symptoms(complaint),
            'image_ai_layer': {'resnet18_pneumonia_probability': '10%'},
            'yolo_layer': {'status': 'completed', 'boxes_count': 2, 'boxes': [fracture, pneumothorax],
                           'candidate_boxes': [nodule]},
        }
        result = self.submit(imageBase64=self.encoded_image, texts=[complaint], patient_history="既往肺气肿，已戒烟。")
        data = result['data']
        self.assertFalse(data['pneumonia_detected'])
        report = data['report_data']
        self.assertIn('骨折', report['lesion_location'])
        self.assertIn('气胸', report['image_findings'])
        self.assertIn('血氧饱和度 95%', report['text_summary'])
        rows = {row['class_name']: row for row in report['alignment']}
        self.assertEqual(rows['Fracture']['regular_count'], 1)
        self.assertIn('撞击', rows['Fracture']['context_terms'])
        self.assertIn('胸痛', rows['Pneumothorax']['context_terms'])
        self.assertEqual(rows['Pneumothorax']['text_status'], '主诉中待确认')
        self.assertEqual(rows['Nodule']['candidate_count'], 1)
        self.assertEqual(rows['Nodule']['regular_count'], 0)
        self.assertEqual(rows['Nodule']['text_status'], '既往或背景线索')
        self.assertEqual(rows['Emphysema']['text_status'], '既往或背景线索')
        self.assertTrue(any(card.get('source') == 'history' and card['title'] == '肺气肿' for card in data['evidence']))
        self.assertTrue(any(card['title'] == '急性胸部症状' for card in data['evidence']))
        self.assertTrue(any(card['kind'] == 'fusion' for card in data['evidence']))
        snapshot = self.client.post('/api/getDiagnosisReportEvidence', json={'reportId':result['taskId']}).json()['data']
        self.assertEqual(next(card['region'] for card in snapshot['evidence'] if card['id']=='I3'), fracture)
        self.assertEqual(snapshot['report_data']['alignment'], report['alignment'])
        self.assertEqual(snapshot['report_data']['text_summary'], report['text_summary'])
        pdf = self.client.post('/api/exportReportPDF', json={'reportId':result['taskId']})
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b'%PDF'))

    def test_text_only_semantic_evidence_and_primary_detector_fallback(self):
        result = self.submit(texts=["No fever or cough, but sudden chest pain with dyspnea for 2 days. Possible pneumothorax."])
        report = result["data"]["report_data"]
        self.assertIn("否认表述", report["text_summary"])
        self.assertIn("急性胸部症状", report["text_summary"])
        self.assertEqual(report["alignment"][0]["relation"], "仅文本线索（未上传胸片）")
        self.assertIsNone(result["data"]["resnet_score"])
        self.workflow.execute_workflow.return_value = {
            "rule_based_nlp_layer": {}, "image_ai_layer": {"resnet18_pneumonia_probability": None},
            "yolo_layer": {"status": "completed", "boxes": []},
        }
        fallback = self.submit(imageBase64=self.encoded_image)
        self.assertEqual(fallback["code"], 0)
        self.assertIsNone(fallback["data"]["pneumonia_detected"])
        self.assertIn("肺炎补充分支未提供分数", fallback["data"]["evidence_warning"])

    def test_patient_assistant_requires_patient_consent_and_limits_usage(self):
        endpoint = '/api/clinical/assistant'
        body = {'question':'如何准备检查？', 'cloudConsent':True}
        self.assertEqual(self.client.post(endpoint, json=body).status_code, 403)
        patient = self.client.post('/api/register', json={'userName':'AssistantPatient','userPassword':'ExampleQA-4729','consentAccepted':True,'role':'patient'}).json()
        with closing(self.backend.get_db()) as conn, conn:
            headers = {'Authorization':'Bearer ' + self.backend.create_session(conn, patient['userId'])}
        with patch.object(self.backend.llm_brain, 'api_key', 'test-only'), patch.object(self.backend.llm_brain, '_call_llm', return_value='模拟回答') as cloud:
            self.assertEqual(self.client.post(endpoint, headers=headers, json={**body,'cloudConsent':False}).status_code, 403)
            cloud.assert_not_called()
            for _ in range(10):
                response = self.client.post(endpoint, headers=headers, json=body)
                self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['data']['remaining'],0)
            self.assertEqual(self.client.post(endpoint, headers=headers, json=body).status_code, 429)
            self.assertEqual(cloud.call_count,10)

    def test_local_evidence_keeps_negation_and_sends_only_selected_fields(self):
        label = "仅本地保存的示例，否认发热，但咳嗽"
        with patch.object(self.backend.llm_brain, "review_evidence") as review:
            result = self.submit(texts=[label], patient_name="仅本地保存的人名")
            review.assert_not_called()
            evidence = result["data"]["evidence"]
            fever = next(item for item in evidence if item["title"] == "发热")
            self.assertEqual(fever["value"], "疑似否认")
            self.assertEqual(label[slice(*fever["span"])], "发热")
            self.assertTrue(any(item["title"] == "咳嗽" and item["value"] == "主诉中提到" for item in evidence))
            self.assertEqual(self.client.post("/api/reviewDiagnosisReport", json={
                "reportId": result["taskId"], "mode": "deep",
            }).status_code, 422)
            review.return_value = {"status": "completed", "results": [], "elapsed_ms": 5, "calls": 3}
            body = {"reportId": result["taskId"], "mode": "deep", "consentAccepted": True}
            first = self.client.post("/api/reviewDiagnosisReport", json=body).json()["data"]
            second = self.client.post("/api/reviewDiagnosisReport", json=body).json()["data"]
            self.assertFalse(first["cached"])
            self.assertTrue(second["cached"])
            review.assert_called_once()
            sent = review.call_args.args[0]
            self.assertNotIn("仅本地保存", str(sent))
            self.assertTrue(all("span" not in item for item in sent))
            saved = self.client.post("/api/getDiagnosisReportEvidence", json={"reportId": result["taskId"]}).json()["data"]
            self.assertEqual(saved["evidence"], evidence)
            self.assertTrue(saved["review"]["cached"])

    def test_cloud_modes_bound_call_counts_and_mark_partial_failure(self):
        evidence = [{"id": "I1", "kind": "image"}, {"id": "T1", "kind": "text"}]
        agent = MedicalAgentBrain(api_key="test-only")
        def response(instruction, _payload, **_options):
            import json
            citation = "T1" if "区分主诉" in instruction else "I1"
            return json.dumps({"summary": "示例", "limitation": "需复核", "evidence_ids": [citation]})
        with patch.object(agent, "_call_llm", side_effect=response) as call:
            self.assertEqual(agent.review_evidence(evidence, "quick")["calls"], 1)
            self.assertEqual(call.call_count, 1)
        with patch.object(agent, "_call_llm", side_effect=response) as call:
            deep = agent.review_evidence(evidence, "deep")
            self.assertEqual(deep["status"], "completed")
            self.assertEqual(call.call_count, 3)
            self.assertEqual(len(deep["results"]), 3)
        with patch.object(agent, "_call_llm", side_effect=lambda prompt, message, **options:
                          "" if "区分主诉" in prompt else response(prompt, message, **options)) as call:
            partial = agent.review_evidence(evidence, "deep")
            self.assertEqual(partial["status"], "partial")
            self.assertEqual(partial["results"][-1]["role"], "诊疗建议拟定")
            self.assertEqual(partial["results"][-1]["status"], "completed")
            self.assertEqual(call.call_count, 3)

    def test_cloud_review_includes_structured_medgemma_and_refreshes_legacy_draft(self):
        complaint = "Synthetic confidential note: cough"
        self.workflow.execute_workflow.return_value = {
            "rule_based_nlp_layer": self.backend.rule_analyzer.analyze_symptoms(complaint),
            "image_ai_layer": {"resnet18_pneumonia_probability": "48%"},
            "yolo_layer": {"status": "completed", "boxes": []},
        }
        local = {"status": "completed", "text": "FINDINGS: Right lung consolidation. No pleural effusion. "
                 "Identifier Synthetic Name 01234. Chief complaint: Pneumonia and a private comment."}
        with patch.object(self.backend, "review_locally", return_value=local) as local_review:
            result = self.submit(imageBase64=self.encoded_image, texts=[complaint], localMedGemma=True)
            self.assertEqual(len(local_review.call_args.args), 1)
        report_id = result["taskId"]
        card = next(item for item in result["data"]["evidence"] if item["id"] == "MG1")
        self.assertEqual(card["value"], "右侧肺实变（提示）；胸腔积液（描述未见）")

        legacy = {"status": "completed", "results": [], "calls": 3}
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("INSERT INTO diagnosis_reviews VALUES (?, 'deep', ?)", (report_id, json.dumps(legacy)))

        def cloud_response(prompt, payload, **_options):
            self.assertNotIn("Synthetic", payload)
            self.assertNotIn("01234", payload)
            self.assertNotIn("private comment", payload)
            self.assertNotIn("data:image", payload)
            cards = json.loads(payload)["evidence"]
            if "区分主诉中提到" in prompt:
                self.assertNotIn(card, cards)
                reference = next(item["id"] for item in cards if item["kind"] == "text")
            else:
                self.assertIn(card, cards)
                reference = "MG1"
            return json.dumps({"summary": "示例复核", "limitation": "请核对原片", "evidence_ids": [reference]})

        body = {"reportId": report_id, "mode": "deep", "consentAccepted": True}
        path = "/api/reviewDiagnosisReport"
        with patch.object(self.backend.llm_brain, "api_key", "test-only"), patch.object(
            self.backend.llm_brain, "_call_llm", side_effect=cloud_response,
        ) as call:
            self.assertEqual(self.client.post(path, json={**body, "consentAccepted": False}).status_code, 422)
            call.assert_not_called()
            fresh = self.client.post(path, json=body).json()["data"]
            cached = self.client.post(path, json=body).json()["data"]
            self.assertEqual(call.call_count, 3)
        self.assertEqual(fresh["status"], "completed")
        self.assertFalse(fresh["cached"])
        self.assertTrue(fresh["medgemma_included"])
        self.assertEqual(fresh["results"][-1]["evidence_ids"], ["MG1"])
        self.assertTrue(cached["cached"])
        self.assertTrue(cached["medgemma_included"])

    def test_cloud_paragraphs_have_valid_evidence_references(self):
        agent = MedicalAgentBrain(api_key="test-only")
        evidence = [{"id": "I1", "kind": "image"}, {"id": "T1", "kind": "text"}]
        response = {"paragraphs": [
            {"title": "模型输出", "text": "请由医生核对模型分数。", "evidence_ids": ["I1"]},
            {"title": "主诉", "text": "核对主诉中的症状。", "evidence_ids": ["T1"]},
            {"title": "无效引用", "text": "无效引用不应显示。", "evidence_ids": ["missing"]},
        ], "limitation": "核对原片和主诉"}
        with patch.object(agent, "_call_llm", return_value=json.dumps(response)):
            result = agent.review_evidence(evidence, "quick")
        role = result["results"][0]
        self.assertEqual(result["status"], "completed")
        self.assertEqual([p["evidence_ids"] for p in role["paragraphs"]], [["I1"], ["T1"]])
        self.assertEqual(role["evidence_ids"], ["I1", "T1"])

    def test_review_job_stream_resumes_and_reuses_the_completed_result(self):
        report_id = self.submit(texts=["否认发热，伴咳嗽"])["taskId"]
        result = {"status": "completed", "results": [], "elapsed_ms": 10, "calls": 3}
        body = {"reportId": report_id, "mode": "deep", "consentAccepted": True}
        with patch.object(self.backend.llm_brain, "review_evidence", return_value=result) as mock_review:
            self.assertEqual(self.client.get(f"/api/diagnosisReviewJobs/{report_id}/deep/events").status_code, 404)
            queued = self.client.post("/api/diagnosisReviewJobs", json=body)
            self.assertEqual(queued.status_code, 202)
            self.assertEqual(queued.json()["data"]["stage"], "specialists")
            stream = self.client.get(f"/api/diagnosisReviewJobs/{report_id}/deep/events")
            self.assertIn("text/event-stream", stream.headers["content-type"])
            events = [json.loads(line[5:]) for line in stream.text.splitlines() if line.startswith("data:")]
            versioned = {**result, "patient_draft_version": self.backend.PATIENT_DRAFT_VERSION}
            self.assertEqual(events[-1]["result"], {**versioned, "cached": False})
            cached = self.client.post("/api/diagnosisReviewJobs", json=body).json()["data"]
            self.assertEqual(cached["result"], {**versioned, "cached": True})
            mock_review.assert_called_once()

    def test_deep_review_retains_plain_language_directions_and_next_steps(self):
        evidence = [{"id": "I3", "kind": "image"}, {"id": "T1", "kind": "text"}, {"id": "RF", "kind": "fusion"}]
        agent = MedicalAgentBrain(api_key="test-only")

        def response(prompt, _payload, **_options):
            text_role = "区分主诉中提到" in prompt
            fields = {"summary": "有需要核对的影像线索。", "limitation": "请结合原片。", "evidence_ids": ["T1" if text_role else "I3"]}
            if "patient_next_steps" in prompt:
                fields.update(patient_summary="胸片上有一处需要进一步核对的影子。",
                              patient_directions="医生会结合症状核对影子可能的原因。",
                              patient_next_steps="带上这次胸片和旧片，记录咳嗽持续多久及是否发热，复诊时一并告诉医生。")
            return json.dumps(fields)

        with patch.object(agent, "_call_llm", side_effect=response) as call:
            result = agent.review_evidence(evidence, "deep")
        self.assertEqual(call.call_count, 3)
        summary = result["results"][-1]
        self.assertIn("需要进一步核对的影子", summary["patient_summary"])
        self.assertIn("可能的原因", summary["patient_directions"])
        self.assertIn("带上这次胸片和旧片", summary["patient_next_steps"])

    def test_care_update_uses_current_assessment_and_prior_evidence_without_changing_report(self):
        report_id = self.submit(texts=["仅本机保留的原始主诉，咳嗽三天"], patient_name="示例患者", patient_age="44")['taskId']
        previous = {"status": "completed", "results": [{"role": "汇总角色", "status": "completed",
                                                       "patient_next_steps": "既往建议记录咳嗽。"}]}
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("INSERT INTO diagnosis_reviews VALUES (?, 'deep', ?)", (report_id, json.dumps(previous)))
        body = {"reportId": report_id, "expectedVersion": 0, "conclusion": "原因尚待明确",
                "advice": "医师保留复诊安排", "followup": "示例患者新增复查资料，联系电话 13812345678", "consentAccepted": True}
        path = "/api/clinical/report-advice-update"
        expected = {"patient_next_steps": "复诊时带上新旧检查资料。", "update_note": "加入了新资料。"}

        def cloud_response(_prompt, payload, **_options):
            context = json.loads(payload)
            if context["clinician_assessment"] == "成人社区获得性肺炎":
                self.assertTrue(all(item["source"] == "NICE NG250" for item in context["guideline_references"]))
                self.assertTrue(context["guideline_references"])
            else:
                self.assertEqual(context["clinician_assessment"], "原因尚待明确")
                self.assertEqual(context["guideline_references"], [])
            self.assertIn("新增复查资料", context["followup_information"])
            self.assertEqual(context["current_report_text"]["advice"], "医师保留复诊安排")
            self.assertEqual(context["initial_ai_draft"]["patient_next_steps"], "既往建议记录咳嗽。")
            self.assertTrue(any(card["title"] == "咳嗽" for card in context["screening_evidence"]))
            for value in ("仅本机保留的原始主诉", "示例患者", "13812345678"):
                self.assertNotIn(value, payload)
            return json.dumps(expected)

        with patch.object(self.backend.llm_brain, "api_key", "test-only"), patch.object(
            self.backend.llm_brain, "_call_llm", side_effect=cloud_response,
        ) as call:
            self.assertEqual(self.client.post(path, json={**body, "consentAccepted": False}).status_code, 422)
            self.assertEqual(self.client.post(path, json={**body, "expectedVersion": 1}).status_code, 409)
            self.assertEqual(self.client.post(path, json=body).json()["data"], expected)
            confirmed = self.client.post(path, json={**body, "conclusion": "成人社区获得性肺炎"})
            self.assertEqual(confirmed.json()["data"], expected)
            self.assertEqual(call.call_count, 2)
        report = self.client.post("/api/getDiagnosisReportEvidence", json={"reportId": report_id}).json()["data"]
        self.assertIsNone(report["publication"])
        self.assertIsNone(report["care_draft"])

    def test_care_update_accepts_cloud_lists_and_reports_provider_failures(self):
        report_id = self.submit(texts=["测试主诉"], patient_name="示例患者")["taskId"]
        path = "/api/clinical/report-advice-update"
        body = {"reportId": report_id, "expectedVersion": 0, "conclusion": "原因待明确", "consentAccepted": True}

        def cloud_reply(content, finish_reason="stop"):
            return Mock(status_code=200, **{"json.return_value": {"choices": [
                {"message": {"content": content}, "finish_reason": finish_reason},
            ]}})

        expected_steps = ["复诊时带上新旧检查资料。", "记录症状变化。"]
        draft = {"patient_summary": "检查原因待明确。", "patient_next_steps": expected_steps}
        replies = [
            (Mock(status_code=429), 503, "限流"),
            (ReadTimeout(), 504, "超时"),
            (cloud_reply(None), 502, "没有返回草稿内容"),
            (cloud_reply('{"patient_next_steps":', "length"), 502, "被截断"),
            (cloud_reply("纯文本回应"), 502, "格式异常"),
            (cloud_reply('{"patient_summary":"原因待明确。"}'), 502, "缺少患者下一步建议"),
        ]
        with (
            patch.object(self.backend.llm_brain, "api_key", "test-only"),
            patch.object(self.backend.llm_brain, "base_url", "https://api.siliconflow.cn/v1"),
            patch("modules.diagnosis_engine.agents.requests.post") as call,
        ):
            for reply, status, message in replies:
                with self.subTest(message=message):
                    call.side_effect = [reply]
                    response = self.client.post(path, json=body)
                    self.assertEqual(response.status_code, status)
                    self.assertIn(message, response.json()["detail"])
            call.side_effect = [cloud_reply(f"更新如下\n```JSON\n{json.dumps(draft)}\n```")]
            response = self.client.post(path, json=body)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["data"], {**draft, "patient_next_steps": "\n".join(expected_steps)})
            self.assertEqual(call.call_args.kwargs["json"]["response_format"], {"type": "json_object"})
            self.assertEqual(call.call_args.kwargs["proxies"], {"no_proxy": "api.siliconflow.cn"})

    def test_history_can_paginate_and_read_an_archived_report(self):
        report_id = self.submit(texts=["示例"], patient_name="示例患者")["taskId"]
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("UPDATE diagnosis_reports SET analysis_details = NULL, draft_content = NULL WHERE report_id = ?",
                         (report_id,))
        self.submit(texts=["第二条示例"], patient_name="示例患者")
        suggestions = self.client.post("/api/searchKnownPatients", json={"query": "示例"}).json()
        self.assertEqual(suggestions["data"], [])
        self.assertEqual(len(suggestions["historical"]), 1)
        self.assertEqual(suggestions["historical"][0]["patient_name"], "示例患者")
        self.assertNotIn("patient_id", suggestions["historical"][0])
        first = self.client.post("/api/getDiagnosisReports", json={"query": "示例患者", "page": 1, "limit": 1}).json()
        second = self.client.post("/api/getDiagnosisReports", json={"query": "示例患者", "page": 2, "limit": 1}).json()
        self.assertEqual(first["total"], 2)
        self.assertNotEqual(first["data"][0]["report_id"], second["data"][0]["report_id"])
        snapshot = self.client.post("/api/getDiagnosisReportEvidence", json={"reportId": report_id}).json()["data"]
        self.assertEqual(snapshot["evidence"], [])
        self.assertFalse(snapshot["can_associate"])
        self.assertEqual(snapshot["report_data"]["symptoms_text"], "示例")

    def test_heatmap_reuses_boxes_without_running_detector_again(self):
        detector = PneumoniaDetector.__new__(PneumoniaDetector)
        detector.is_ready = True
        detector.model = Mock(return_value=[])
        path = Path(self.image_root.parent) / "synthetic.jpg"
        image = Image.new('RGB', (192, 144), 'gray')
        exif = image.getexif()
        exif[274] = 6
        image.save(path, exif=exif)
        result = detector.detect_and_draw(str(path))
        detector.generate_heatmap_from_boxes(str(path), result["boxes"])
        detector.model.assert_called_once()
        self.assertEqual(detector.model.call_args.args[0].shape, (144, 192, 3))

    def test_yolo_separates_regular_boxes_from_low_confidence_candidates(self):
        import torch
        detector = PneumoniaDetector.__new__(PneumoniaDetector)
        detector.is_ready = True
        high = Mock(xyxy=[torch.tensor([10,10,100,100])],conf=[torch.tensor(.5)])
        low = Mock(xyxy=[torch.tensor([100,100,160,160])],conf=[torch.tensor(.2)])
        high.cls = [torch.tensor(2)]
        low.cls = [torch.tensor(9)]
        detector.model = Mock(return_value=[Mock(boxes=[high,low], names={2:'Consolidation',9:'Pneumothorax'})])
        path = Path(self.image_root.parent) / 'candidate-test.png'
        path.write_bytes(base64.b64decode(self.encoded_image.split(',',1)[1]))
        result=detector.detect_and_draw(str(path))
        self.assertEqual(result['count'],1)
        self.assertEqual(len(result['candidate_boxes']),1)
        self.assertEqual(result['boxes'][0]['class_label'], '肺实变')
        self.assertEqual(result['candidate_boxes'][0]['class_label'], '气胸')
        self.assertTrue(result['annotated_image'].startswith('data:image/png;base64,'))
        self.assertTrue(result['candidate_image'].startswith('data:image/png;base64,'))
        detector.model.assert_called_once()
        self.assertEqual(detector.model.call_args.kwargs['conf'],.15)

    def test_text_only_cloud_retry_does_not_claim_an_image_was_analyzed(self):
        agent = MedicalAgentBrain(api_key="test-only")
        with patch.object(agent, "_call_llm", side_effect=["mock symptom analysis", "[]"]) as cloud:
            self.assertEqual(agent.run_joint_consultation(None, "示例"), {})
        self.assertEqual(cloud.call_count, 2)
        self.assertIn("未上传胸片", cloud.call_args.args[1])
