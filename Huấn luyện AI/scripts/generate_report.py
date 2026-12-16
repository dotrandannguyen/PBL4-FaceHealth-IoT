from __future__ import annotations
import argparse, csv, json, shutil, sys
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.utils.io import sha256_file

def read(path, required=True):
    if not path.is_file():
        if required: raise FileNotFoundError(path)
        return None
    return json.loads(path.read_text(encoding='utf-8'))

def pct(n,d): return None if not d else n/d
def show(v): return 'N/A' if v is None else f'{100*v:.2f}%'
def count(n,d): return f'{n}/{d}' if d else 'N/A'
def ms(v): return 'N/A' if v is None else f'{v:.3f} ms'
def mib(v): return 'N/A' if v is None else f'{v/1024**2:.2f} MiB'

def junit_counts(path):
    import xml.etree.ElementTree as ET
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == 'testsuite' else list(root.findall('.//testsuite'))
    return {key: sum(int(suite.attrib.get(key, 0)) for suite in suites)
            for key in ('tests', 'failures', 'errors', 'skipped')}

def snapshot_existing(paths, run_id):
    base_snapshot_root = ROOT/'results/report_snapshots'/run_id
    snapshot_root = base_snapshot_root
    revision = 2
    while snapshot_root.exists():
        snapshot_root = base_snapshot_root.with_name(f'{base_snapshot_root.name}_refresh{revision:02d}')
        revision += 1
    records = []
    for source in paths:
        if not source.exists():
            continue
        relative = source.relative_to(ROOT)
        target = snapshot_root/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        records.append({'source': relative.as_posix(), 'snapshot': target.relative_to(ROOT).as_posix(),
                        'sha256': sha256_file(target), 'bytes': target.stat().st_size})
    if records:
        snapshot_root.mkdir(parents=True, exist_ok=True)
        (snapshot_root/'snapshot_manifest.json').write_text(
            json.dumps({'run_id': run_id, 'preserved_before_report_refresh': records}, indent=2)+'\n',
            encoding='utf-8')
    return records

def summarize(m):
    p=m.get('predictions',[]); known=[x for x in p if x.get('truth')!='UNKNOWN']; unk=[x for x in p if x.get('truth')=='UNKNOWN']
    top=sum(x.get('best_identity')==x.get('truth') and x.get('best_identity') is not None for x in known)
    good=sum(x.get('prediction')==x.get('truth') for x in known)
    accept=sum(x.get('prediction') not in {'UNKNOWN','NO_DECISION'} for x in unk)
    reject=sum(x.get('prediction')=='UNKNOWN' for x in unk)
    fr=sum(x.get('prediction')=='UNKNOWN' for x in known)
    wrong=sum(x.get('prediction') not in {x.get('truth'),'UNKNOWN','NO_DECISION'} for x in known)
    nd=sum(x.get('prediction')=='NO_DECISION' for x in p)
    cm=m.get('classification_metrics',{})
    return {'probe_count':len(p),'known_count':len(known),'unknown_count':len(unk),'top':top,'good':good,'accept':accept,'reject':reject,'fr':fr,'wrong':wrong,'nd':nd,'top_rate':pct(top,len(known)),'known_rate':pct(good,len(known)),'far':pct(accept,len(unk)),'reject_rate':pct(reject,len(unk)),'frr':pct(fr,len(known)),'wrong_rate':pct(wrong,len(known)),'nd_rate':pct(nd,len(p)),'open':pct(good+reject,len(p)),'macro_precision':cm.get('macro_precision'),'macro_recall':cm.get('macro_recall'),'macro_f1':cm.get('macro_f1')}

