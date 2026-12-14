# AI1 Fine-tuned validation summary

This summary records the existing open-set validation on the synthetic DigiFace dataset. It is not a human/webcam field test and does not certify the system for attendance decisions.

| Model | Threshold selected on validation | Known correct | Known rejected (FRR) | Unknown false accepts (FAR) | Wrong identity among known | Open-set accuracy |
|---|---:|---:|---:|---:|---:|---:|
| Buffalo-L Original | 0.3232794404 | 330/355 (92.958%) | 25/355 (7.042%) | 3/358 (0.838%) | 0/355 | 96.073% |
| ArcFace Fine-tuned | 0.2591921687 | 342/355 (96.338%) | 13/355 (3.662%) | 2/358 (0.559%) | 0/355 | 97.896% |

The validation used separate model galleries and max-cosine matching. The unknown-probe count is small, so the observed FAR is not a reliable guarantee of a sub-1% operational FAR. The data are synthetic and do not represent real employees, lighting, camera quality, presentation attacks, or deployment conditions.

The runtime continues to use the Fine-tuned profile and its configured threshold. Attendance readiness remains `PREVIEW_ONLY` until real-world validation and operational approval are completed. Do not change the model or threshold based only on this summary.
