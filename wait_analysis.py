# Runs the behavior inference and linkability analysis from analysis.py on the
# WAIT dataset. The log files have a specific format. Expected layout:
#   <data>/VRData/<participant>/<participant>_<CONDITION>/<Stem>_<CONDITION>.csv
#   <data>/TreatmentResponses/TreatmentResponses.csv   (survey answers)
#
# Streams are cut to their first --seconds seconds, resampled to a fixed
# --hz grid. Instead of rounding to decimals, the privacy variants snap 
# positions and rotations to coarser steps. The script also tests if
# simple behavior measurements and directly reported frustration differ
# across the waiting conditions.
#
# Usage:
#   python wait_analysis.py --data path/to/WAIT [--out wait_results] [--seconds 10] [--hz 10]

import argparse, pathlib, re, json, collections
import numpy as np
import pandas as pd
from scipy.stats import friedmanchisquare
from analysis import CONDS, MODS, evaluate, plt


# Constants -----

# Modality : file-name prefix, used in the WAIT dataset
STEMS = {
    'head': 'HeadPositionLog',
    'gaze': 'EyeGazeLog',
    'left': 'LeftHandLog',
    'right': 'RightHandLog'
}

# name : (position step, rotation step in degrees), for rounding variants
# (None, None) means no rounding
VARIANTS = {
    'original': (None, None),
    'fine': (.01, 1),
    'medium': (.1, 10),
    'coarse': (1, 45)
}


# Reading log files -----

def parse(line, mod):
    # Parse one log line. Painful to read because the CSV format is inconsistent
    #   -head/hand lines end with two vectors: position and rotation (degrees)
    #   -gaze lines end with one vector (the gaze point), preceded by the name of the object being looked at
    #
    # Returns (time, flat array of the vector values, gazed object name or '')
    
    _, t, tail = line.strip().split(',', 2)
    n = 1 if mod == 'gaze' else 2

    triples = re.findall(r'\(([^()]*)\)', tail)[-n:]  # contents of the last n "(...)" groups
    a = np.array([[float(x) for x in s.split(',')] for s in triples])

    if a.shape != (n, 3) or not np.isfinite(a).all():
        raise ValueError('bad vector')
    
    # For gaze, the object name is everything before the final "(".
    return float(t), a.ravel(), tail.rsplit('(', 1)[0].rstrip(',') if mod == 'gaze' else ''


def stream(path, mod, seconds, hz):
    # Read one log file and return its first `seconds` seconds resampled to `hz`
    # Returns (samples array, gazed object names or None, number of bad lines skipped)
    rows = []
    bad = 0
    start = None
    with path.open(encoding='utf-8-sig') as f:
        next(f)              # skip the header line
        for line in f:
            try:
                t, a, obj = parse(line, mod)
            except (ValueError, IndexError):
                bad += 1
                continue
            if start is None:
                start = t
            if t - start > seconds + 1:
                break       # read one extra second past the window, then stop
            rows.append((t - start, a, obj))
    if not rows:
        raise ValueError('empty')

    # Stack rows into arrays (time measured from the first valid line), then
    # drop samples whose timestamp doesn't only increase
    t = np.array([r[0] for r in rows])
    a = np.stack([r[1] for r in rows])
    obj = np.array([r[2] for r in rows])
    keep = np.r_[True, np.diff(t) > 0]
    t, a, obj = t[keep], a[keep], obj[keep]

    # Require the full time window and no gap longer than half a second
    if t[-1] < seconds or np.max(np.diff(t)) > .5:
        raise ValueError('coverage')

    g = np.arange(0, seconds, 1 / hz)  # the regular time grid to resample onto

    if mod == 'gaze':
        # Gaze: take the nearest sample in time (keeps object names intact)
        r = np.clip(np.searchsorted(t, g), 1, len(t) - 1)
        l = r - 1
        k = np.where(g - t[l] <= t[r] - g, l, r)
        
        return a[k], obj[k], bad

    # Head/hands: unwrap rotation angles (359 -> 0 becomes 359 -> 360) and linearly interpolate every column onto the grid
    a[:, 3:] = np.rad2deg(np.unwrap(np.deg2rad(a[:, 3:]), axis=0))
    
    return np.stack([np.interp(g, t, a[:, i]) for i in range(a.shape[1])], axis=1), None, bad


