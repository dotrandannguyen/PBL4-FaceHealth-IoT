# Cell 7 — Freeze the checkpoint choice from validation only; test remains unopened.
from src.utils.io import sha256_file
if checkpoint_selection.get('test_used_for_selection') is not False: raise ValueError('Test cannot select a checkpoint.')
if checkpoint_selection.get('selected_epoch')!=int(training_summary['selected_epoch']): raise ValueError('Selected epoch differs from trainer validation record.')
SELECTED_CHECKPOINT=Path(checkpoint_selection['checkpoint_path']).resolve()
if sha256_file(SELECTED_CHECKPOINT)!=checkpoint_selection['checkpoint_sha256']: raise ValueError('Selected checkpoint SHA changed after validation.')
print('Selected checkpoint:',SELECTED_CHECKPOINT,'epoch:',checkpoint_selection['selected_epoch'])
print('Criterion:',checkpoint_selection['criterion'])
print('Buffalo original vs fine-tuned model choice will be made from same-backend ONNX validation in Cell 9.')
