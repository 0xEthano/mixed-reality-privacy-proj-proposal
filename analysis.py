# Behavior-inference and privacy-linkability analysis for VR motion data
#
# For every session (one participant in one waiting condition) this script
# loads head, eye-gaze, left-hand and right-hand tracking streams, turns them
# into summary features, and measures two things:
#   1. Behavior inference: how well a classifier can tell which waiting
#      condition a session came from
#   2. Linkability: how easily two sessions from the same participant can be
#      matched to each other across different conditions
# Both are repeated at several rounding precisions, to see how much coarsening
# the coordinates (a simple privacy mitigation) reduces each one
#
# Usage:
#   python analysis.py --demo --out results/                 (synthetic data)
#   python analysis.py --data path/to/data --out results/ [--schema schema.json]

import argparse, pathlib, re, json, tempfile
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')  # non-interactive backend: save plots without a display
import matplotlib.pyplot as plt
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import GroupKFold
from sklearn.metrics import balanced_accuracy_score, roc_auc_score, confusion_matrix, ConfusionMatrixDisplay
from scipy.spatial.distance import cdist


# Constants -----

# Modality name -> text that identifies that modality's CSV file name
# (compared after norm(), so case and punctuation don't matter).
MODS = {
    'head': 'headposition',
    'gaze': 'eyegazelog',
    'left': 'lefthandlog',
    'right': 'righthandlog'
}

# The three waiting conditions in the study.
CONDS = ['NO_WAIT', '3_MINUTE_WAIT', '6_MINUTE_WAIT']

# Feature sets to evaluate: set name -> modalities it includes.
SETS = {
    'head': ['head'],
    'gaze': ['gaze'],
    'hands': ['left', 'right'],
    'combined': list(MODS)
}

# Rounding variants: name -> number of decimal places (None = no rounding).
VARIANTS = {'original': None, 'rounded_2': 2, 'rounded_1': 1, 'rounded_0': 0}


# Loading data -----

def norm(s):
    # Normalize a name for loose matching: lowercase, letters and digits only
    return re.sub(r'[^a-z0-9]', '', s.lower())


def columns(df, mod, config):
    # Choose which columns of a modality's table hold coordinate data

    # If the schema config lists columns for this modality, use exactly those
    if mod in config:
        cols = config[mod]
        if not cols or not set(cols) <= set(df.columns):
            raise ValueError(f'{mod}: configured columns missing: {cols}; actual {list(df.columns)}')
        return cols

    # Otherwise guess: skip bookkeeping columns (time, frame, ids, ...) and keep
    # columns that are a bare axis name (x/y/z/w) or a pose-like name ending in
    # an axis letter (like PositionX, RotationW, GazeDirectionZ)

    
    # Otherwise guess from the column names (compared after norm(), so
    # "Position X" and "position_x" both become "positionx").
    non_coordinate_words = ('time', 'frame', 'index', 'participant', 'userid', 'duration', 'count', 'id')
    pose_words = ('pos', 'rot', 'orient', 'gaze', 'hit', 'direction', 'quaternion', 'euler')
    axes = ('x', 'y', 'z', 'w')

    coordinate_columns = []
    for c in df:
        name = norm(c)

        # Skip bookkeeping columns (timestamps, frame numbers, ids, ...).
        if any(word in name for word in non_coordinate_words):
            continue

        # Keep columns named just "x", "y", "z" or "w".
        if name in axes:
            coordinate_columns.append(c)
            continue

        # Keep columns that have a pose-like word AND end in an axis letter,
        # e.g. "PositionX", "RotationW", "GazeDirectionZ".
        has_pose_word = any(word in name for word in pose_words)
        if has_pose_word and name.endswith(axes):
            coordinate_columns.append(c)

    return coordinate_columns


