"""Real sklearn fit/save/load tests on synthetic data in temporary directories."""
import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

parser=argparse.ArgumentParser()
parser.add_argument('--deps',type=Path)
args,remaining=parser.parse_known_args()
if args.deps:
    sys.path.insert(0,str(args.deps))
ROOT=Path(__file__).resolve().parents[1]/'pbl4-face-ai'
sys.path.insert(0,str(ROOT))
import joblib
import numpy as np
import sklearn
from src.status_dataset import SequenceCollector,StatusDataset,encode_dataset
from src.status_training import train
from src.status_model import load_status_model
from src.sequence_features import LABELS,FEATURE_NAMES
from src.predict_status import StatusPredictor,probabilities,run_status_test
from uuid import uuid4


def observation(ear=.3,pitch=180):
    return dict(ear=ear,mar=.1,pitch=pitch,yaw=0,roll=0)


def synthetic_rows(subjects=6):
    rows=[]
    for person in range(subjects):
        session=str(uuid4())
        for label,ear in zip(LABELS,(.32,.2,.1)):
            for repeat in range(4):
                collector=SequenceCollector(f'P{person:02}',session)
                collector.start(label)
                collector.observe(observation(ear,179),0,'2026-10-20T10:00:00+07:00')
                collector.observe(observation(ear+.001*repeat,180),.31)
                rows.append(collector.observe(observation(ear,-179),.62))
    return rows


class TrainingTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(prefix='pbl4-training-test-')
        self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name)
        self.csv=self.root/'dataset.csv'
        self.model=self.root/'model.pkl'
        self.csv.write_bytes(encode_dataset(synthetic_rows()))

    def fit(self):
        return train(self.csv,self.model)

    def test_real_fit_artifact_provenance_disjoint_subjects_and_load(self):
        raw=self.csv.read_bytes()
        metadata=self.fit()
        model,saved=load_status_model(self.model)
        self.assertEqual(saved,metadata)
        self.assertEqual(saved['dataset_sha256'],hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.csv.read_bytes(),raw)
        self.assertEqual(saved['feature_names'],FEATURE_NAMES)
        self.assertFalse(set(saved['train_subjects'])&set(saved['test_subjects']))
        self.assertFalse(set(saved['train_sessions'])&set(saved['test_sessions']))
        self.assertEqual(set(saved['test_class_counts']),set(LABELS))
        self.assertEqual((saved['train_rows'],saved['test_rows']),(48,24))
        self.assertEqual(len(model.predict_proba([[.3,.3,.1,.1,2,0,0]])[0]),3)
        self.assertEqual(saved['versions']['sklearn'],sklearn.__version__)
        json.dumps(saved,allow_nan=False)

    def test_same_seed_is_reproducible_and_session_scope_is_explicit(self):
        first=self.fit()
        second=self.fit()
        self.assertEqual(first['test_subjects'],second['test_subjects'])
        self.assertEqual(first['confusion_matrix'],second['confusion_matrix'])
        rows=synthetic_rows(2)
        for row in rows:
            row['subject_id']='SamePerson'
        self.csv.write_bytes(encode_dataset(rows))
        before=self.model.read_bytes()
        with self.assertRaises(ValueError):
            self.fit()
        self.assertEqual(self.model.read_bytes(),before)
        metadata=train(self.csv,self.model,split='session')
        self.assertEqual(metadata['evaluation_scope'],'held_out_sessions_not_new_people')
        self.assertEqual(metadata['train_subjects'],metadata['test_subjects'])
        self.assertFalse(set(metadata['train_sessions'])&set(metadata['test_sessions']))

    def test_write_failure_and_invalid_csv_keep_previous_artifact(self):
        self.fit()
        before=self.model.read_bytes()
        with patch('src.status_training.atomic_write',side_effect=OSError('injected save failure')):
            with self.assertRaises(OSError):
                self.fit()
        self.assertEqual(self.model.read_bytes(),before)
        for invalid in (b'min_ear,label\n.3,Normal\n',encode_dataset(synthetic_rows(1))):
            self.csv.write_bytes(invalid)
            with self.assertRaises(ValueError):
                self.fit()
            self.assertEqual(self.model.read_bytes(),before)
        load_status_model(self.model)

    def test_legacy_and_incompatible_artifacts_are_rejected(self):
        self.fit()
        artifact=joblib.load(self.model)
        invalid=self.root/'invalid.pkl'
        joblib.dump(artifact['model'],invalid)
        with self.assertRaises(ValueError):
            load_status_model(invalid)
        for key,value in (('feature_names',list(reversed(FEATURE_NAMES))),('feature_schema','old'),
                          ('interval_ms',30),('classes',['Normal']),('versions',{'sklearn':'0.0'})):
            bad=dict(artifact,metadata=dict(artifact['metadata'],**{key:value}))
            joblib.dump(bad,invalid)
            with self.assertRaises(ValueError):
                load_status_model(invalid)

    def test_predictor_uses_validated_bundle_and_same_temporal_features(self):
        self.fit()
        closed=[]
        extractor=types.SimpleNamespace(extract_features=lambda frame:observation(),close=lambda:closed.append(True))
        now=[0]
        predictor=StatusPredictor(model_path=self.model,extractor=extractor,clock=lambda:now[0])
        try:
            self.assertTrue(predictor.predict_status_detailed([object()]*3)['is_valid'])
            self.assertFalse(predictor.predict_frame(object())['is_valid'])
            now[0]=.1
            self.assertFalse(predictor.predict_frame(object())['is_valid'])
            now[0]=.3
            self.assertFalse(predictor.predict_frame(object())['is_valid'])
            now[0]=.6
            result=predictor.predict_frame(object())
            self.assertTrue(result['is_valid'])
            self.assertIn(result['status'],LABELS)
            now[0]=2
            self.assertFalse(predictor.predict_frame(object())['is_valid'])
            self.assertEqual(len(predictor.feature_buffer),1)
            extractor.extract_features=lambda frame:None
            self.assertFalse(predictor.predict_frame(object())['is_valid'])
            self.assertFalse(predictor.feature_buffer)
        finally:
            predictor.close()
        self.assertEqual(closed,[True])

    def test_whole_probability_vector_must_be_valid(self):
        for values in ([.8,.4,-.2],[.6,.6,.6],[.5,float('nan'),.5],[.8,.2]):
            model=types.SimpleNamespace(predict_proba=lambda rows:[values])
            with self.assertRaises(ValueError):
                probabilities(model,[0]*7,list(LABELS))

    def test_cli_invalid_dataset_returns_nonzero_without_changing_model(self):
        self.fit()
        before=self.model.read_bytes()
        self.csv.write_bytes(b'min_ear,label\n.3,Normal\n')
        env=dict(os.environ,PYTHONPATH=str(args.deps)+os.pathsep+str(ROOT))
        flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
        result=subprocess.run([sys.executable,'-B',str(ROOT/'src/train_rf.py'),'--data',str(self.csv),'--output',str(self.model)],
                              env=env,capture_output=True,timeout=20,creationflags=flags)
        self.assertEqual(result.returncode,1,result.stderr.decode(errors='replace'))
        self.assertIn(b'Train failed',result.stderr)
        self.assertEqual(self.model.read_bytes(),before)


