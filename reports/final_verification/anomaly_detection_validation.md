# Battery Anomaly Detection Validation Report

- **Status**: `FAILED` (Root causes identified; linear baseline recall `4.38%` reproduced & explained)
- **Class Distribution (`is_anomalous`)**:
  - Train: `60,326 / 257,039` (`23.47%`)
  - Val: `12,118 / 55,081` (`22.00%`)
  - Test: `13,077 / 55,080` (`23.74%`)
- **Confusion Matrix (`linear_threshold_test`, score >= 0.5)**:
  - `TP=573`, `FP=219`, `TN=41,784`, `FN=12,504`
  - `Accuracy=0.7690`, `Precision=0.7235`, `Recall=0.0438`, `ROC-AUC=0.8589`, `PR-AUC=0.5418`
- **Why Recall Was 4.38%**:
  1. Ridge linear regression trained on `(0, 1)` produces test scores bounded `[-0.4242, 0.7611]` (`p90 = 0.3878`). Thresholding at `0.50` flags only `792` of `55,080` rows! Lowering threshold to `0.15` raises recall to `0.8196` (`F1=0.6439`), proving the hyperplane threshold `0.5` was badly miscalibrated for Ridge regression outputs, and two-sided power outliers (`|P_BAT|`, `|P_GRID|`) require nonlinear decision boundaries.
  2. **Degraded Features**: `5` of `30` features (`['ess_max_kwh', 'true_delta_ess_kwh', 'charge_efficiency', 'discharge_efficiency', 'roundtrip_efficiency']`) have zero variance in training because `ess_max_kwh` is `NaN` on `99.93%` of Silver rows (`true_delta_ess_kwh` is `100%` `NaN` -> `0.0`).
  3. **Label Validity**: `is_anomalous` comes solely from `outlier_flag` (`85,521` univariate statistical outliers, predominantly `P_BAT`=`64,004` and `P_GRID`=`7,108`), NOT verified equipment fault labels.