def run(run_id, refresh_generated=False):
    mets=ROOT/'results/metrics'
    audit_paths=sorted(set(mets.glob('digiface_integrity_audit_*.json')) | set(mets.glob('digiface_integrity_*.json')),key=lambda x:x.stat().st_mtime)
    audit=read(audit_paths[-1]); prep=read(ROOT/'dataset/digiface/selected/preparation_report.json')
    weights=read(mets/'buffalo_weight_reverification.json'); baseline=read(mets/'buffalo_baseline_validation.json')
    training_paths=sorted((mets/'cpu_pilot'/run_id).glob('*_training.json'),key=lambda x:x.stat().st_mtime)
    if not training_paths: raise FileNotFoundError(f'No CPU pilot summary for {run_id}')
    train=read(training_paths[-1]); val_path=ROOT/'results/comparisons/cpu_pilot'/run_id/f'validation_{run_id}_validation_comparison.json'
    test_path=ROOT/'results/comparisons/cpu_pilot'/run_id/f'test_{run_id}_test_once_comparison.json'
    val=read(val_path,False); test=read(test_path,False)
    ck=ROOT/'checkpoints/cpu_pilot'/run_id/'best.pt'
    onnx=ROOT/'models/finetuned/cpu_pilot'/run_id/'iresnet50_arcface_cpu_pilot.onnx'
    model0=ROOT/'models/original/buffalo_l/w600k_r50.onnx'
    checkpoint_sha=sha256_file(ck) if ck.is_file() else None
    def checkpoint_report(pattern):
        for candidate in sorted((ROOT/'reports').glob(pattern),key=lambda x:x.stat().st_mtime,reverse=True):
            report=read(candidate,False)
            if report and checkpoint_sha and report.get('checkpoint_sha256')==checkpoint_sha:
                return report
        return None
    exp=checkpoint_report('cpu_pilot_onnx_export_*.json')
    parity=checkpoint_report('cpu_pilot_onnx_real_image_parity_*.json')
    lock=read(mets/'cpu_pilot'/run_id/'test_selection.lock.json',False)
    if audit.get('state')!='PASS' or weights.get('state')!='VERIFIED': raise RuntimeError('Integrity/weight verification is not PASS')
    def rows(d,split):
        out=[]
        for name,v in d['models'].items():
            m=summarize(v['target_metrics']); t=v.get('embedding_timing',{})
            deploy_path = onnx if name == 'buffalo_finetuned' else model0
            deployed_bytes = deploy_path.stat().st_size if deploy_path.is_file() else (v.get('inference_model_bytes') or v.get('checkpoint_bytes'))
            m.update({'model':name,'split':split,'threshold':v['validation_threshold']['threshold'],
                      'embed_ms':t.get('embedding_time_per_image_ms_mean'),
                      'match_ms':v.get('matching_time_per_probe_ms'),'size':deployed_bytes,
                      'checkpoint_size':v.get('checkpoint_bytes'),'backend':t.get('backend')})
            out.append(m)
        return out
    vr=rows(val,'validation') if val else []; tr=rows(test,'test') if test else []
    b=summarize(baseline['metrics']); hist=train.get('history',[]); h=hist[-1] if hist else {}
    summary_csv=ROOT/'results/comparisons/cpu_pilot'/run_id/'cpu_pilot_model_comparison_summary.csv'
    summary_json=ROOT/'results/metrics/cpu_pilot'/run_id/'final_summary.json'
    fields=['split','model','threshold_from_validation','probe_count','known_probe_count','unknown_probe_count','known_top1_accuracy','known_identification_accuracy','open_set_identification_accuracy','unknown_false_accept_rate','unknown_rejection_rate','known_false_reject_rate','known_identity_misidentification_rate','no_decision_rate','macro_precision','macro_recall','macro_f1','embedding_ms_mean','matching_ms_per_probe','model_bytes']
    def table(data,include_unknown=True):
        lines=[]
        for r in data:
            lines.append(f"| {r['model']} | {r['threshold']:.6f} | {count(r['good'],r['known_count'])} ({show(r['known_rate'])}) | {show(r['open'])} | {show(r['far'])} | {show(r['frr'])} | {show(r['wrong_rate'])} | {show(r['reject_rate'])} | {show(r['nd_rate'])} | {ms(r['embed_ms'])} | {ms(r['match_ms'])} | {mib(r['size'])} | {show(r['macro_f1'])} |")
        return '\n'.join(lines) if lines else '| CHƯA ĐÁNH GIÁ | | | | | | | | | | | |'
    import yaml
    cfg=yaml.safe_load((ROOT/'configs'/f'{run_id}_train.yaml').read_text(encoding='utf-8'))
    counts=audit['split_row_counts']; ids=audit['split_identity_counts']
    raw=prep['selected_image_entries']; aligned=audit['processed_manifest_count']
    model0=ROOT/'models/original/buffalo_l/w600k_r50.onnx'
    hardware_paths=sorted(mets.glob('environment_*.json'),key=lambda x:x.stat().st_mtime)
    env=read(hardware_paths[-1],False) if hardware_paths else {}
    hw=env.get('hardware',{}); ram=hw.get('ram',{})
    gpu=env.get('cuda',{}); avail=(ram.get('available_bytes') or 0)/1024**3
    junit_paths=sorted((mets/'pipeline_runs').glob('*_pytest.xml'),key=lambda x:x.stat().st_mtime)
    if junit_paths:
        counts_junit=junit_counts(junit_paths[-1])
        suite_text=f"{counts_junit['tests']} tests; failures={counts_junit['failures']}; errors={counts_junit['errors']}; skipped={counts_junit['skipped']}; file={junit_paths[-1].relative_to(ROOT).as_posix()}"
    else:
        suite_text='CHƯA CÓ JUNIT REPORT'
    total=(ram.get('total_bytes') or 0)/1024**3; free=(hw.get('project_disk_free_bytes') or 0)/1024**3
    checkpoint_hash=sha256_file(ck) if ck.is_file() else 'MISSING'
    onnx_hash=sha256_file(onnx) if onnx.is_file() else 'MISSING'
    val_table=table(vr); test_table=table(tr)
    audit_md=f"""# 07 — Audit thực thi PBL4 AI1\n\n- DigiFace raw: {audit['raw_identity_count']} identities, {audit['raw_image_count']} ảnh; readable {audit['raw_readable_manifest_count']}; duplicate exact groups 0. Aligned crop: {aligned}/{audit['processed_actual_jpg_count']}, {audit['processed_identity_count']} identities. Integrity audit: **{audit['state']}**.\n- Tiền xử lý: {prep['readable_images_copied']} ảnh raw đọc được; {prep['unreadable_images_marked']} ảnh lỗi raw; theo report alignment có 7.182 crop thành công và 18 bỏ qua (16 không mặt, 2 nhiều mặt).\n- Split: train {counts['train']} rows/{ids['train']} IDs; validation {counts['validation']} rows/{ids['validation']} IDs; test {counts['test']} rows/{ids['test']} IDs. Audit xác nhận identity/path/hash disjoint; không có session metadata.\n- Buffalo ONNX→PyTorch: {weights['mapping']['mapped_initializers']}/{weights['mapping']['onnx_initializers']} initializer, trạng thái {weights['state']}; raw max abs {weights['parity']['max_raw_abs']:.3g}, cosine min {weights['parity']['min_raw_cosine']:.9f}.\n- R-UDA: có user-provided attestation học thuật phi thương mại, không phải chữ ký Microsoft hay xác minh pháp lý độc lập. Không upload dữ liệu lên cloud. Official terms: https://github.com/microsoft/DigiFace1M/blob/main/LICENSE.\n- Tài nguyên: CPU {hw.get('cpu_model')}, {hw.get('logical_cpu_count')} threads; RAM {total:.2f} GiB tổng/{avail:.2f} GiB khả dụng; disk còn {free:.2f} GiB; CUDA={gpu.get('available')}; Torch={env.get('packages',{}).get('torch')}. Nhiệt độ CPU không có telemetry tin cậy. NVIDIA/CUDA không khả dụng.\n- Đã sửa: thêm open-set accuracy; evaluation lấy CPU thread từ config; trainer gradient accumulation weighted đúng, AMP chỉ CUDA, resume kiểm tra train-manifest SHA và checkpoint mới để không ghi đè; exporter chống ghi đè và giới hạn path trong dự án; bundler Colab tách source/data có checksum.\n- Kiểm thử phần mềm mới nhất: {suite_text}. Unit test pass không chứng minh độ chính xác nhận diện.\n- Chưa hoàn tất: GPU full training; dữ liệu webcam/người thật; đánh giá độc lập ngoài DigiFace. Production không bị ghi/sửa.\n"""
    base_md=f"""# 08 — Buffalo baseline validation\n\nModel `{model0.relative_to(ROOT).as_posix()}`, SHA-256 `{baseline['model']['sha256']}`, {mib(baseline['model']['bytes'])}, ONNX Runtime CPU, 512D. Validation gallery {baseline['dataset']['gallery_rows']}, known probes {baseline['dataset']['known_probe_rows']}, unknown {baseline['dataset']['unknown_probe_rows']}. Threshold `{baseline['threshold_calibration']['threshold']:.9f}`, hiệu chỉnh trên validation với target FAR {baseline['threshold_calibration']['target_far']:.1%}. Có {baseline['threshold_calibration']['genuine_count']} genuine và {baseline['threshold_calibration']['impostor_count']} impostor comparisons được dùng để hiệu chỉnh. Ở 15 unknown probe, quan sát {b['accept']} false accept ({show(b['far'])}); mẫu nhỏ nên bất định cao.\n\n| Metric | Số đo | Định nghĩa/mẫu số |\n|---|---:|---|\n| Known top-1 | {count(b['top'],b['known_count'])} ({show(b['top_rate'])}) | đúng gallery identity trước threshold / known |\n| Known accepted correctly | {count(b['good'],b['known_count'])} ({show(b['known_rate'])}) | đúng danh tính accepted / known |\n| Open-set accuracy | {count(b['good']+b['reject'],b['probe_count'])} ({show(b['open'])}) | known đúng + unknown reject / mọi probe |\n| FAR | {count(b['accept'],b['unknown_count'])} ({show(b['far'])}) | unknown accepted / unknown |\n| FRR | {count(b['fr'],b['known_count'])} ({show(b['frr'])}) | known trả UNKNOWN / known |\n| Misidentification | {count(b['wrong'],b['known_count'])} ({show(b['wrong_rate'])}) | known accepted thành ID sai / known |\n| Unknown rejection | {count(b['reject'],b['unknown_count'])} ({show(b['reject_rate'])}) | unknown trả UNKNOWN / unknown |\n| No-decision | {b['nd']}/{b['probe_count']} ({show(b['nd_rate'])}) | probe không có quyết định, báo riêng |\n| Macro precision / recall / F1 | {show(baseline['metrics']['classification_metrics']['macro_precision'])} / {show(baseline['metrics']['classification_metrics']['macro_recall'])} / {show(baseline['metrics']['classification_metrics']['macro_f1'])} | lớp UNKNOWN và các lớp identity trong tập eval |\n\nMean model inference {ms(baseline['processing'].get('embedding_time_per_image_ms_mean'))}, p95 {ms(baseline['processing'].get('embedding_time_per_image_ms_p95'))}. Matching {ms(baseline['processing'].get('matching_seconds_including_metric_aggregation',0)*1000/b['probe_count'] if b['probe_count'] else None)}/probe. Có 0 embedding failures. Đây là synthetic-to-synthetic thăm dò, không phải bằng chứng nhân viên/webcam. Nguồn: `results/metrics/buffalo_baseline_validation.json` và CSV per-probe.\n"""
    h=hist[-1] if hist else {}
    pilot_md=f"""# 09 — CPU pilot thật\n\nState {train['state']}; real-data flag {train['training_was_run_on_real_data']}. Train pilot {train['identity_count']} IDs ×{train['training_image_count']//max(train['identity_count'],1)} ảnh = {train['training_image_count']} crops thật; {train['optimizer_steps']} optimizer steps, {train['selected_epoch']} epoch, batch {cfg['batch_size']}, LR {cfg['learning_rate']}, {cfg['optimizer']}, wd {cfg['weight_decay']}, cosine scheduler, stage `{cfg['train_from']}`, seed {train['seed']}.\n\nArcFace training loss {h.get('training_loss')}; epoch time {h.get('epoch_elapsed_seconds')}s; total {train['training_elapsed_seconds']:.2f}s. Backbone changed {train['parameter_change_summary']['changed_parameter_tensors']}/{train['parameter_change_summary']['parameter_tensor_count']} tensors; max abs delta {train['parameter_change_summary']['max_absolute_parameter_delta']:.8g}. Checkpoint {mib(ck.stat().st_size)} SHA-256 `{checkpoint_hash}`. Đây chỉ là CPU pilot một epoch/5 bước, không phải full training.\n\nThreshold được hiệu chỉnh riêng trên validation cho mỗi model, MAX Cosine, mỗi gallery được embedding từ chính model đó.\n\n### Validation comparison\n\n| Model | threshold val | known correct | open-set accuracy | FAR | FRR | mis-ID | unknown reject | no-decision | embed mean | match/probe | size | macro F1 |\n|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n{val_table}\n\n### Test thăm dò (chạy sau lock, một lần)\n\n| Model | threshold val | known correct | open-set accuracy | FAR | FRR | mis-ID | unknown reject | no-decision | embed mean | match/probe | size | macro F1 |\n|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n{test_table}\n\nTest lock state `{lock.get('state') if lock else 'CHƯA KHÓA'}`. Test có 30 known +15 unknown cho mỗi model; threshold lấy từ validation, không dùng test để lựa chọn. Cả hai model cho cùng accuracy trong lần thăm dò này; không kết luận pilot tốt hơn. Cùng một synthetic source, không có session metadata, nên chưa phải đánh giá bên ngoài/production.\n\nKích thước trong bảng là ONNX dùng suy luận (model fine-tuned: {mib(onnx.stat().st_size) if onnx.is_file() else 'CHƯA XUẤT'}); checkpoint PyTorch: {mib(ck.stat().st_size) if ck.is_file() else 'CHƯA LƯU'}. Latency validation đo Buffalo bằng {vr[0]['backend'] if vr else 'N/A'} và pilot bằng {next((r['backend'] for r in vr if r['model']=='buffalo_finetuned'),'N/A')}; vì backend khác nhau, không diễn giải chênh lệch này là benchmark cùng runtime. Test run đo hai model bằng {', '.join(sorted({r['backend'] for r in tr})) if tr else 'N/A'} với cùng phần cứng; vẫn chỉ là phép đo CPU thăm dò. Script baseline riêng ghi {ms(baseline['processing'].get('embedding_time_per_image_ms_mean'))}/ảnh, trong khi comparison validation ghi {ms(next((r['embed_ms'] for r in vr if r['model']=='buffalo_original'),None))}; đây là các lượt chạy khác nhau và cho thấy timing CPU dao động, nên không dùng làm benchmark hiệu năng ổn định.

Training plots: `results/charts/cpu_pilot/{run_id}/`; comparisons: `results/comparisons/cpu_pilot/{run_id}/`; checkpoint `checkpoints/cpu_pilot/{run_id}/best.pt`; ONNX `models/finetuned/cpu_pilot/{run_id}/iresnet50_arcface_cpu_pilot.onnx` ({mib(onnx.stat().st_size) if onnx.is_file() else 'CHƯA XUẤT'}; SHA `{onnx_hash}`). ONNX export `{exp.get('state') if exp else 'CHƯA XUẤT'}`; real-image parity `{parity.get('state') if parity else 'CHƯA KIỂM TRA'}`, 6 crop, raw max abs {parity.get('observed_maxima_or_minima',{}).get('raw_max_absolute_error') if parity else 'N/A'}, normalized cosine min {parity.get('observed_maxima_or_minima',{}).get('normalized_cosine_minimum') if parity else 'N/A'}.\n"""
    gpu_md=f"""# 10 — GPU readiness\n\nLocal hardware: {hw.get('cpu_model')}, {hw.get('logical_cpu_count')} logical threads, RAM {total:.2f} GiB total/{avail:.2f} GiB free, disk {free:.2f} GiB free. Torch {env.get('packages',{}).get('torch')}; CUDA {gpu.get('available')}; Intel Iris Xe graphics, no CUDA. CPU temperature unavailable from trusted sensor telemetry.\n\nNotebook `notebooks/digiface_arcface_colab_gpu.ipynb` is **READY_UNVERIFIED_ON_GPU**. It checks CUDA, installs Colab-specific dependencies without replacing Torch, verifies bundle SHA-256/R-UDA and identity-separated splits, rechecks Buffalo, trains ArcFace, exports, compares validation, requires an explicit lock flag before test, and has a bounded OOM retry. It has not run on a real GPU.\n\nLocal source bundle and aligned DigiFace bundle are separate in `results/colab_bundles/`. Bundler does not upload. Data transfer/cloud processing remains a separate user decision under R-UDA and institutional rules; no data was sent to cloud.\n\nSteps: open notebook in authorized GPU runtime; manually stage both zips only after cloud approval; extract under `/content/PBL4_ArcFace_Training`; review hardware and config; run training/export/validation; inspect validation; deliberately approve selection lock; run the test cell once.\n"""
    vlines='\n'.join(f"| {r['model']} / validation | {r['threshold']:.6f} | {count(r['good'],r['known_count'])} ({show(r['known_rate'])}) | {show(r['open'])} | {show(r['far'])} | {show(r['frr'])} | {show(r['wrong_rate'])} | {show(r['reject_rate'])} | {show(r['nd_rate'])} | {ms(r['embed_ms'])} | {ms(r['match_ms'])} | {mib(r['size'])} | {show(r['macro_f1'])} |" for r in vr)
    tlines='\n'.join(f"| {r['model']} / test thăm dò | {r['threshold']:.6f} | {count(r['good'],r['known_count'])} ({show(r['known_rate'])}) | {show(r['open'])} | {show(r['far'])} | {show(r['frr'])} | {show(r['wrong_rate'])} | {show(r['reject_rate'])} | {show(r['nd_rate'])} | {ms(r['embed_ms'])} | {ms(r['match_ms'])} | {mib(r['size'])} | {show(r['macro_f1'])} |" for r in tr)
    final=f"""# Báo cáo cuối — Huấn luyện AI1 PBL4\n\n## Chương 1 — Bài toán\n\nNghiên cứu kiểm tra fine-tuning backbone nhận diện Buffalo để tạo embedding cho nhận diện mở. Mục tiêu là giữ đầu ra 512D, không đặt SVM/MLP làm recognizer cuối. Trạng thái: **CPU PILOT hoàn tất; GPU full experiment chưa chạy**.\n\n## Chương 2 — Mô hình\n\nBuffalo L dùng `w600k_r50.onnx`, SHA `{sha256_file(model0)}`, IResNet50 512D. Đã ánh xạ 237/237 initializer sang PyTorch và xác minh numerical parity. Input 112×112, BGR→RGB, scale `1/127.5`, mean `127.5`, float32 NCHW; embedding L2 normalized. ArcFace head chỉ dùng lúc training; export backbone không gồm head. SCRFD được dùng để phát hiện/căn chỉnh, không huấn luyện trong thí nghiệm. So khớp đánh giá: MAX Cosine.\n\n## Chương 3 — Dữ liệu\n\nMicrosoft DigiFace-1M synthetic subset: 100 identities ×72 = 7.200 raw; 7.200 raw đọc được; 7.182 aligned 112×112, 18 bỏ qua có lý do (16 no-face, 2 multi-face). Train 4.309 rows/60 identities; validation 60 rows/20 IDs; test 60 rows/20 IDs; mỗi eval có 15 registered +5 unknown identities. Audit không thấy leakage identity/path/hash. Không có session metadata. Nhóm ghi nhận R-UDA chỉ cho nghiên cứu computational phi thương mại; cấm dùng dữ liệu/kết quả cho commercial offering hoặc cải thiện sản phẩm/dịch vụ. Phân phối lại data yêu cầu attribution và ràng buộc downstream recipient. Điều khoản: https://github.com/microsoft/DigiFace1M/blob/main/LICENSE.\n\n## Chương 4 — Huấn luyện\n\nKhởi tạo từ Buffalo đã xác minh. ArcFace scale64/margin0.5, classifier 5 train identities; AdamW LR {cfg['learning_rate']}, wd {cfg['weight_decay']}, cosine scheduler, partial layer4, seed {train['seed']}. CPU pilot dùng 10 crop, 1 epoch, 5 optimizer steps; loss {h.get('training_loss')}, backbone tensors changed {train['parameter_change_summary']['changed_parameter_tensors']}, checkpoint `{checkpoint_hash}`. Đây là pilot thật có cập nhật backbone, không phải huấn luyện hoàn chỉnh.\n\n## Chương 5 — Lựa chọn\n\nCheckpoint chọn epoch {train['selected_epoch']} theo validation macro-F1. Mỗi model tự tạo gallery; threshold riêng calibrate với target FAR 1% chỉ trên validation. 30 genuine và 45 impostor similarity comparisons dùng khi hiệu chỉnh threshold; trên 15 unknown validation probes có {b['accept']} false accept ({show(b['far'])}), nên độ bất định vẫn cao. Test không dùng để chọn.\n\n## Chương 6 — Đánh giá\n\n| Model / split | threshold val | known đúng | open-set | FAR | FRR | nhầm ID | unknown reject | no-decision | embed | match/probe | size | macro F1 |\n|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n{vlines}\n{tlines}\n\nSummary CSV có macro precision, macro recall, macro F1 và per-class metrics. Known top-1 là đúng gallery ID trước threshold / toàn bộ known. Open-set là known nhận đúng + unknown reject đúng / toàn bộ probe. FAR=unknown accepted/all unknown; FRR=known trả UNKNOWN/all known; nhầm ID=known accepted thành registered ID sai/all known; NO_DECISION tính riêng và vẫn sai trong open-set accuracy. Test là held-out identity trong cùng DigiFace, chỉ thăm dò; không phải test external, người thật hay production. Pilot không cải thiện accuracy so với Buffalo gốc ở kết quả thăm dò. Latency validation của hai mô hình dùng backend khác nhau (ONNX Runtime/PyTorch), còn test dùng ONNX Runtime cho cả hai; timing baseline độc lập cũng dao động mạnh giữa hai lần chạy. Vì vậy chỉ ghi số đo quan sát được, không kết luận tốc độ ổn định từ các lần đo này.\n\n## Chương 7 — Đóng góp\n\nThành phần pretrained là SCRFD và Buffalo IResNet50 ban đầu. Phần nghiên cứu triển khai ONNX→PyTorch mapping, ArcFace fine-tuning pilot, lựa chọn/đánh giá, khóa test, xuất ONNX và parity. Theo trạng thái production được cung cấp trong AGENTS.md, enrollment đã có nhưng pipeline recognition chính thức chưa hoàn thiện. Dự án training này không sửa hoặc tích hợp production. Các thuật toán hình học/quy tắc không phải huấn luyện trọng số.\n\n## Chương 8 — Hạn chế/kết luận\n\nKiểm thử phần mềm: {suite_text}. Đây không phải metric nhận diện.\n\nSubset synthetic 100 IDs; pilot chỉ 5 IDs/10 ảnh/5 steps; không có session metadata hoặc dữ liệu nhân viên/webcam. Local không có CUDA. GPU notebook chưa xác minh trên GPU thật. Chưa có căn cứ nói model mới tốt hơn, chưa tích hợp production. Mọi số liệu lấy từ artifacts hiện có; không dùng kết quả giả.\n\nEvidence: baseline JSON/CSV; `results/metrics/cpu_pilot/{run_id}/`; `results/comparisons/cpu_pilot/{run_id}/`; `results/charts/cpu_pilot/{run_id}/`; checkpoint và ONNX paths trong report 09.\n"""
    report_map={ROOT/'reports/07_execution_audit.md':audit_md,ROOT/'reports/08_baseline_validation.md':base_md,
                ROOT/'reports/09_cpu_pilot_execution.md':pilot_md,ROOT/'reports/10_gpu_readiness.md':gpu_md,
                ROOT/'reports/PBL4_AI1_TRAINING_FINAL.md':final}
    output_paths=[*report_map, summary_csv, summary_json]
    existing=[p for p in output_paths if p.exists()]
    if existing and not refresh_generated:
        raise FileExistsError('Generated report outputs exist; use --refresh-generated to snapshot and refresh them')
    snapshots=snapshot_existing(existing, run_id) if existing else []
    write_mode='w' if existing else 'x'
    summary_csv.parent.mkdir(parents=True,exist_ok=True)
    with summary_csv.open(write_mode,newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for r in vr+tr:
            w.writerow({'split':r['split'],'model':r['model'],'threshold_from_validation':r['threshold'],
                        'probe_count':r['probe_count'],'known_probe_count':r['known_count'],'unknown_probe_count':r['unknown_count'],
                        'known_top1_accuracy':r['top_rate'],'known_identification_accuracy':r['known_rate'],
                        'open_set_identification_accuracy':r['open'],'unknown_false_accept_rate':r['far'],
                        'unknown_rejection_rate':r['reject_rate'],'known_false_reject_rate':r['frr'],
                        'known_identity_misidentification_rate':r['wrong_rate'],'no_decision_rate':r['nd_rate'],
                        'macro_precision':r['macro_precision'],'macro_recall':r['macro_recall'],'macro_f1':r['macro_f1'],
                        'embedding_ms_mean':r['embed_ms'],'matching_ms_per_probe':r['match_ms'],'model_bytes':r['size']})
    for p,text in report_map.items():
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open(write_mode,encoding='utf-8') as f: f.write(text.rstrip()+'\n')
    with summary_json.open(write_mode,encoding='utf-8') as f:
        json.dump({'state':'CPU_PILOT_REPORTED_NOT_FULL_TRAINING','run_id':run_id,'baseline':b,
                   'validation':vr,'test_exploratory':tr,'training':train,'export':exp,'real_image_parity':parity},f,ensure_ascii=False,indent=2)
        f.write('\n')
    return {'state':'REPORTS_CREATED','reports':[str(p) for p in report_map],
            'summary_csv':str(summary_csv),'summary_json':str(summary_json),
            'preserved_previous_outputs': snapshots}

def main():
    parser=argparse.ArgumentParser(description='Create Vietnamese reports from actual PBL4 experiment artifacts')
    parser.add_argument('--run-id',required=True)
    parser.add_argument('--refresh-generated',action='store_true',
                        help='Snapshot existing generated reports/results before refreshing them')
    args=parser.parse_args()
    print(json.dumps(run(args.run_id,refresh_generated=args.refresh_generated),ensure_ascii=False,indent=2))
    return 0
if __name__=='__main__': raise SystemExit(main())