class StatusPreviewRuntimeTests(unittest.TestCase):
    def test_web_kiosk_attendance_uses_ai1_without_starting_sensor_simulation(self):
        web_root = ROOT.parent / 'DoAn_ChamCong_AI'
        routes = (web_root / 'index.php').read_text(encoding='utf-8')
        controller = (web_root / 'Controller' / 'KioskController.php').read_text(encoding='utf-8')
        service = (web_root / 'Service' / 'KioskAttendanceService.php').read_text(encoding='utf-8')

        self.assertIn("$action === 'kiosk_recognition_start' && $method === 'POST'", routes)
        self.assertIn('$this->ai->startRecognitionSession()', controller)
        self.assertIn("'recognitionSessionStatus'", service)
        self.assertIn('recordFromRecognitionSession', controller)
        self.assertNotIn('/api/iot/start', service)
        self.assertNotIn('MockHardwareController', service)

    def test_camera_attendance_keys_do_not_trigger_mock_sensor_values(self):
        import demo_unified_iot as demo
        from unified_engine import SessionState
        engine=unittest.mock.Mock()
        engine.update.return_value={'state':SessionState.IDLE}
        frame=np.zeros((16,16,3),np.uint8)
        camera=types.SimpleNamespace(isOpened=lambda:True,set=lambda *args:None,
            read=lambda:(True,frame),release=unittest.mock.Mock())
        ui=types.SimpleNamespace(CAP_PROP_FRAME_WIDTH=3,CAP_PROP_FRAME_HEIGHT=4,WINDOW_NORMAL=0,WND_PROP_VISIBLE=1,
            namedWindow=lambda *args:None,resizeWindow=lambda *args:None,resize=lambda *args:frame,
            imshow=lambda *args:None,waitKey=unittest.mock.Mock(side_effect=[ord('2'),ord('3'),ord('1'),ord('q')]),
            getWindowProperty=lambda *args:1,destroyAllWindows=unittest.mock.Mock())
        with patch.object(sys,'argv',['demo_unified_iot.py','--camera-only','--once']),patch.object(demo,'cv2',ui),patch.object(demo,'open_camera',return_value=camera),patch.object(demo,'UnifiedAttendanceEngine',return_value=engine) as factory,patch.object(demo,'MockHardwareController') as hardware,patch.object(demo,'draw_hud',return_value=frame):
            demo.main()
        self.assertTrue(factory.call_args.kwargs['camera_only'])
        self.assertFalse(factory.call_args.kwargs['face_only'])
        engine.start_session.assert_called_once_with()
        hardware.return_value.trigger_normal.assert_not_called()
        hardware.return_value.trigger_warning.assert_not_called()
        hardware.return_value.trigger_danger.assert_not_called()
        engine.close.assert_called_once()
        camera.release.assert_called_once()

    def run_preview(self, available, keys, *, closed_window=False):
        state={'reset':0,'predicted':0,'released':False,'closed':False,'destroyed':False,'shown':0}
        frames=iter(available)
        keyboard=iter(keys)
        times=iter([0,5,10,15])
        class Camera:
            def read(self):
                ok=next(frames,False)
                return ok,np.zeros((16,16,3),np.uint8) if ok else None
            def release(self): state['released']=True
        class Predictor:
            def reset(self): state['reset']+=1
            def predict_frame(self,frame):
                state['predicted']+=1
                return {'status':'Normal'}
            def close(self): state['closed']=True
        ui=types.SimpleNamespace(FONT_HERSHEY_SIMPLEX=1,putText=lambda *args:None,
            imshow=lambda *args:state.update(shown=state['shown']+1),waitKey=lambda delay:next(keyboard),
            destroyAllWindows=lambda:state.update(destroyed=True),WND_PROP_VISIBLE=1,
            getWindowProperty=lambda *args:0 if closed_window else 1)
        try:
            run_status_test(predictor_factory=Predictor,camera_factory=Camera,ui=ui,clock=lambda:next(times))
            return state
        finally:
            self.assertTrue(all(state[key] for key in ('released','closed','destroyed')),state)

    def test_initial_frame_failure_shows_window_then_recovers(self):
        state=self.run_preview([False,True,True],[-1,-1,ord('q')])
        self.assertEqual(state['shown'],3)
        self.assertEqual(state['reset'],1)
        self.assertEqual(state['predicted'],2)

    def test_q_during_camera_connection_releases_resources(self):
        state=self.run_preview([False],[ord('q')])
        self.assertEqual(state['predicted'],0)
        self.assertEqual(state['shown'],1)

    def test_camera_timeout_is_bounded_and_releases_resources(self):
        with self.assertRaisesRegex(RuntimeError,'10 giây'):
            self.run_preview([False]*3,[-1,-1])

    def test_close_button_exits_without_reopening_window(self):
        state=self.run_preview([True],[-1],closed_window=True)
        self.assertEqual(state['shown'],1)

    def test_invalid_model_does_not_open_camera(self):
        camera=unittest.mock.Mock()
        def invalid(): raise ValueError('incompatible model')
        with self.assertRaisesRegex(ValueError,'incompatible model'):
            run_status_test(predictor_factory=invalid,camera_factory=camera,ui=object())
        camera.assert_not_called()

    def load_web_service(self):
        module_name = f'ai_web_service_status_test_{uuid4().hex}'
        spec = importlib.util.spec_from_file_location(module_name, ROOT / 'ai_web_service.py')
        module = importlib.util.module_from_spec(spec)
        stubs = {
            'src.face_engine': types.SimpleNamespace(FaceEngine=object),
            'src.verify': types.SimpleNamespace(load_db=lambda: {}),
            'src.camera_source': types.SimpleNamespace(CameraSource=object),
            'src.enrollment_pose': types.SimpleNamespace(
                estimate_pose=lambda *args: ('frontal', {}),
                check_pose_match=lambda *args: True,
                get_pose_instruction=lambda *args: 'Look forward',
            ),
            'src.gallery_store': types.SimpleNamespace(replace_from_loader=lambda *args: None),
            'src.gallery_payload': types.SimpleNamespace(build_gallery=lambda *args: {}),
        }
        with patch.dict(sys.modules, stubs):
            spec.loader.exec_module(module)
        return module

    def test_status_preview_is_exposed_by_read_only_iot_status_api(self):
        module = self.load_web_service()
        with patch.object(module, 'get_camera', side_effect=AssertionError('status polling must not open camera')):
            response = module.app.test_client().get('/api/iot/status')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['success'], True)
        self.assertEqual(response.get_json()['active'], False)
        self.assertIsNone(response.get_json()['session'])

    def test_status_api_reports_active_session_without_camera_or_window_launcher(self):
        module = self.load_web_service()
        module._iot_sessions['test-session'] = {
            'session_id': 'test-session', 'created_at': module.time.monotonic(),
            'MaNV': 'TEST', 'name': 'Synthetic test subject', 'matched': True,
            'status': 'Normal', 'image_b64': None,
        }
        with patch.object(module, 'get_camera', side_effect=AssertionError('status polling must not open camera')):
            response = module.app.test_client().get('/api/iot/status')
        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload['active'])
        self.assertEqual(payload['session']['session_id'], 'test-session')
        self.assertEqual(payload['session']['MaNV'], 'TEST')


