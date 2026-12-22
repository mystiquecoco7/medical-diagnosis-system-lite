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

    def test_patient_request_consent_and_role_boundaries(self):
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
        self.assertEqual(self.client.post("/api/reviewDiagnosisReport", json=body).status_code, 403)
        self.assertEqual(self.client.post(f"/api/clinical/requests/{request_id}/consent", headers=patient_headers, json={"cloudConsent": True}).status_code, 200)
        with patch.object(self.backend.llm_brain, "review_evidence", return_value={"status": "completed", "results": [], "elapsed_ms": 1, "calls": 1}) as review:
            self.assertEqual(self.client.post("/api/reviewDiagnosisReport", json=body).status_code, 200)
            self.assertNotIn('更新的健康史', str(review.call_args.args[0]))
            self.assertNotIn('示例患者实名', str(review.call_args.args[0]))
        self.assertEqual(self.client.post(f"/api/clinical/requests/{request_id}/consent", headers=patient_headers, json={"cloudConsent": False}).status_code, 200)
        self.assertEqual(self.client.post("/api/reviewDiagnosisReport", json=body).status_code, 403)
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

    def test_image_failure_cleans_up_and_does_not_save_report(self):
        def fail_after_reading(path, _):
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
            self.assertEqual(partial["results"][-1]["status"], "skipped")
            self.assertEqual(call.call_count, 2)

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
            self.assertEqual(events[-1]["result"], {**result, "cached": False})
            cached = self.client.post("/api/diagnosisReviewJobs", json=body).json()["data"]
            self.assertEqual(cached["result"], {**result, "cached": True})
            mock_review.assert_called_once()

    def test_history_can_paginate_and_read_an_archived_report(self):
        report_id = self.submit(texts=["示例"], patient_name="示例患者")["taskId"]
        with closing(self.backend.get_db()) as conn, conn:
            conn.execute("UPDATE diagnosis_reports SET analysis_details = NULL, draft_content = NULL WHERE report_id = ?",
                         (report_id,))
        self.submit(texts=["第二条示例"], patient_name="示例患者")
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
        path = Path(self.image_root.parent) / "synthetic.png"
        path.write_bytes(base64.b64decode(self.encoded_image.split(",", 1)[1]))
        result = detector.detect_and_draw(str(path))
        detector.generate_heatmap_from_boxes(str(path), result["boxes"])
        detector.model.assert_called_once()

    def test_text_only_cloud_retry_does_not_claim_an_image_was_analyzed(self):
        agent = MedicalAgentBrain(api_key="test-only")
        with patch.object(agent, "_call_llm", side_effect=["mock symptom analysis", "[]"]) as cloud:
            self.assertEqual(agent.run_joint_consultation(None, "示例"), {})
        self.assertEqual(cloud.call_count, 2)
        self.assertIn("未上传胸片", cloud.call_args.args[1])