def load(root, config, n):
    # Load the first n rows of every modality for every session folder
    # Expected layout: root/<participant>/<folder ending in _<CONDITION>>/*.csv
    # 
    # Returns (sessions, audit), where each session is
    # (participant, condition, {modality: DataFrame of coordinates})
    
    sessions = []
    issues = []
    schema = {}

    for folder in sorted(root.glob('*/*')):
        if not folder.is_dir():
            continue

        # Read the condition from the folder-name suffix; skip unrelated folders
        cond = next((c for c in CONDS if folder.name.upper().endswith('_' + c)), None)
        if cond is None:
            continue

        streams = {}
        reason = None  # set to an error message if this session is unusable

        for mod, stem in MODS.items():

            # Each modality must have exactly one matching CSV in the folder
            files = [p for p in folder.glob('*.csv') if stem in norm(p.stem)]
            if len(files) != 1:
                reason = f'{mod}: expected exactly one file'
                break

            df = pd.read_csv(files[0], nrows=n)
            df.columns = df.columns.str.strip()  # trim spaces from column names
            cols = columns(df, mod, config)
            schema.setdefault(mod, set()).update(cols)
            if len(df) < n or not cols:
                reason = f'{mod}: insufficient rows or unrecognized columns'
                break

            # Convert to numbers and treat infinities as missing. Keep only columns that are at least 80% present, 
            # then fill interior gaps of up to 5 consecutive missing values by linear interpolation
            arr = df[cols].apply(pd.to_numeric, errors='coerce').replace([np.inf, -np.inf], np.nan)
            arr = arr.loc[:, arr.notna().mean() >= .8].interpolate(limit=5, limit_area='inside')
            if arr.shape[1] == 0:
                reason = f'{mod}: no usable numeric coordinates'
                break
            streams[mod] = arr

        if reason:
            issues.append({'condition': cond, 'reason': reason})
        else:
            sessions.append((folder.parent.name, cond, streams))

    # Restrict to complete repeated-measure cohorts, identical across all variants
    coverage = pd.DataFrame([(p, c) for p, c, _ in sessions], columns=['participant', 'condition'])
    if coverage.duplicated().any():
        raise ValueError('Duplicate participant/condition folders')
    complete = set(coverage.groupby('participant').condition.nunique().loc[lambda s: s == 3].index)
    kept = [s for s in sessions if s[0] in complete]
    if len(complete) < 5:
        raise ValueError(f'Need at least five complete participants. Found {len(complete)}; schema={schema}; issues={issues[:5]}')

    # Record of what was loaded and what was dropped (saved as data_audit.json)
    audit = {
        'complete_participants': len(complete),
        'sessions_kept': len(kept),
        'incomplete_sessions_excluded': len(sessions) - len(kept),
        'file_issues': issues,
        'selected_columns': {k: sorted(v) for k, v in schema.items()},
        'samples_per_stream': n,
        'schema_mode': 'explicit per configured modality; heuristic otherwise'
    }
    return kept, audit


# Features -----

def features(sessions, decimals):
    # Turn each session into one row of summary features, after optionally
    # rounding coordinates to `decimals` places. Feature names look like
    # "<modality>__<column>__<stat>"
    # Also returns, per modality, the median rounding error (RMS error of each
    # column divided by that column's standard deviation)
    rows = []
    errors = {m: [] for m in MODS}

    for p, c, streams in sessions:
        row = {'participant': p, 'condition': c}
        
        for mod, raw in streams.items():
            arr = raw if decimals is None else raw.round(decimals)

            # How much did rounding distort each column, relative to its spread?
            sd = raw.std().replace(0, np.nan)
            error = ((raw - arr).pow(2).mean() ** .5) / sd
            errors[mod].extend(error.dropna().tolist())

            # Four summary statistics per coordinate column
            for col, v in arr.items():
                for stat, val in {
                    'std': v.std(),
                    'iqr': v.quantile(.75) - v.quantile(.25),
                    'step': v.diff().abs().median(),
                    'range': v.max() - v.min()
                }.items():
                    row[f'{mod}__{norm(col)}__{stat}'] = val
        rows.append(row)

    return pd.DataFrame(rows), {m: float(np.median(v)) if v else np.nan for m, v in errors.items()}


# Evaluation -----

def evaluate(df, variant, errors, out, kind):
    # For each feature set in SETS, run 5-fold cross-validation grouped by
    # participant (no person is ever in both training and test data) and
    # measure (1) waiting-condition classification and (2) linkability
    #
    # Returns a list with one result dict per feature set

    y = df.condition.to_numpy()
    groups = df.participant.to_numpy()
    results = []
    splits = list(GroupKFold(5).split(df, y, groups))

    for name, mods in SETS.items():
        # Feature columns belonging to this set (the prefix before "__")
        cols = [c for c in df if c.split('__')[0] in mods]
        X = df[cols]
        pred = np.empty(len(y), dtype=object)   # out-of-fold predictions
        auc = []                                # one linkability AUC per fold

        for train, test in splits:
            assert not set(groups[train]) & set(groups[test])

            # Behavior inference: predict each test session's condition ---
            model = make_pipeline(
                SimpleImputer(strategy='median'),
                RandomForestClassifier(n_estimators=60, random_state=42, class_weight='balanced', n_jobs=2)
            )
            model.fit(X.iloc[train], y[train])
            pred[test] = model.predict(X.iloc[test])

            # Privacy audit: compare aggregate within-/between-participant similarity across distinct conditions
            # Fit transformations on a disjoint cohort; never export pair scores or participant identities
            scaler = make_pipeline(SimpleImputer(strategy='median'), StandardScaler())
            scaler.fit(X.iloc[train])
            z = scaler.transform(X.iloc[test])
            dist = cdist(z, z)  # pairwise distances between test sessions

            # Every pair of test sessions (i < j), keeping only pairs that come from different conditions
            i, j = np.triu_indices(len(test), 1)
            cross = y[test][i] != y[test][j]
            i, j = i[cross], j[cross]

            # AUC for "a smaller distance means the same participant". Only
            # defined when there are both same and different-participant pairs
            same = groups[test][i] == groups[test][j]
            if len(np.unique(same)) == 2:
                auc.append(roc_auc_score(same, -dist[i, j]))

        results.append(dict(
            data_type=kind,
            variant=variant,
            modality=name,
            behavior_balanced_accuracy=balanced_accuracy_score(y, pred),
            linkability_auc_mean=np.mean(auc) if auc else np.nan,
            linkability_folds=len(auc),
            median_normalized_rounding_error=np.median([errors[m] for m in mods]),
            participants=len(set(groups)),
            sessions=len(y)
        ))

        # Confusion-matrix plot, only for the unrounded all-modality model
        if name == 'combined' and variant == 'original':
            ConfusionMatrixDisplay(
                confusion_matrix(y, pred, labels=CONDS),
                display_labels=['0 min', '3 min', '6 min']
            ).plot(cmap='Blues')
            plt.title(kind + ' | waiting-condition inference')
            plt.tight_layout()
            plt.savefig(out / 'behavior_confusion.png', dpi=150)
            plt.close()

    return results