class CollectorRuntimeTests(unittest.TestCase):
    def test_cancelled_collection_keeps_existing_dataset_and_model_until_explicit_training(self):
        with tempfile.TemporaryDirectory(prefix='pbl4-collector-test-') as temporary:
            path=Path(temporary)/'dataset.csv'
            path.write_bytes(encode_dataset(synthetic_rows()))
            model=Path(temporary)/'status-model.pkl'
            model.write_bytes(b'previous model artifact')
            dataset_before=path.read_bytes()
            model_before=model.read_bytes()

            result=self.run_fake(path,[ord('q')])

            self.assertEqual(result['saved'],0)
            self.assertEqual(path.read_bytes(),dataset_before)
            self.assertEqual(model.read_bytes(),model_before)
            self.assertTrue((ROOT/'scripts'/'collect_status.py').is_file())
            self.assertTrue((ROOT/'src'/'train_rf.py').is_file())

    def run_fake(self,path,keys,*,fail=False,availability=None):
        spec=importlib.util.spec_from_file_location('collector_under_test',ROOT/'scripts/collect_status.py')
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        state=dict(released=False,closed=False,destroyed=False)
        available=iter(availability) if availability is not None else None
        class Camera:
            def read(self):
                if available is not None and not next(available,True):
                    return False,None
                return True,np.zeros((16,16,3),np.uint8)
            def release(self):
                state['released']=True
        class Extractor:
            def extract_features(self,frame):
                if fail:
                    raise RuntimeError('injected extractor failure')
                return observation()
            def close(self):
                state['closed']=True
        sequence=iter(keys)
        times=iter([i*.3 for i in range(100)])
        ui=types.SimpleNamespace(FONT_HERSHEY_SIMPLEX=1,putText=lambda *a:None,imshow=lambda *a:None,
             waitKey=lambda delay:next(sequence),destroyAllWindows=lambda:state.update(destroyed=True))
        try:
            return module.run_collection('P01',path,camera_factory=Camera,extractor_factory=Extractor,ui=ui,clock=lambda:next(times))
        finally:
            self.assertTrue(all(state.values()),state)

    def test_main_collection_saves_only_complete_sequences_and_releases(self):
        with tempfile.TemporaryDirectory(prefix='pbl4-collector-test-') as temporary:
            path=Path(temporary)/'dataset.csv'
            self.assertEqual(self.run_fake(path,[ord('1'),-1,-1,ord('q')])['saved'],1)
            self.assertEqual(len(StatusDataset(path).inspect()),1)
            before=path.read_bytes()
            self.assertEqual(self.run_fake(path,[ord('2'),ord('q')])['saved'],0)
            self.assertEqual(path.read_bytes(),before)

    def test_extractor_exception_releases_camera_and_does_not_write_partial(self):
        with tempfile.TemporaryDirectory(prefix='pbl4-collector-test-') as temporary:
            path=Path(temporary)/'dataset.csv'
            with self.assertRaises(RuntimeError):
                self.run_fake(path,[],fail=True)
            self.assertFalse(path.exists())

    def test_first_camera_failures_recover_and_only_complete_sequence_is_saved(self):
        with tempfile.TemporaryDirectory(prefix='pbl4-collector-test-') as temporary:
            path=Path(temporary)/'dataset.csv'
            result=self.run_fake(path,[-1,-1,ord('1'),-1,-1,ord('q')],availability=[False,False])
            self.assertEqual(result['saved'],1)
            self.assertEqual(len(StatusDataset(path).inspect()),1)

    def test_quit_while_camera_connecting_does_not_create_dataset(self):
        with tempfile.TemporaryDirectory(prefix='pbl4-collector-test-') as temporary:
            path=Path(temporary)/'dataset.csv'
            self.assertEqual(self.run_fake(path,[ord('q')],availability=[False])['saved'],0)
            self.assertFalse(path.exists())

    def test_camera_timeout_preserves_dataset_and_releases_resources(self):
        with tempfile.TemporaryDirectory(prefix='pbl4-collector-test-') as temporary:
            path=Path(temporary)/'dataset.csv'
            with self.assertRaisesRegex(RuntimeError,'10 giây'):
                self.run_fake(path,[-1]*40,availability=[False]*40)
            self.assertFalse(path.exists())

    def test_repeated_label_key_does_not_restart_incomplete_sequence(self):
        with tempfile.TemporaryDirectory(prefix='pbl4-collector-test-') as temporary:
            path=Path(temporary)/'dataset.csv'
            self.assertEqual(self.run_fake(path,[ord('1')]*4+[ord('q')])['saved'],1)
            self.assertEqual(len(StatusDataset(path).inspect()),1)

    def test_landmarks_select_largest_face_and_reject_degenerate_geometry(self):
        calls={}
        def fake_face(x1, y1, x2, y2):
            landmarks = [types.SimpleNamespace(x=x1, y=y1) for _ in range(478)]
            landmarks[1] = types.SimpleNamespace(x=x2, y=y2)
            return types.SimpleNamespace(landmark=landmarks)

        mesh=types.SimpleNamespace(process=lambda frame:types.SimpleNamespace(
            multi_face_landmarks=[fake_face(.2,.2,.5,.5),fake_face(.1,.1,.9,.9)]),close=lambda:None)
        def build(**kwargs):
            calls.update(kwargs)
            return mesh
        mp=types.SimpleNamespace(solutions=types.SimpleNamespace(face_mesh=types.SimpleNamespace(FaceMesh=build)))
        cv=types.SimpleNamespace(cvtColor=lambda frame,flag:frame,COLOR_BGR2RGB=1,solvePnP=lambda *a:(False,None,None))
        spec=importlib.util.spec_from_file_location('features_under_test',ROOT/'src/status_features.py')
        module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,mediapipe=mp,cv2=cv):
            spec.loader.exec_module(module)
            extractor=module.StatusFeatureExtractor()
            selected=[]
            with patch.object(extractor,'_calculate_ear',side_effect=lambda points:selected.append(points[0].copy()) or .3), \
                 patch.object(extractor,'_calculate_mar',return_value=.1), \
                 patch.object(extractor,'_calculate_head_pose',return_value=(0.,0.,0.)):
                features=extractor.extract_features(np.zeros((16,16,3),np.uint8))
            self.assertIsNotNone(features)
            self.assertEqual(len(selected),1)
            self.assertAlmostEqual(selected[0][0],16* .1)
            self.assertAlmostEqual(selected[0][1],16* .1)
            self.assertEqual(calls['max_num_faces'],2)
            mesh.process = lambda frame: types.SimpleNamespace(
                multi_face_landmarks=[fake_face(.4,.4,.4,.4)])
            self.assertIsNone(extractor.extract_features(np.zeros((16,16,3),np.uint8)))
            points=np.zeros((478,2))
            self.assertTrue(math.isnan(extractor._calculate_ear(points)))
            self.assertTrue(math.isnan(extractor._calculate_mar(points)))
            self.assertTrue(all(math.isnan(value) for value in extractor._calculate_head_pose(points,640,480)))
            extractor.close()


if __name__=='__main__':
    print('Synthetic training test versions:',sklearn.__version__,np.__version__,joblib.__version__)
    unittest.main(argv=[sys.argv[0]]+remaining)
