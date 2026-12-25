"""Run the full clinical workflow with real model weights and a ChestX-Det10 subset."""
import argparse
import base64
import json
import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient


def selected_samples(dataset, limit):
    annotations = json.loads((dataset.parent / 'test.json').read_text(encoding='utf-8'))
    empty = next((item for item in annotations if not item['syms']), None)
    selected = [empty] if empty else []
    categories = sorted({label for item in annotations for label in item['syms']})
    for category in categories:
        item = next((item for item in annotations if category in item['syms'] and item not in selected), None)
        if item:
            selected.append(item)
    for item in annotations:
        if len(selected) >= limit:
            break
        if item not in selected:
            selected.append(item)
    return selected[:limit]


def run(dataset, limit, cloud_mode):
    root = Path(__file__).resolve().parents[1]
    password = 'Smoke-' + secrets.token_urlsafe(16)
    with TemporaryDirectory(prefix='clinical-smoke-', dir=root) as directory:
        os.environ.update(MMADS_DB_PATH=str(Path(directory) / 'test.sqlite'), MMADS_ADMIN_USERNAME='Smoke Admin',
                          MMADS_ADMIN_PASSWORD=password, YOLO_AUTOINSTALL='false')
        import main

        main.IMAGE_TEMP_ROOT = Path(directory) / 'uploads'
        with TestClient(main.app) as client:
            def post(path, payload, headers=None, expected=200):
                response = client.post('/api/' + path, json=payload, headers=headers)
                assert response.status_code == expected, (path, response.status_code, response.text[:300])
                if expected != 200:
                    return response
                body = response.json()
                assert body['code'] == 0, (path, body.get('msg'))
                return body

            def login(name):
                data = post('loginVerification', {'userLoginKey': name, 'userPassword': password})['data']
                return data, {'Authorization': 'Bearer ' + data['accessToken']}

            def register(name, role):
                result = post('register', {'userName': name, 'userPassword': password, 'consentAccepted': True, 'role': role})
                data, headers = login(name)
                assert data['needsProfile'] and data['role'] == result['role']
                return result['userId'], headers

            _, admin = login('Smoke Admin')
            doctor_id, doctor = register('Smoke Doctor', 'doctor')
            patient_id, patient = register('Smoke Patient', 'patient')
            _, outsider = register('Smoke Other Patient', 'patient')
            post('multimodalDiagnosisSubmitTask', {'texts': ['example']}, doctor, 403)
            post('clinical/doctor-profile', {'full_name': 'Smoke Clinician', 'hospital': 'Demo Hospital',
                 'department': 'Respiratory', 'professional_title': 'Demo', 'license_number': 'SYNTHETIC-QA'}, doctor)
            credentials = client.get('/api/clinical/admin/doctor-profile/' + doctor_id, headers=admin).json()['data']
            post('clinical/admin/approve-doctor', {'userId': doctor_id, 'verified': True,
                 'profileUpdatedAt': credentials['updated_at']}, admin)
            doctor_info, doctor = login('Smoke Doctor')
            assert doctor_info['role'] == 'doctor' and not doctor_info['needsProfile']
            post('clinical/profile', {'full_name': 'Smoke Patient', 'sex': '男', 'age': '45 岁'}, patient)
            patient_info, patient = login('Smoke Patient')
            assert patient_info['role'] == 'patient' and not patient_info['needsProfile']
            assert client.get('/api/clinical/onboarding', headers=patient).json()['complete']
            print('ONBOARDING_AND_APPROVAL_OK', flush=True)

            cases = selected_samples(dataset, limit)
            reports = []
            cloud_ok = not cloud_mode
            for index, item in enumerate(cases):
                filename = item['file_name']
                image = 'data:image/png;base64,' + base64.b64encode((dataset / filename).read_bytes()).decode('ascii')
                complaint = '否认发热、咳嗽，不伴有胸痛。' if index == 0 else '咳嗽 3 天，体温 38.5℃，否认胸痛。'
                request_id = post('clinical/requests', {'doctor_id': doctor_id, 'complaint': complaint, 'imageBase64': image,
                                  'consentAccepted': True}, patient)['request_id']
                detail = client.get('/api/clinical/requests/' + request_id, headers=doctor).json()['data']
                assert detail['imageBase64'] == image
                quality = post('clinical/check-image', {'imageBase64': detail['imageBase64']}, doctor)['data']
                result = post('multimodalDiagnosisSubmitTask', {'requestId': request_id, 'texts': [detail['complaint']],
                              'imageBase64': detail['imageBase64'], 'confirmedChestXray': True}, doctor)
                data, report_id = result['data'], result['taskId']
                assert data['image_status'] == 'analyzed' and data['yolo_status'] == 'completed', filename
                assert data['report_data']['image_info']['sha256'] == quality['sha256']
                assert data['report_data']['doctor_name'] == 'Smoke Clinician'
                assert data['assigned_patient_id'] == patient_id
                assert data['cloud_authorized']
                assert data['model_versions']['resnet18_sha256'] and data['model_versions']['yolo_sha256']
                alignment = data['report_data']['alignment']
                assert sum(row['regular_count'] for row in alignment) == len(data['yolo_boxes'])
                assert sum(row['candidate_count'] for row in alignment) == len(data['candidate_boxes'])
                assert data['report_data']['text_summary']
                reopened = post('getDiagnosisReportEvidence', {'reportId':report_id}, doctor)['data']
                assert reopened['report_data']['alignment'] == alignment
                assert reopened['report_data']['text_summary'] == data['report_data']['text_summary']
                assert client.post('/api/exportReportPDF', headers=patient, json={'reportId':report_id}).status_code == 404
                print('CASE', filename, 'labels=', ','.join(sorted(set(item['syms']))) or 'unannotated',
                      'score=', data['resnet_score'], 'boxes=', len(data['yolo_boxes']),
                      'candidates=', len(data['report_data'].get('candidate_boxes', [])),
                      'detected_classes=', ','.join(row['class_name'] for row in alignment if row['regular_count']) or 'none',
                      'attention=', bool(data['report_data'].get('attention_image')),
                      'warnings=', len(quality['quality']['warnings']), flush=True)
                if index == 0 and cloud_mode:
                    if main.llm_brain.api_key:
                        body = {'reportId': report_id, 'mode': cloud_mode, 'consentAccepted': True}
                        queued = post('diagnosisReviewJobs', body, doctor, 202)
                        assert queued.json()['data']['status'] == 'running'
                        stream = client.get(f'/api/diagnosisReviewJobs/{report_id}/{cloud_mode}/events', headers=doctor)
                        assert stream.status_code == 200
                        events = [json.loads(line[5:]) for line in stream.text.splitlines() if line.startswith('data:')]
                        response = events[-1]['result']
                        print('CLOUD', response['status'], 'calls=', response.get('calls'), 'elapsed_ms=', response.get('elapsed_ms'), flush=True)
                        print('CLOUD_PARAGRAPHS', [len(role.get('paragraphs', [])) for role in response.get('results', [])], flush=True)
                        cloud_ok = response['status'] == 'completed'
                        if cloud_ok:
                            cached = post('reviewDiagnosisReport', body, doctor)['data']
                            assert cached['cached']
                    else:
                        print('CLOUD_NOT_CONFIGURED', flush=True)
                publication = post('associateDiagnosisReport', {'reportId':report_id,'patientId':patient_id,
                                   'confirmed':True,'conclusion':'Synthetic workflow verification','advice':'QA only','expectedVersion':0}, doctor)
                assert publication['version'] == 1
                pdf = client.post('/api/exportReportPDF', json={'reportId':report_id,'version':1}, headers=patient)
                assert pdf.status_code == 200 and pdf.content.startswith(b'%PDF')
                assert client.post('/api/exportReportPDF', json={'reportId':report_id,'version':1}, headers=outsider).status_code == 404
                reports.append(report_id)
            visible = client.get('/api/clinical/published', headers=patient).json()['data']
            assert len(visible) == len(reports)
            histories = client.get('/api/clinical/published', params={'patient_id':patient_id}, headers=doctor).json()['data']
            assert len(histories) == len(reports) and all(row['image_preview'] for row in histories)
            assert not client.get('/api/clinical/published', headers=outsider).json()['data']
            assert all(row['state'] == 'published' for row in client.get('/api/clinical/requests', headers=patient).json()['data'])
            assert len(post('getMedicalRecords', {}, patient)['medicalRecords']) == len(reports)
            print('FULL_WORKFLOW_OK', len(reports), 'reports and PDFs; patient isolation verified', flush=True)
            assert cloud_ok, 'Local workflow complete; cloud review incomplete'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path, help='ChestX-Det10 test_data directory')
    parser.add_argument('--limit', type=int, default=12)
    parser.add_argument('--cloud', choices=['quick', 'deep'], help='Use the configured cloud API for the first report')
    args = parser.parse_args()
    if args.limit < 1:
        parser.error('--limit must be positive')
    run(args.dataset, args.limit, args.cloud)
