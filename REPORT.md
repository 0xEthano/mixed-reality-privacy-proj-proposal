# Privacy/Behavior Analysis in Mixed Reality
**Ethan O'Connor and Avaneesh Mallela**

## Abstract
Head-mounted devices, like VR/MR headsets, are required to collect motion and gaze information for interactive experiences, yet those same signals/pieces of data may expose behavioral information about the underlying user. This data can even allow linkage across VR/MR sessions. 
In this project, we analyzed a publicly available WAIT dataset using grouped machine learning validation, equal time windows (of data for analysis), and aggregated linkability metrics. The study was of 34 participants across 102 sessions, unfortunately 2 of the participants in the original study had unreliable/unusable data so those were kept out. In tests, gaze hit positions gave the highest original precision, waiting condition balanced accuracy at 78.43%. Combining signals yielded linkability matching (ROC AUC) of 0.5931. By adding coarse coordinate quantization, it reduced combined condition accuracy but only slightly reduced aggregate linkability. These findings point towards privacy issues in the current level of data collection, and that simple rounding does not establish strong privacy protections.

## 1. Motivation and research questions
Prior work on VR motion identification (Nair et al., 2023) motivates studying privacy risks in head and hand telemetry. MURMR (2025) provides a complementary example of multimodal behavior characterization. We ask (1) which modality predicts the assigned waiting context; (2) whether different treatments from the same pseudonymous participant exhibit more similar motion statistics than those of different participants; and (3) whether rounding reduces information exposure without eliminating context information. We also examine observable movement and reported frustration across waiting conditions.

## 2. Datasets and scope
WAIT contains 36 participants completing three virtual-clinic treatments: zero, three and six minutes of waiting. The scene contains zero, one or two queue NPCs respectively. Meta Quest Pro recordings include 432 sensor files (head, left hand, right hand, gaze) and treatment questionnaires. The raw logs contain unquoted Unity coordinate triples, game time, Euler rotations and gaze object names/hit locations. The archive corresponds to commit `9048e5e2a01d843bc2225b2db8de65189f30d423`. Who Is Alyx? and Berkeley VR motion datasets are relevant independent candidates but were not analyzed here. MURMR published aggregate data are analyzed separately. WAIT has hand pose but not labeled discrete gestures or finger-joint tracking.

## 3. Methods
**Preprocessing:** Parse unquoted triples explicitly; keep first 10 seconds relative to each stream's first valid timestamp, excluding original duration and timestamps from features. Resample at 10 Hz, using linear interpolation for position and unwrapped Euler angles and nearest-neighbor sampling for gaze hit positions. Reject a stream if coverage is less than 10 seconds or a gap exceeds 0.5 seconds. Two gaze streams failed coverage (one zero-minute and one three-minute treatment); remove both affected participants' three sessions for matched comparisons. This leaves 34 participants and 102 sessions. 428 of 432 files were attempted in the main run because failed sessions terminate early. A separate coverage check of all 432 confirmed the two gaze failures. No invalid vector rows were skipped in the main run. No synchronization between streams beyond relative start alignment is assumed.

**Features:** Per-coordinate standard deviation, interquartile range, median absolute consecutive change per second and range; mean Euclidean hit-position/position change per second. Rotation is represented by unwrapped Euler components, not full geodesic orientation. No demographics, participant IDs, labels, gaze object names, original frame count or timestamps enter the classifier. Gaze hit positions can jump between objects, so hit-position speed is not physical eye velocity.

**Behavior inference:** A fixed 60-tree Random Forest with median imputation, class balancing and random seed 42 is evaluated with five-fold participant-disjoint GroupKFold. Balanced accuracy is mean recall across the three treatments; chance reference is 1/3. All participants appear in exactly one test fold. Models are refitted for each precision and modality. No hyperparameter search was performed.

**Privacy audit:** Within each held-out cohort, compare aggregate cross-treatment within-participant and between-participant feature distances after training-fold-only imputation and scaling. Mean fold ROC AUC summarizes separation; 0.5 is chance. This is not an identification classifier, and no individual linkage scores or IDs are exported.

**Precision experiment:** Quantize positions (including gaze hit positions) to steps of 0.01, 0.1 or 1 Unity coordinate unit and angles to 1, 10 or 45 degrees, respectively. The same matched cohort is used for every condition. Compute normalized RMS distortion per coordinate relative to its original standard deviation, excluding near-constant channels, then summarize medians by modality. This is a proxy for signal distortion, not usability or differential privacy.