def load(root, seconds, hz):
    # Load every participant x condition session under root/VRData. A session is kept only if all four 
    # streams load, and a participant is kept only if all three conditions load. Returns (sessions, audit summary), 
    # where each session is (participant, condition, {modality: array}, gazed object names)
    
    sessions = []
    issues = collections.Counter()
    bad = 0
    attempted = 0
    total = 0

    for p in sorted((root / 'VRData').iterdir()):
        if not p.is_dir():
            continue
        total += 1
        for c in CONDS:
            streams = {}
            gaze = None
            try:
                for m, s in STEMS.items():
                    attempted += 1
                    a, obj, b = stream(p / (p.name + '_' + c) / f'{s}_{c}.csv', m, seconds, hz)
                    streams[m] = a
                    bad += b
                    if m == 'gaze':
                        gaze = obj
                sessions.append((p.name, c, streams, gaze))
            except (ValueError, OSError) as e:
                issues[(c, type(e).__name__)] += 1

    # Keep only participants with all three conditions
    counts = collections.Counter(s[0] for s in sessions)
    kept = [s for s in sessions if counts[s[0]] == 3]

    return kept, dict(
        participants=len(kept) // 3,
        sessions=len(kept),
        streams_attempted=attempted,
        invalid_rows_skipped=bad,
        excluded_sessions=total * 3 - len(kept),
        issues=[dict(condition=c, type=e, count=n) for (c, e), n in issues.items()],
        seconds=seconds,
        hz=hz
    )


# Features -----

def features(sessions, steps, hz):
    # Build one feature row per session after snapping values to the variant's grid steps 
    # Returns:
    #   - a dataframe of features (used in analysis.evaluate),
    #   - the median normalized rounding error per modality,
    #   - a dataframe of per-session descriptive measures (used by paired())
    
    pos, rot = steps
    rows = []
    errors = {m: [] for m in MODS}
    details = []

    for p, c, streams, objects in sessions:
        row = dict(participant=p, condition=c)
        desc = row.copy()

        for m, raw in streams.items():
            a = raw.copy()

          # Snap positions to multiples of `pos`, and (head/hands only) rotations to multiples of `rot` degrees
            if pos:
                a[:, :3] = np.round(a[:, :3] / pos) * pos
                if m != 'gaze':
                    a[:, 3:] = np.round(a[:, 3:] / rot) * rot

            # Rounding error of each column relative to its spread (columns that never change are skipped)
            sd = raw.std(axis=0)
            valid = sd > 1e-9
            err = np.sqrt(np.mean((raw - a) ** 2, axis=0))
            errors[m].extend((err[valid] / sd[valid]).tolist())

            # Four summary statistics per axis. "step" is the median absolute change between samples, converted to a per-second rate
            for j, v in enumerate(a.T):
                prefix = f'{m}__axis{j}__'
                row.update({
                    prefix + 'std': v.std(),
                    prefix + 'iqr': np.percentile(v, 75) - np.percentile(v, 25),
                    prefix + 'step': np.median(np.abs(np.diff(v))) * hz,
                    prefix + 'range': np.ptp(v)
                })

            # Mean speed of the position (first three columns), per second
            speed = np.linalg.norm(np.diff(a[:, :3], axis=0), axis=1).mean() * hz
            row[f'{m}__speed__mean'] = speed
            desc[m + '_mean_speed'] = speed

        # How often the looked-at object changes, per second
        desc['gaze_object_switches_per_second'] = np.sum(objects[1:] != objects[:-1]) / (len(objects) / hz)
        rows.append(row)
        details.append(desc)

    return pd.DataFrame(rows), {m: float(np.median(v)) if v else 0 for m, v in errors.items()}, pd.DataFrame(details)