# Synthetic demo data -----

def demo(root, n):
    # Write a synthetic dataset to `root` in the folder layout load() expects:
    # 30 participants x 3 conditions x 4 modalities, each a random-walk 3D position
    rng = np.random.default_rng(42)
    
    for p in range(30):
        # Synthetic stable per-person variation and condition-dependent signal, not real human data
        scales = {m: rng.lognormal(0, .4, 3) * .05 for m in MODS}
        
        for j, c in enumerate(CONDS):
            folder = root / f'P{p:02}' / f'P{p:02}_{c}'
            folder.mkdir(parents=True, exist_ok=True)
            
            for m, stem in MODS.items():
                # Longer waits mean more movement (a bigger effect for head and gaze)
                factor = 1 + j * (.32 if m in ('head', 'gaze') else .10)
                arr = np.cumsum(rng.normal(0, scales[m] * factor, (n + 20, 3)), axis=0)
                pd.DataFrame(arr, columns=['PositionX', 'PositionY', 'PositionZ']).to_csv(folder / f'{stem}.csv', index=False)


# Main pipeline -----

def run(root, out, config, n, kind):
    # Load the data, evaluate every rounding variant, and save the metrics and plots to the `out` folder
    sessions, audit = load(root, config, n)
    audit['data_type'] = kind
    (out / 'data_audit.json').write_text(json.dumps(audit, indent=2))

    results = []
    for variant, d in VARIANTS.items():
        df, errors = features(sessions, d)
        results += evaluate(df, variant, errors, out, kind)
        
        if variant == 'original':
            # Export only condition-level summaries; no row-level identifiers
            summaries = df.drop(columns='participant').groupby('condition').median(numeric_only=True)
            summaries.to_csv(out / 'behavior_summary.csv')

    r = pd.DataFrame(results)
    r.to_csv(out / 'metrics.csv', index=False)

    # One bar chart per metric: feature sets along the x-axis, one bar per rounding variant, and a dashed line at chance level
    for metric, chance, title in [
        ('behavior_balanced_accuracy', 1 / 3, 'Waiting-condition inference'),
        ('linkability_auc_mean', .5, 'Cross-condition linkability')
    ]:
        ax = r.pivot(index='modality', columns='variant', values=metric).reindex(columns=VARIANTS).plot.bar(figsize=(8, 4.5))
        ax.axhline(chance, color='gray', linestyle='--', label='chance')
        ax.set_ylim(0, 1.05)
        ax.set_ylabel('Balanced accuracy' if chance < .5 else 'ROC AUC')
        ax.set_title(kind + ' | ' + title)
        ax.legend(fontsize=8)
        plt.xticks(rotation=0)
        plt.tight_layout()
        plt.savefig(out / f'{metric}.png', dpi=150)
        plt.close()

    print(r.to_string(index=False))


if __name__ == '__main__':
    # Command-line options, either --data or --demo is required
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--data', type=pathlib.Path)
    g.add_argument('--demo', action='store_true')
    ap.add_argument('--out', type=pathlib.Path, required=True)
    ap.add_argument('--schema', type=pathlib.Path)
    ap.add_argument('--samples', type=int, default=600)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    if a.samples < 20:
        ap.error('--samples must be at least 20')

    # Optional JSON file naming the coordinate columns per modality (see schema.example.json)
    config = json.loads(a.schema.read_text()) if a.schema else {}

    if a.demo:
        # Generate synthetic data in a temporary folder and analyze it
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            demo(root, a.samples)
            run(root, a.out, config, a.samples, 'SYNTHETIC')
    else:
        # Accept either the dataset folder itself or one containing VRData/
        root = a.data / 'VRData' if (a.data / 'VRData').is_dir() else a.data
        run(root, a.out, config, a.samples, 'USER_SUPPLIED')
        