**Repeated measures:** Compare per-session movement features, gaze object switch rate and reported frustration across three conditions with Friedman tests on matched participants. Six exploratory tests are reported; conservative Bonferroni threshold is 0.05/6 = 0.00833. Frustration is a post-treatment self-report and is not a classifier target.

## 4. Real WAIT results
| Modality | Original balanced accuracy | Aggregate linkability AUC |
|---|---:|---:|
| Head | 65.69% | 0.5789 |
| Gaze | 78.43% | 0.5221 |
| Hands | 62.75% | 0.5785 |
| Combined | 76.47% | 0.5931 |

Gaze was most informative for context prediction in the original setting but had near-chance aggregate linkability. Combined sensors had the highest observed linkability, still weak. No confidence intervals were computed; above-chance point estimates do not establish statistical significance.

| Combined precision | Balanced accuracy | Linkability AUC | Median normalized error |
|---|---:|---:|---:|
| Original | 76.47% | 0.5931 | 0.0000 |
| Fine   | 78.43% | 0.5886 | 0.0139 |
| Medium | 69.61% | 0.5901 | 0.1490 |
| Coarse | 69.61% | 0.5860 | 0.9335 |

Fine rounding slightly improved accuracy; trends are not monotonic. Coarse rounding caused much greater distortion and only a small reduction in linkability. It is not demonstrated to be a strong privacy defense. See the aggregate charts and metrics in `wait_results/`.

### Observed movement and frustration
| Measure (median) | No wait | 3 min | 6 min | Friedman p (unadjusted) |
|---|---:|---:|---:|---:|
| Reported frustration (1–5) | 1 | 2.5 | 3 | 1.48e-7 |
| Gaze object switches/s | 1.6 | 0.7 | 0.25 | 4.83e-9 |
| Gaze hit-position change/s | 3.885 | 2.542 | 1.104 | 0.001224 |
| Head position change/s | 0.269 | 0.076 | 0.096 | 0.000326 |
| Left hand position change/s | 0.400 | 0.171 | 0.206 | 0.001535 |
| Right hand position change/s | 0.523 | 0.254 | 0.251 | 0.000243 |

All six exploratory omnibus p-values fall below the conservative Bonferroni threshold. This does not show which pairwise differences are significant. Movement was typically greater in the no-wait scene and reported frustration increased with waiting. Early movement and later questionnaire responses describe different time periods; neither demonstrates that frustration can be inferred from motion alone.

## 5. Secondary analysis of published research
An exploratory reanalysis of MURMR Table 3 (12 group-level summaries) gives Spearman rho = 0.5035, nominal p = 0.0952, between conversation reciprocity and fused density. This is not statistically significant at 0.05 and not an individual-level analysis. Published WAIT sampling rates vary by treatment; equal-duration resampling addresses unequal frame counts, though residual tracking-quality differences may remain. See `published_results/`.

## 6. Limitations and conclusion
The three conditions differ in scene configuration and freedom to approach the receptionist. Thus the classifier may exploit task/context differences rather than personal behavioral reactions. The dataset is small and only the initial 10 seconds are used; session starts may differ and the model is not externally validated. The pairwise linkage observations are dependent; no statistical inference or confidence interval is claimed for AUC. The quantization experiment measures distortion and condition inference, not actual interaction quality. Hand pose is not discrete gesture recognition, and gaze hits are not raw eye direction. Unity integration and facial expression analysis are out of scope. No formal privacy guarantee or real-world identity recovery is claimed. Future work could evaluate different windows and independent datasets, and investigate privacy-preserving feature release with a formal threat model. Aggregate results support the project's contextual behavior question but provide only weak evidence of linkability in this setting.

## References
1. Ibragimov et al., WAIT dataset. https://github.com/AshutoshShivakumar/vr-queue-waiting-dataset
2. MURMR: A Multimodal Sensing Framework for Automated Group Behavior Analysis in Mixed Reality. https://arxiv.org/abs/2507.11797
3. Nair et al., Unique Identification of 50,000+ Virtual Reality Users from Head & Hand Motion Data, USENIX Security 2023. https://www.usenix.org/conference/usenixsecurity23/presentation/nair-identification
4. Who Is Alyx? v2.1. https://zenodo.org/records/8379914
5. Deep Motion Masking. https://rdi.berkeley.edu/metaverse/dmm/