# Within-participant comparison and survey responses -----

def paired(details, root, out):
    # Compare each descriptive measure (and self-reported frustration) across the three 
    # conditions within participants, using a Friedman test
    # Writes paired_behavior.csv and creates frustration.png
    surveys = pd.read_csv(root / 'TreatmentResponses' / 'TreatmentResponses.csv')
    records = []

    # The survey has one row per participant with Treatment1..3 columns;
    # reshape it to one row per participant x condition.
    for _, r in surveys.iterrows():
        for i in range(1, 4):
            records.append(dict(
                participant=r['Participant ID'],
                condition=r[f'Treatment{i}'],
                frustration=pd.to_numeric(r[f'Treatment{i}Frustration'], errors='coerce')
            ))

    d = details.merge(pd.DataFrame(records), on=['participant', 'condition'], validate='one_to_one')
    results = []
    for col in d.columns.difference(['participant', 'condition']):

        # Participants x conditions table; drop anyone missing a value
        w = d.pivot(index='participant', columns='condition', values=col).reindex(columns=CONDS).dropna()
        t = friedmanchisquare(*[w[c] for c in CONDS])
        
        results.append(dict(
            measure=col,
            complete_participants=len(w),
            **{c + '_median': w[c].median() for c in CONDS},
            friedman_chi2=t.statistic,
            p_value_unadjusted=t.pvalue
        ))

    pd.DataFrame(results).to_csv(out / 'paired_behavior.csv', index=False)

    # plot a bar chart of mean frustration per condition
    ax = d.groupby('condition').frustration.mean().reindex(CONDS).plot.bar(rot=0)
    ax.set_ylabel('Mean frustration (1–5)')
    ax.set_ylim(0, 5)
    plt.tight_layout()
    plt.savefig(out / 'frustration.png', dpi=150)
    plt.close()



# Main ---------

def main():
    # Command-line options
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', type=pathlib.Path, required=True)
    ap.add_argument('--out', type=pathlib.Path, default=pathlib.Path('wait_results'))
    ap.add_argument('--seconds', type=int, default=10)
    ap.add_argument('--hz', type=int, default=10)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    # Load the data; stop if fewer than 10 complete participants
    sessions, audit = load(a.data, a.seconds, a.hz)
    print(audit, flush=True)
    assert audit['participants'] >= 10
    (a.out / 'data_audit.json').write_text(json.dumps(audit, indent=2))

    # Evaluate every rounding variant (the paired tests use unrounded data only)
    results = []
    for variant, steps in VARIANTS.items():
        df, err, details = features(sessions, steps, a.hz)
        results.extend(evaluate(df, variant, err, a.out, 'WAIT_REAL'))
        print('finished', variant, flush=True)
        if variant == 'original':
            paired(details, a.data, a.out)

    r = pd.DataFrame(results)
    r.to_csv(a.out / 'metrics.csv', index=False)

    # One bar chart per metric: feature sets along the x-axis, one bar per rounding variant, and a dashed line at chance level
    for metric, chance, title in [
        ('behavior_balanced_accuracy', 1 / 2, 'Waiting-condition inference'),
        ('linkability_auc_mean', .5, 'Cross-condition linkability')
    ]:
        ax = r.pivot(index='modality', columns='variant', values=metric).reindex(columns=VARIANTS).plot.bar(figsize=(8, 4.5))
        ax.axhline(chance, color='gray', linestyle='--', label='chance')
        ax.set_ylim(0, 1.05)
        ax.set_ylabel('Balanced accuracy' if chance < .5 else 'ROC AUC')
        ax.set_title('WAIT data | ' + title)
        ax.legend(fontsize=8)

        plt.xticks(rotation=0)
        plt.tight_layout()
        plt.savefig(a.out / f'{metric}.png', dpi=150)
        plt.close()

    print(r.to_string(index=False))


if __name__ == '__main__':
    main()